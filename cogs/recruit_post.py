"""匿名募集・名前あり募集パネル（性別別自動振り分け＋立候補／取り消す／募集終了ボタン対応）。

男性ユーザーが募集した場合 → 女性募集チャンネルへ投稿
女性ユーザーが募集した場合 → 男性募集チャンネルへ投稿
"""

from __future__ import annotations

import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    get_recruit_post_entry,
    get_recruit_post_panel,
    save_recruit_post_entry,
    save_recruit_post_panel,
)
from utils.profiles import get_member_profile

logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9))
DAY_START_HOUR = 7
COOLDOWN_SEC = 30


def detect_member_gender(member: discord.Member, panel_cfg: dict[str, Any]) -> str | None:
    """メンバーの性別を『male』『female』で判定する（指定ロール → ロール名 → プロフィール登録）。"""
    role_ids = {r.id for r in member.roles}
    male_rid = panel_cfg.get("male_role_id")
    female_rid = panel_cfg.get("female_role_id")

    if male_rid and int(male_rid) in role_ids:
        return "male"
    if female_rid and int(female_rid) in role_ids:
        return "female"

    for role in member.roles:
        rname = role.name
        if "男性" in rname or "♂" in rname:
            return "male"
        if "女性" in rname or "♀" in rname:
            return "female"

    profile = get_member_profile(member.guild.id, member.id)
    if profile:
        gkey = profile.get("gender_key")
        if gkey in ("male", "female"):
            return str(gkey)
    return None


def _pick_notify_role(guild: discord.Guild, panel_cfg: dict[str, Any]) -> discord.Role | None:
    """日本時間 7:00〜23:59 は昼ロール、0:00〜6:59 は深夜ロールを返す。"""
    now = datetime.now(JST)
    is_day = now.hour >= DAY_START_HOUR
    primary_id = panel_cfg.get("day_role_id") if is_day else panel_cfg.get("night_role_id")
    fallback_id = panel_cfg.get("night_role_id") if is_day else panel_cfg.get("day_role_id")
    for rid in (primary_id, fallback_id):
        if rid:
            role = guild.get_role(int(rid))
            if role is not None:
                return role
    return None


def build_recruit_embed(entry: dict[str, Any]) -> discord.Embed:
    """スクショ準拠の募集 Embed を生成する。"""
    mode = entry.get("mode", "anon")
    closed = bool(entry.get("closed", False))
    base_title = "名前あり募集" if mode == "named" else "匿名募集"
    title = f"【募集終了】{base_title}" if closed else base_title

    gender = entry.get("gender")
    if closed:
        color = 0x7F8C8D
    elif gender == "female":
        color = 0x5865F2  # 女性→男性募集：ブルー
    else:
        color = 0xF48FB1  # 男性→女性募集：ピンク（スクショ準拠）

    lines: list[str] = []
    if mode == "named" and entry.get("host_id"):
        lines.append(f"【募集主】 <@{int(entry['host_id'])}>")
    lines.extend(
        [
            f"【応募時間】 {entry.get('apply_time', '今から')}",
            f"【締め切り】 {entry.get('deadline', '未定')}",
            f"【目的】 {entry.get('purpose', '雑談')}",
            "【応募方法】 下の「立候補する」ボタン",
            "【お返事】 募集主からDMでお返事します",
            f"【ひとこと】 {entry.get('note', '')}",
        ]
    )
    embed = discord.Embed(title=title, description="\n".join(lines), color=color)
    applicants = entry.get("applicants", [])
    if closed:
        embed.set_footer(text=f"この募集は終了しました（立候補者数: {len(applicants)}人）")
    elif applicants:
        embed.set_footer(text=f"現在の立候補者数: {len(applicants)}人")
    return embed


class RecruitPostButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"recruit_post:(?P<mode>anon|named):(?P<panel_id>[0-9a-f]+)",
):
    """Bot再起動後も動作する永続の『匿名募集』『名前あり募集』ボタン。"""

    def __init__(self, mode: str, panel_id: str) -> None:
        self.mode = mode
        self.panel_id = panel_id
        is_named = mode == "named"
        super().__init__(
            discord.ui.Button(
                label="名前あり募集" if is_named else "匿名募集",
                style=discord.ButtonStyle.primary if is_named else discord.ButtonStyle.secondary,
                custom_id=f"recruit_post:{mode}:{panel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> RecruitPostButton:
        return cls(match["mode"], match["panel_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("RecruitPostCog")
        if not isinstance(cog, RecruitPostCog):
            await interaction.response.send_message("募集機能を利用できません。", ephemeral=True)
            return
        await cog.open_modal(interaction, mode=self.mode, panel_id=self.panel_id)


class RecruitEntryActionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"recruit_entry:(?P<action>apply|cancel|close):(?P<post_id>[0-9a-f]+)",
):
    """募集投稿の下に付く永続の『立候補する』『取り消す』『募集終了』ボタン。"""

    _SPEC = {
        "apply": ("立候補する", discord.ButtonStyle.success),
        "cancel": ("取り消す", discord.ButtonStyle.secondary),
        "close": ("募集終了", discord.ButtonStyle.danger),
    }

    def __init__(self, action: str, post_id: str) -> None:
        self.action = action
        self.post_id = post_id
        label, style = self._SPEC[action]
        super().__init__(
            discord.ui.Button(
                label=label,
                style=style,
                custom_id=f"recruit_entry:{action}:{post_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> RecruitEntryActionButton:
        return cls(match["action"], match["post_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("RecruitPostCog")
        if not isinstance(cog, RecruitPostCog):
            await interaction.response.send_message("募集機能を利用できません。", ephemeral=True)
            return
        await cog.handle_entry_action(interaction, action=self.action, post_id=self.post_id)


def build_recruit_post_view(panel_id: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(RecruitPostButton("anon", panel_id))
    view.add_item(RecruitPostButton("named", panel_id))
    return view


def build_recruit_entry_view(post_id: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(RecruitEntryActionButton("apply", post_id))
    view.add_item(RecruitEntryActionButton("cancel", post_id))
    view.add_item(RecruitEntryActionButton("close", post_id))
    return view


class RecruitPostModal(discord.ui.Modal):
    """本人だけに見える募集内容の入力画面（スクショ準拠の4項目）。"""

    apply_time = discord.ui.TextInput(
        label="応募時間",
        placeholder="例：今から / 22時頃から",
        default="今から",
        max_length=60,
        required=True,
    )
    deadline = discord.ui.TextInput(
        label="締め切り",
        placeholder="例：明日まで / 人が集まるまで",
        default="明日まで",
        max_length=60,
        required=True,
    )
    purpose = discord.ui.TextInput(
        label="目的",
        placeholder="例：雑談・寝落ち / ゲーム / 個通",
        default="雑談・寝落ち",
        max_length=80,
        required=True,
    )
    note = discord.ui.TextInput(
        label="ひとこと",
        style=discord.TextStyle.paragraph,
        placeholder="例：話しましょう",
        max_length=300,
        required=True,
    )

    def __init__(self, cog: RecruitPostCog, *, mode: str, panel_id: str) -> None:
        super().__init__(title="名前あり募集" if mode == "named" else "匿名募集")
        self.cog = cog
        self.mode = mode
        self.panel_id = panel_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.submit_post(
            interaction,
            mode=self.mode,
            panel_id=self.panel_id,
            apply_time=str(self.apply_time.value),
            deadline=str(self.deadline.value),
            purpose=str(self.purpose.value),
            note=str(self.note.value),
        )


class RecruitPostCog(commands.Cog):
    """『📮 募集を出す（匿名募集／名前あり募集・性別別振り分け）』Cog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._cooldowns: dict[tuple[int, int], float] = {}

    async def open_modal(
        self,
        interaction: discord.Interaction,
        *,
        mode: str,
        panel_id: str,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return

        panel_cfg = get_recruit_post_panel(interaction.guild.id, panel_id)
        if panel_cfg is None:
            await interaction.response.send_message(
                "⚠️ この募集パネルの設定が見つかりません。管理者に再設置を依頼してください。",
                ephemeral=True,
            )
            return

        gender = detect_member_gender(interaction.user, panel_cfg)
        if gender is None and not panel_cfg.get("other_channel_id"):
            await interaction.response.send_message(
                "⚠️ 性別ロールまたはプロフィール登録が確認できないため募集できません。\n"
                "先に性別ロールの付与またはプロフィール登録を行ってください。",
                ephemeral=True,
            )
            return

        cd_key = (interaction.guild.id, interaction.user.id)
        left = COOLDOWN_SEC - (time.monotonic() - self._cooldowns.get(cd_key, 0.0))
        if left > 0:
            await interaction.response.send_message(
                f"⏳ 連続投稿を防ぐため、あと **{int(left + 0.99)}秒** 待ってから募集してください。",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(RecruitPostModal(self, mode=mode, panel_id=panel_id))

    async def submit_post(
        self,
        interaction: discord.Interaction,
        *,
        mode: str,
        panel_id: str,
        apply_time: str,
        deadline: str,
        purpose: str,
        note: str,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return

        guild = interaction.guild
        member = interaction.user
        panel_cfg = get_recruit_post_panel(guild.id, panel_id)
        if panel_cfg is None:
            await interaction.response.send_message("⚠️ 募集パネルの設定が見つかりません。", ephemeral=True)
            return

        gender = detect_member_gender(member, panel_cfg)
        if gender == "male":
            target_id = panel_cfg.get("female_recruit_channel_id")
            gender_label = "男性"
        elif gender == "female":
            target_id = panel_cfg.get("male_recruit_channel_id")
            gender_label = "女性"
        else:
            target_id = panel_cfg.get("other_channel_id")
            gender_label = "その他・未設定"

        if not target_id:
            await interaction.response.send_message(
                "⚠️ あなたの性別に対応する投稿先チャンネルが設定されていません。",
                ephemeral=True,
            )
            return

        target_ch = guild.get_channel(int(target_id))
        if not isinstance(target_ch, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("⚠️ 投稿先チャンネルが見つかりませんでした。", ephemeral=True)
            return

        post_id = secrets.token_hex(6)
        entry: dict[str, Any] = {
            "post_id": post_id,
            "panel_id": panel_id,
            "mode": mode,
            "gender": gender,
            "host_id": member.id,
            "channel_id": target_ch.id,
            "message_id": None,
            "apply_time": apply_time.strip() or "今から",
            "deadline": deadline.strip() or "未定",
            "purpose": purpose.strip() or "雑談",
            "note": note.strip(),
            "applicants": [],
            "closed": False,
        }

        notify_role = _pick_notify_role(guild, panel_cfg)
        content = notify_role.mention if notify_role else None
        allowed = (
            discord.AllowedMentions(roles=[notify_role], users=False, everyone=False)
            if notify_role
            else discord.AllowedMentions.none()
        )

        self._cooldowns[(guild.id, member.id)] = time.monotonic()

        try:
            sent = await target_ch.send(
                content=content,
                embed=build_recruit_embed(entry),
                view=build_recruit_entry_view(post_id),
                allowed_mentions=allowed,
            )
        except discord.HTTPException:
            logger.exception("募集の投稿に失敗しました: guild=%s channel=%s", guild.id, target_ch.id)
            await interaction.response.send_message(
                "⚠️ 投稿に失敗しました。Bot の送信権限を確認してください。", ephemeral=True
            )
            return

        entry["message_id"] = sent.id
        save_recruit_post_entry(guild.id, post_id, entry)

        log_channel_id = panel_cfg.get("log_channel_id")
        if log_channel_id:
            log_ch = guild.get_channel(int(log_channel_id))
            if isinstance(log_ch, (discord.TextChannel, discord.Thread)):
                mode_label = "名前あり募集" if mode == "named" else "匿名募集"
                log_embed = discord.Embed(
                    title=f"📮 {mode_label} ログ",
                    description=f"【目的】{entry['purpose']}\n【ひとこと】{entry['note']}"[:1024],
                    color=0x5865F2 if mode == "named" else 0xF48FB1,
                )
                log_embed.add_field(name="投稿者", value=f"{member.mention}（{gender_label} / `{member.id}`）", inline=True)
                log_embed.add_field(name="投稿先", value=f"{target_ch.mention}\n[投稿を見る]({sent.jump_url})", inline=True)
                try:
                    await log_ch.send(embed=log_embed)
                except discord.HTTPException:
                    logger.warning("募集ログの送信に失敗しました: log_ch=%s", log_channel_id)

        label = "名前あり募集" if mode == "named" else "匿名募集"
        await interaction.response.send_message(
            f"✅ **{label}** を {target_ch.mention} に投稿しました！\n立候補があると Bot から DM でお知らせします。",
            ephemeral=True,
        )

    async def handle_entry_action(
        self,
        interaction: discord.Interaction,
        *,
        action: str,
        post_id: str,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return

        guild = interaction.guild
        member = interaction.user
        entry = get_recruit_post_entry(guild.id, post_id)
        if entry is None:
            await interaction.response.send_message("⚠️ この募集データが見つかりません。", ephemeral=True)
            return

        if entry.get("closed"):
            await interaction.response.send_message("この募集はすでに終了しています。", ephemeral=True)
            return

        host_id = int(entry["host_id"])
        applicants: list[int] = [int(u) for u in entry.get("applicants", [])]

        if action == "apply":
            if member.id == host_id:
                await interaction.response.send_message("自分の募集には立候補できません。", ephemeral=True)
                return
            if member.id in applicants:
                await interaction.response.send_message("すでに立候補済みです。募集主からのDMをお待ちください。", ephemeral=True)
                return
            applicants.append(member.id)
            entry["applicants"] = applicants
            save_recruit_post_entry(guild.id, post_id, entry)

            # 募集主へDM通知
            host = guild.get_member(host_id)
            if host is None:
                try:
                    host = await guild.fetch_member(host_id)
                except discord.HTTPException:
                    host = None
            if host is not None:
                jump = interaction.message.jump_url if interaction.message else ""
                dm_embed = discord.Embed(
                    title="📩 募集に立候補がありました！",
                    description=(
                        f"{member.mention}（**{member.display_name}**）さんがあなたの募集に立候補しました。\n"
                        f"ぜひ DM でお返事してください！\n"
                        + (f"\n[募集メッセージを見る]({jump})" if jump else "")
                    ),
                    color=0x57F287,
                )
                dm_embed.add_field(name="目的", value=str(entry.get("purpose", "")), inline=True)
                dm_embed.add_field(name="ひとこと", value=str(entry.get("note", ""))[:200], inline=True)
                try:
                    await host.send(embed=dm_embed)
                except discord.HTTPException:
                    logger.warning("募集主へのDM通知に失敗しました: host=%s", host_id)

            await interaction.response.send_message(
                "✅ 立候補しました！募集主へ通知を送りましたので、DM でのお返事をお待ちください。",
                ephemeral=True,
            )
            if interaction.message is not None:
                try:
                    await interaction.message.edit(embed=build_recruit_embed(entry))
                except discord.HTTPException:
                    pass
            return

        if action == "cancel":
            if member.id not in applicants:
                await interaction.response.send_message("現在、この募集に立候補していません。", ephemeral=True)
                return
            applicants.remove(member.id)
            entry["applicants"] = applicants
            save_recruit_post_entry(guild.id, post_id, entry)

            host = guild.get_member(host_id)
            if host is not None:
                try:
                    await host.send(f"ℹ️ **{member.display_name}** さんが募集への立候補を取り消しました。")
                except discord.HTTPException:
                    pass

            await interaction.response.send_message("立候補を取り消しました。", ephemeral=True)
            if interaction.message is not None:
                try:
                    await interaction.message.edit(embed=build_recruit_embed(entry))
                except discord.HTTPException:
                    pass
            return

        # action == "close"
        if member.id != host_id and not member.guild_permissions.administrator:
            await interaction.response.send_message("募集を終了できるのは募集主または管理者だけです。", ephemeral=True)
            return

        entry["closed"] = True
        save_recruit_post_entry(guild.id, post_id, entry)
        await interaction.response.edit_message(embed=build_recruit_embed(entry), view=None)

    @app_commands.command(
        name="recruit_post_panel",
        description="匿名募集・名前あり募集パネルを設置します（男性→女性募集 / 女性→男性募集へ自動振分）",
    )
    @app_commands.describe(
        female_recruit_channel="男性ユーザーが募集したときの投稿先（例: #女性募集）",
        male_recruit_channel="女性ユーザーが募集したときの投稿先（例: #男性募集）",
        day_role="昼の通知ロール（7:00〜23:59・省略可）",
        night_role="深夜の通知ロール（0:00〜6:59・例: @えぶりわん(深夜)・省略可）",
        male_role="男性ロール（省略時はロール名『男性』やプロフィール登録から自動判定）",
        female_role="女性ロール（省略時はロール名『女性』やプロフィール登録から自動判定）",
        other_channel="性別未設定ユーザーの投稿先（省略時は登録・ロール付与を案内）",
        log_channel="運営用の送信者ログチャンネル（省略可）",
        title="見出し（省略時は『📮 募集を出す』）",
        description="案内文（省略時はデフォルト文）",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def recruit_post_panel(
        self,
        interaction: discord.Interaction,
        female_recruit_channel: discord.TextChannel,
        male_recruit_channel: discord.TextChannel,
        day_role: discord.Role | None = None,
        night_role: discord.Role | None = None,
        male_role: discord.Role | None = None,
        female_role: discord.Role | None = None,
        other_channel: discord.TextChannel | None = None,
        log_channel: discord.TextChannel | None = None,
        title: str | None = None,
        description: str | None = None,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("テキストチャンネルで実行してください。", ephemeral=True)
            return
        if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("設置できるのは管理者だけです。", ephemeral=True)
            return

        panel_id = secrets.token_hex(6)
        save_recruit_post_panel(
            interaction.guild.id,
            panel_id,
            female_recruit_channel_id=female_recruit_channel.id,
            male_recruit_channel_id=male_recruit_channel.id,
            male_role_id=male_role.id if male_role else None,
            female_role_id=female_role.id if female_role else None,
            day_role_id=day_role.id if day_role else None,
            night_role_id=night_role.id if night_role else None,
            other_channel_id=other_channel.id if other_channel else None,
            log_channel_id=log_channel.id if log_channel else None,
        )

        heading = (title or "📮 募集を出す").strip()
        desc = (description or "下のボタンを押すと、自分だけに入力画面が開きます。").strip()

        await interaction.response.send_message(
            f"✅ 募集パネルを設置しました。\n"
            f"• 男性ユーザー ➡ {female_recruit_channel.mention}\n"
            f"• 女性ユーザー ➡ {male_recruit_channel.mention}",
            ephemeral=True,
        )
        await interaction.channel.send(
            content=f"**{heading}**\n{desc}",
            view=build_recruit_post_view(panel_id),
        )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(RecruitPostButton, RecruitEntryActionButton)
    await bot.add_cog(RecruitPostCog(bot))
