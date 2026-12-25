"""ルール違反メンバーへの注意・警告システム Cog（DM通知＋DM拒否時チャンネルフォールバック＋運営ログ記録）。"""

from __future__ import annotations

import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils.warnings import WARN_LEVELS, WarningCase, WarningStore

logger = logging.getLogger("discord_bot.warnings")
JST = datetime.timezone(datetime.timedelta(hours=9))


def _fmt_ts(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, tz=JST).strftime("%Y/%m/%d %H:%M")


class WarningsCog(
    commands.GroupCog,
    group_name="warn",
    group_description="ルール違反メンバーへの注意・警告の発行と履歴管理（運営専用）",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self.store = WarningStore()

    async def cog_unload(self) -> None:
        self.store.close()

    async def _send_log(self, guild: discord.Guild, embed: discord.Embed) -> bool:
        cid = self.store.get_log_channel(guild.id)
        if not cid:
            return False
        ch = guild.get_channel(cid)
        if not isinstance(ch, (discord.TextChannel, discord.Thread)):
            return False
        try:
            await ch.send(embed=embed)
            return True
        except (discord.Forbidden, discord.HTTPException):
            logger.warning("警告ログチャンネルへの送信に失敗しました (guild=%s, ch=%s)", guild.id, cid)
            return False

    @app_commands.command(name="add", description="ルール違反メンバーに注意または警告を発行します（DM通知＋運営ログ記録）")
    @app_commands.choices(
        level=[
            app_commands.Choice(name="🟡 注意（ソフトな注意）", value="caution"),
            app_commands.Choice(name="🔴 警告（正式なルール違反警告）", value="warning"),
        ]
    )
    @app_commands.describe(
        member="対象メンバー",
        level="注意 または 警告",
        reason="違反内容・注意する理由",
        fallback_channel="DM拒否時に代わりに通知するチャンネル（省略時はコマンド実行チャンネル）",
    )
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def add_cmd(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        level: app_commands.Choice[str],
        reason: str,
        fallback_channel: discord.TextChannel | None = None,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return
        if member.bot:
            await interaction.response.send_message("Botには注意・警告を出せません。", ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.response.send_message("自分自身には注意・警告を出せません。", ephemeral=True)
            return
        if (
            interaction.user.id != interaction.guild.owner_id
            and member.top_role >= interaction.user.top_role
        ):
            await interaction.response.send_message(
                "❌ 自分と同等または上位のロールを持つメンバーには実行できません。",
                ephemeral=True,
            )
            return

        clean_reason = reason.strip()[:500]
        if not clean_reason:
            await interaction.response.send_message("⚠️ 理由を入力してください。", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        meta = WARN_LEVELS[level.value]

        # 現在の累計回数（今回分を+1してDMに表示）
        prev_c, prev_w = self.store.get_counts(guild.id, member.id)
        new_c = prev_c + (1 if level.value == "caution" else 0)
        new_w = prev_w + (1 if level.value == "warning" else 0)

        dm_embed = discord.Embed(
            title=str(meta["dm_title"]),
            description=(
                f"**{guild.name}** の運営よりお知らせします。\n\n"
                f"**種別**: {meta['emoji']} **{meta['name']}**\n"
                f"**理由**: {clean_reason}\n"
                f"**現在の累計**: 🟡 注意 **{new_c}回** / 🔴 警告 **{new_w}回**"
            ),
            color=int(meta["color"]),
        )
        dm_embed.set_footer(text=str(meta["dm_footer"]))

        dm_sent = False
        fallback_sent = False
        try:
            await member.send(embed=dm_embed)
            dm_sent = True
        except (discord.Forbidden, discord.HTTPException):
            target_ch = fallback_channel or (
                interaction.channel if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)) else None
            )
            if target_ch is not None:
                try:
                    await target_ch.send(
                        content=f"{member.mention}（DMを受信できない設定のためこちらから通知します）",
                        embed=dm_embed,
                    )
                    fallback_sent = True
                except (discord.Forbidden, discord.HTTPException):
                    pass

        case: WarningCase = self.store.add_case(
            guild.id,
            member.id,
            interaction.user.id,
            level.value,
            clean_reason,
            dm_sent=dm_sent,
        )

        # 運営ログチャンネルへ記録
        notify_status = (
            "✅ DM送信済み"
            if dm_sent
            else ("📢 DM拒否 → チャンネルへフォールバック通知済み" if fallback_sent else "⚠️ DM・チャンネルともに通知失敗")
        )
        log_embed = discord.Embed(
            title=f"{meta['emoji']} {meta['name']}発行（ケース #{case.id}）",
            color=int(meta["color"]),
            timestamp=datetime.datetime.now(JST),
        )
        log_embed.add_field(name="対象メンバー", value=f"{member.mention}（`{member.id}`）", inline=True)
        log_embed.add_field(name="対応した運営", value=f"{interaction.user.mention}", inline=True)
        log_embed.add_field(name="現在の累計", value=f"🟡 注意 **{new_c}回** / 🔴 警告 **{new_w}回**", inline=True)
        log_embed.add_field(name="理由", value=clean_reason, inline=False)
        log_embed.add_field(name="通知状況", value=notify_status, inline=False)
        logged = await self._send_log(guild, log_embed)

        reply_lines = [
            f"✅ **{member.display_name}** に {meta['emoji']} **{meta['name']}** を発行しました（ケース `#{case.id}`）。",
            f"• 累計: 🟡 注意 **{new_c}回** / 🔴 警告 **{new_w}回**",
            f"• 通知: {notify_status}",
            "• 運営ログ: 記録済み" if logged else "• 運営ログ: 未設定（`/warn log_set` でログチャンネルを設定できます）",
        ]
        await interaction.followup.send("\n".join(reply_lines), ephemeral=True)

    @app_commands.command(name="history", description="メンバーの注意・警告履歴を確認します")
    @app_commands.describe(member="履歴を確認するメンバー")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def history_cmd(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if interaction.guild is None:
            return
        c_cnt, w_cnt = self.store.get_counts(interaction.guild.id, member.id)
        cases = self.store.list_history(interaction.guild.id, member.id, limit=15)
        if not cases:
            desc = "有効な注意・警告の記録はありません。"
        else:
            lines = []
            for c in cases:
                m = WARN_LEVELS.get(c.level, WARN_LEVELS["warning"])
                lines.append(
                    f"`#{c.id}` {m['emoji']}**{m['name']}**（{_fmt_ts(c.created_at)} / 運営:<@{c.moderator_id}>）\n"
                    f"└ {c.reason}"
                )
            desc = "\n".join(lines)

        embed = discord.Embed(
            title=f"📋 {member.display_name} の注意・警告履歴",
            description=f"**現在の累計**: 🟡 注意 **{c_cnt}回** / 🔴 警告 **{w_cnt}回**\n\n{desc}",
            color=0xE67E22 if w_cnt > 0 else 0x5DADE2,
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="remove", description="指定したケース番号の注意・警告を取り消します")
    @app_commands.describe(case_id="取り消すケース番号（#なしの数字）")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def remove_cmd(self, interaction: discord.Interaction, case_id: int) -> None:
        if interaction.guild is None:
            return
        removed = self.store.deactivate_case(interaction.guild.id, case_id)
        if removed is None:
            await interaction.response.send_message(f"⚠️ 有効なケース `#{case_id}` が見つかりません。", ephemeral=True)
            return

        m = WARN_LEVELS.get(removed.level, WARN_LEVELS["warning"])
        log_embed = discord.Embed(
            title=f"↩️ {m['name']}取り消し（ケース #{removed.id}）",
            description=(
                f"対象: <@{removed.user_id}>\n"
                f"取り消し実行: {interaction.user.mention}\n"
                f"元の理由: {removed.reason}"
            ),
            color=0x95A5A6,
            timestamp=datetime.datetime.now(JST),
        )
        await self._send_log(interaction.guild, log_embed)
        await interaction.response.send_message(
            f"✅ ケース `#{removed.id}`（<@{removed.user_id}> の{m['name']}）を取り消しました。",
            ephemeral=True,
        )

    @app_commands.command(name="clear", description="メンバーの有効な注意・警告をすべてリセットします")
    @app_commands.describe(member="リセットするメンバー")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def clear_cmd(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if interaction.guild is None:
            return
        cleared = self.store.clear_user(interaction.guild.id, member.id)
        if cleared == 0:
            await interaction.response.send_message(f"ℹ️ {member.display_name} に有効な注意・警告はありません。", ephemeral=True)
            return
        log_embed = discord.Embed(
            title="🧹 注意・警告履歴リセット",
            description=f"対象: {member.mention}\n実行: {interaction.user.mention}\nリセット件数: **{cleared}件**",
            color=0x2ECC71,
            timestamp=datetime.datetime.now(JST),
        )
        await self._send_log(interaction.guild, log_embed)
        await interaction.response.send_message(
            f"✅ **{member.display_name}** の有効な注意・警告（**{cleared}件**）をすべてリセットしました。",
            ephemeral=True,
        )

    @app_commands.command(name="list", description="注意・警告が記録されているメンバー一覧を確認します")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def list_cmd(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        flagged = self.store.list_flagged_users(interaction.guild.id, limit=20)
        if not flagged:
            await interaction.response.send_message("✨ 現在、有効な注意・警告が記録されているメンバーはいません。", ephemeral=True)
            return
        lines = []
        for idx, (uid, c_cnt, w_cnt) in enumerate(flagged, 1):
            m = interaction.guild.get_member(uid)
            name = m.display_name if m else f"退出済み ({uid})"
            lines.append(f"`{idx}.` **{name}**（<@{uid}>）— 🔴 警告 **{w_cnt}回** / 🟡 注意 **{c_cnt}回**")
        embed = discord.Embed(
            title="📋 注意・警告 対象メンバー一覧",
            description="\n".join(lines),
            color=0xE74C3C,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="log_set", description="注意・警告の記録を自動送信する運営用ログチャンネルを設定します")
    @app_commands.describe(channel="運営用ログチャンネル")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def log_set_cmd(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        if interaction.guild is None:
            return
        self.store.set_log_channel(interaction.guild.id, channel.id)
        await interaction.response.send_message(
            f"✅ 注意・警告の運営ログチャンネルを {channel.mention} に設定しました。",
            ephemeral=True,
        )

    @app_commands.command(name="log_off", description="注意・警告の運営ログチャンネル設定を解除します")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def log_off_cmd(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        self.store.set_log_channel(interaction.guild.id, None)
        await interaction.response.send_message("✅ 注意・警告の運営ログチャンネル設定を解除しました。", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(WarningsCog(bot))
