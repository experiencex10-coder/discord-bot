"""雑談募集ボタン。日本時間で昼と深夜の通知ロールを切り替える。"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    get_chat_recruit_panel,
    list_chat_recruit_panels,
    remove_chat_recruit_panels,
    save_chat_recruit_panel,
    update_chat_recruit_panel_message,
)
from utils.interactions import defer_safely, reply_ephemeral

logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9))
COOLDOWN_SEC = 10 * 60
DAY_START_HOUR = 7
NOTE_LIMIT = 200
BUMP_DELAY_SEC = 2.0


def _recruit_panel_id(message: discord.Message) -> str | None:
    for row in message.components:
        for child in getattr(row, "children", []):
            custom_id = getattr(child, "custom_id", "") or ""
            if custom_id.startswith("chat_recruit:"):
                return custom_id.split(":", 1)[1]
    return None


def is_daytime(now: datetime | None = None) -> bool:
    """日本時間の 7:00 以上 24:00 未満なら昼。0:00 以上 7:00 未満なら深夜。"""
    current = now.astimezone(JST) if now is not None else datetime.now(JST)
    return current.hour >= DAY_START_HOUR


def recruit_period(now: datetime | None = None) -> str:
    return "day" if is_daytime(now) else "night"


class ChatRecruitButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"chat_recruit:(?P<panel_id>[0-9a-f]+)",
):
    def __init__(self, panel_id: str) -> None:
        self.panel_id = panel_id
        super().__init__(
            discord.ui.Button(
                label="雑談募集",
                style=discord.ButtonStyle.success,
                custom_id=f"chat_recruit:{panel_id}",
                emoji="💬",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> ChatRecruitButton:
        return cls(match["panel_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("ChatRecruitCog")
        if not isinstance(cog, ChatRecruitCog):
            await interaction.response.send_message("雑談募集を利用できません。", ephemeral=True)
            return
        await cog.open_recruit(interaction, self.panel_id)


class RecruitModal(discord.ui.Modal, title="雑談募集"):
    content = discord.ui.TextInput(
        label="募集内容",
        style=discord.TextStyle.paragraph,
        placeholder="話したいことや、今いる場所を書いてください",
        max_length=NOTE_LIMIT,
        required=True,
    )

    def __init__(self, cog: ChatRecruitCog, panel_id: str) -> None:
        super().__init__()
        self.cog = cog
        self.panel_id = panel_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.send_recruit(interaction, self.panel_id, str(self.content.value))


def _role_recruit_emoji(role_name: str) -> str:
    if "ゲーム" in role_name or "game" in role_name.lower():
        return "🎮"
    if "カラオケ" in role_name or "歌" in role_name:
        return "🎤"
    if "映画" in role_name or "鑑賞" in role_name or "アニメ" in role_name:
        return "🎬"
    if "作業" in role_name or "勉強" in role_name:
        return "💻"
    return "📣"


class RoleRecruitPostView(discord.ui.View):
    """ロールメンション付き募集投稿の参加・募集終了ボタン。"""

    def __init__(self, host_id: int, role_name: str) -> None:
        super().__init__(timeout=6 * 3600)
        self.host_id = host_id
        self.role_name = role_name
        self.participants: list[int] = []

    def _update_embed(self, embed: discord.Embed, *, closed: bool = False) -> discord.Embed:
        new_embed = embed.copy()
        joined_text = (
            " / ".join(f"<@{uid}>" for uid in self.participants)
            if self.participants
            else "まだ参加表明はありません"
        )
        # 既存の「参加者」フィールドを更新または追加
        idx = next((i for i, f in enumerate(new_embed.fields) if f.name.startswith("👥 参加表明")), None)
        field_name = f"👥 参加表明（{len(self.participants)}人）"
        if idx is not None:
            new_embed.set_field_at(idx, name=field_name, value=joined_text, inline=False)
        else:
            new_embed.add_field(name=field_name, value=joined_text, inline=False)
        if closed:
            new_embed.color = discord.Color.light_grey()
            if not (new_embed.title or "").startswith("【終了】"):
                new_embed.title = f"【終了】{new_embed.title or ''}"
        return new_embed

    @discord.ui.button(label="参加する / 取消", style=discord.ButtonStyle.success, emoji="✋")
    async def join_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        uid = interaction.user.id
        if uid == self.host_id:
            await interaction.response.send_message("あなたは募集主です！", ephemeral=True)
            return
        if uid in self.participants:
            self.participants.remove(uid)
        else:
            self.participants.append(uid)
        if interaction.message and interaction.message.embeds:
            embed = self._update_embed(interaction.message.embeds[0])
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.send_message("参加状況を更新しました。", ephemeral=True)

    @discord.ui.button(label="募集終了", style=discord.ButtonStyle.danger, emoji="❌")
    async def close_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        is_admin = isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.manage_messages
        if interaction.user.id != self.host_id and not is_admin:
            await interaction.response.send_message("募集を終了できるのは募集主または運営のみです。", ephemeral=True)
            return
        for c in self.children:
            if isinstance(c, discord.ui.Button):
                c.disabled = True
        if interaction.message and interaction.message.embeds:
            embed = self._update_embed(interaction.message.embeds[0], closed=True)
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.edit_message(view=self)


class RoleRecruitModal(discord.ui.Modal):
    """ゲーム・カラオケ等のロール向け募集入力モーダル。"""

    def __init__(self, role: discord.Role, post_channel_id: int) -> None:
        super().__init__(title=f"{role.name} 募集"[:45])
        self.role = role
        self.post_channel_id = post_channel_id
        self.body = discord.ui.TextInput(
            label="募集内容（ゲーム名・ジャンル・ひとこと等）",
            style=discord.TextStyle.paragraph,
            placeholder="例: ヴァロラント / Apex / ボカロ曲カラオケしませんか？",
            max_length=200,
            required=True,
        )
        self.detail = discord.ui.TextInput(
            label="募集人数・時間（任意）",
            placeholder="例: あと2人 / 今から1時間くらい",
            max_length=60,
            required=False,
        )
        self.add_item(self.body)
        self.add_item(self.detail)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return

        target_ch = (
            interaction.guild.get_channel(self.post_channel_id)
            if self.post_channel_id
            else interaction.channel
        )
        if not isinstance(target_ch, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("⚠️ 募集の投稿先チャンネルが見つかりませんでした。", ephemeral=True)
            return

        emoji = _role_recruit_emoji(self.role.name)
        desc_lines = [str(self.body.value).strip()]
        if str(self.detail.value).strip():
            desc_lines.append("")
            desc_lines.append(f"🕒 **人数・時間**: {str(self.detail.value).strip()}")
        if interaction.user.voice and interaction.user.voice.channel:
            desc_lines.append(f"🎙️ **待機VC**: {interaction.user.voice.channel.mention}")

        embed = discord.Embed(
            title=f"{emoji} {self.role.name}募集",
            description="\n".join(desc_lines),
            color=self.role.color if self.role.color.value != 0 else discord.Color.blurple(),
        )
        embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="👥 参加表明（0人）", value="まだ参加表明はありません", inline=False)
        embed.set_footer(text="参加したい方は下の「✋ 参加する / 取消」ボタンを押してください")

        await defer_safely(interaction, ephemeral=True)
        try:
            await target_ch.send(
                content=f"{self.role.mention} {interaction.user.mention} さんが **{self.role.name}** を募集しています！",
                embed=embed,
                view=RoleRecruitPostView(interaction.user.id, self.role.name),
                allowed_mentions=discord.AllowedMentions(roles=True, users=True),
            )
            await reply_ephemeral(interaction, f"✅ {self.role.mention} 向けに募集を投稿しました（{target_ch.mention}）。")
        except (discord.Forbidden, discord.HTTPException) as e:
            await reply_ephemeral(interaction, f"❌ 募集を投稿できませんでした: {e}")


class RoleRecruitButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"role_recruit:(?P<role_id>[0-9]+):(?P<channel_id>[0-9]+)",
):
    """Bot再起動後も動作する、指定ロールへのメンション付き募集ボタン。"""

    def __init__(
        self,
        role_id: int,
        channel_id: int = 0,
        label: str = "募集する",
        emoji: str = "📣",
        style: discord.ButtonStyle = discord.ButtonStyle.primary,
    ) -> None:
        self.role_id = role_id
        self.channel_id = channel_id
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                emoji=emoji,
                style=style,
                custom_id=f"role_recruit:{role_id}:{channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> RoleRecruitButton:
        return cls(
            role_id=int(match["role_id"]),
            channel_id=int(match["channel_id"]),
            label=item.label or "募集する",
            emoji=str(item.emoji) if item.emoji else "📣",
            style=item.style or discord.ButtonStyle.primary,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        role = interaction.guild.get_role(self.role_id)
        if role is None:
            await interaction.response.send_message("⚠️ 対象のロールが見つかりませんでした。", ephemeral=True)
            return
        await interaction.response.send_modal(RoleRecruitModal(role, self.channel_id))


class ChatRecruitCog(commands.Cog):
    """雑談募集パネルを管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._cooldowns: dict[tuple[int, int], float] = {}
        self._bump_tasks: dict[int, asyncio.Task[None]] = {}
        self._scanned_channels: set[int] = set()
        self._bump_locks: dict[int, asyncio.Lock] = {}

    def _admin_only(self, interaction: discord.Interaction) -> bool:
        member = interaction.user
        return isinstance(member, discord.Member) and member.guild_permissions.administrator

    async def open_recruit(self, interaction: discord.Interaction, panel_id: str) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if get_chat_recruit_panel(interaction.guild.id, panel_id) is None:
            await interaction.response.send_message(
                "この募集ボタンの設定が見つかりません。管理者に再設置を頼んでください。",
                ephemeral=True,
            )
            return
        if interaction.channel is not None and interaction.message is not None:
            update_chat_recruit_panel_message(
                interaction.guild.id,
                panel_id,
                interaction.channel.id,
                interaction.message.id,
            )
        wait = self._cooldown_left(interaction.guild.id, interaction.user.id)
        if wait is not None:
            minutes, seconds = divmod(wait, 60)
            await interaction.response.send_message(
                f"連続では募集できません。あと {minutes}分{seconds}秒 待ってください。",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(RecruitModal(self, panel_id))

    def _cooldown_left(self, guild_id: int, user_id: int) -> int | None:
        last = self._cooldowns.get((guild_id, user_id), 0.0)
        left = COOLDOWN_SEC - (time.monotonic() - last)
        if left <= 0:
            return None
        return int(left)

    async def send_recruit(
        self,
        interaction: discord.Interaction,
        panel_id: str,
        note: str,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return

        panel = get_chat_recruit_panel(interaction.guild.id, panel_id)
        if panel is None:
            await interaction.response.send_message(
                "この募集ボタンの設定が見つかりません。管理者に再設置を頼んでください。",
                ephemeral=True,
            )
            return

        key = (interaction.guild.id, interaction.user.id)
        wait = self._cooldown_left(interaction.guild.id, interaction.user.id)
        if wait is not None:
            minutes, seconds = divmod(wait, 60)
            await interaction.response.send_message(
                f"連続では募集できません。あと {minutes}分{seconds}秒 待ってください。",
                ephemeral=True,
            )
            return

        note = note.strip()
        if not note or len(note) > NOTE_LIMIT:
            await interaction.response.send_message(
                f"募集内容は1〜{NOTE_LIMIT}文字で入力してください。",
                ephemeral=True,
            )
            return

        period = recruit_period()
        role_id = panel["day_role_id"] if period == "day" else panel["night_role_id"]
        role = interaction.guild.get_role(int(role_id))
        if role is None:
            await interaction.response.send_message(
                "通知ロールが見つかりません。管理者に再設置を頼んでください。",
                ephemeral=True,
            )
            return

        label = "昼" if period == "day" else "深夜"
        embed = discord.Embed(
            title="雑談募集",
            description=note,
            color=0x3DDC97,
        )
        embed.set_author(
            name=interaction.user.display_name,
            icon_url=interaction.user.display_avatar.url,
        )
        channel = interaction.channel
        if not isinstance(channel, discord.abc.Messageable):
            await interaction.response.send_message("この場所には募集を出せません。", ephemeral=True)
            return

        acknowledged = await defer_safely(interaction, ephemeral=True)
        try:
            await channel.send(
                role.mention,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(
                    everyone=False,
                    users=False,
                    roles=[role],
                ),
            )
        except discord.HTTPException:
            logger.warning("雑談募集を送れませんでした: guild=%s", interaction.guild.id)
            if acknowledged:
                await interaction.followup.send("募集を送れませんでした。", ephemeral=True)
            return

        self._cooldowns[key] = time.monotonic()
        if acknowledged:
            await interaction.followup.send(f"{label}の雑談募集を出しました。", ephemeral=True)

    @app_commands.command(
        name="chat_recruit_panel",
        description="雑談募集ボタンを設置します。昼と深夜で通知ロールを分けられます",
    )
    @app_commands.describe(
        day_role="昼（7:00〜24:00）にメンションするロール",
        night_role="深夜（0:00〜7:00）にメンションするロール",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def chat_recruit_panel(
        self,
        interaction: discord.Interaction,
        day_role: discord.Role,
        night_role: discord.Role,
    ) -> None:
        assert interaction.guild is not None
        if not self._admin_only(interaction):
            await interaction.response.send_message(
                "このボタンを設置できるのは、管理権限がある人だけです。",
                ephemeral=True,
            )
            return

        for role in (day_role, night_role):
            if role.is_default():
                await interaction.response.send_message(
                    "@everyone は通知ロールにできません。",
                    ephemeral=True,
                )
                return

        panel_id = secrets.token_hex(4)
        save_chat_recruit_panel(
            interaction.guild.id,
            panel_id,
            day_role.id,
            night_role.id,
        )

        view = discord.ui.View(timeout=None)
        view.add_item(ChatRecruitButton(panel_id))

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            sent = await interaction.channel.send("雑談募集", view=view)
            update_chat_recruit_panel_message(
                interaction.guild.id,
                panel_id,
                interaction.channel.id,
                sent.id,
            )
            await interaction.response.send_message(
                "✅ 雑談募集ボタンを設置しました。",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "このチャンネルにはパネルを設置できません。",
                ephemeral=True,
            )

    @app_commands.command(
        name="chat_recruit_off",
        description="テキストチャンネルから雑談募集ボタンを消します",
    )
    @app_commands.describe(
        channel="ボタンを消すテキストチャンネル。省略時は今のチャンネル",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def chat_recruit_off(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
    ) -> None:
        assert interaction.guild is not None
        if not self._admin_only(interaction):
            await interaction.response.send_message(
                "このボタンを消せるのは、管理権限がある人だけです。",
                ephemeral=True,
            )
            return

        target = channel or interaction.channel
        if not isinstance(target, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message(
                "テキストチャンネルで実行するか、チャンネルを指定してください。",
                ephemeral=True,
            )
            return

        acknowledged = await defer_safely(interaction, ephemeral=True)
        if not acknowledged:
            return

        self._cancel_bump(target.id)
        deleted, failed, panel_ids = await self._delete_recruit_buttons(target)
        for panel_id, panel in list_chat_recruit_panels(interaction.guild.id).items():
            if int(panel.get("channel_id") or 0) == target.id:
                panel_ids.add(panel_id)
        remove_chat_recruit_panels(interaction.guild.id, sorted(panel_ids))
        self._scanned_channels.discard(target.id)

        if failed:
            await reply_ephemeral(
                interaction,
                f"雑談募集ボタンを {deleted} 件消しました。{failed} 件は消せませんでした。Botのメッセージ管理権限を確認してください。",
            )
            return
        if deleted == 0:
            await reply_ephemeral(
                interaction,
                f"{target.mention} に消す雑談募集ボタンはありませんでした。",
            )
            return
        await reply_ephemeral(
            interaction,
            f"✅ {target.mention} から雑談募集ボタンを {deleted} 件消しました。",
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or not isinstance(
            message.channel, (discord.TextChannel, discord.Thread)
        ):
            return
        await self._discover_panels(message.channel)
        panel_ids = self._panel_ids_in_channel(message.guild.id, message.channel.id)
        if not panel_ids:
            return
        # ボタン自身の投稿では動かさない。保存前に届いても、追加が止まらなくなるのを防ぐ。
        if (
            self.bot.user is not None
            and message.author.id == self.bot.user.id
            and _recruit_panel_id(message) is not None
        ):
            return
        self._schedule_bump(message.channel)

    def _panel_ids_in_channel(self, guild_id: int, channel_id: int) -> list[str]:
        found: list[tuple[int, str]] = []
        for panel_id, panel in list_chat_recruit_panels(guild_id).items():
            if int(panel.get("channel_id") or 0) != channel_id:
                continue
            found.append((int(panel.get("message_id") or 0), panel_id))
        if not found:
            return []
        found.sort()
        return [found[-1][1]]

    async def _discover_panels(self, channel: discord.TextChannel | discord.Thread) -> None:
        if channel.guild is None or channel.id in self._scanned_channels:
            return
        panels = list_chat_recruit_panels(channel.guild.id)
        missing = [
            panel_id
            for panel_id, panel in panels.items()
            if not panel.get("channel_id") or not panel.get("message_id")
        ]
        if not missing:
            self._scanned_channels.add(channel.id)
            return
        self._scanned_channels.add(channel.id)
        try:
            async for msg in channel.history(limit=100):
                if self.bot.user is None or msg.author.id != self.bot.user.id:
                    continue
                for row in msg.components:
                    for child in getattr(row, "children", []):
                        custom_id = getattr(child, "custom_id", "") or ""
                        if not custom_id.startswith("chat_recruit:"):
                            continue
                        panel_id = custom_id.split(":", 1)[1]
                        if panel_id in missing:
                            update_chat_recruit_panel_message(
                                channel.guild.id,
                                panel_id,
                                channel.id,
                                msg.id,
                            )
        except discord.HTTPException:
            self._scanned_channels.discard(channel.id)
            logger.warning("雑談募集ボタンの位置を確認できませんでした: channel=%s", channel.id)

    def _cancel_bump(self, channel_id: int) -> None:
        previous = self._bump_tasks.pop(channel_id, None)
        if previous is not None and not previous.done():
            previous.cancel()

    def _schedule_bump(self, channel: discord.TextChannel | discord.Thread) -> None:
        self._cancel_bump(channel.id)
        self._bump_tasks[channel.id] = asyncio.create_task(self._bump_later(channel))

    async def _delete_recruit_buttons(
        self,
        channel: discord.TextChannel | discord.Thread,
    ) -> tuple[int, int, set[str]]:
        deleted = 0
        failed = 0
        panel_ids: set[str] = set()
        if self.bot.user is None:
            return deleted, failed, panel_ids
        try:
            async for msg in channel.history(limit=300):
                if msg.author.id != self.bot.user.id:
                    continue
                panel_id = _recruit_panel_id(msg)
                if panel_id is None:
                    continue
                panel_ids.add(panel_id)
                try:
                    await msg.delete()
                    deleted += 1
                except discord.NotFound:
                    deleted += 1
                except discord.HTTPException:
                    failed += 1
                    logger.warning(
                        "雑談募集ボタンを消せませんでした: channel=%s message=%s",
                        channel.id,
                        msg.id,
                    )
        except discord.HTTPException:
            failed += 1
            logger.warning("雑談募集ボタンを確認できませんでした: channel=%s", channel.id)
        return deleted, failed, panel_ids

    async def _bump_later(self, channel: discord.TextChannel | discord.Thread) -> None:
        try:
            await asyncio.sleep(BUMP_DELAY_SEC)
            await self._bump_channel(channel)
        except asyncio.CancelledError:
            return

    async def _bump_channel(self, channel: discord.TextChannel | discord.Thread) -> None:
        if channel.guild is None or self.bot.user is None:
            return
        lock = self._bump_locks.setdefault(channel.id, asyncio.Lock())
        async with lock:
            panel_ids = self._panel_ids_in_channel(channel.guild.id, channel.id)
            if not panel_ids:
                return
            panel_id = panel_ids[0]
            panel = get_chat_recruit_panel(channel.guild.id, panel_id)
            if panel is None:
                return
            message_id = int(panel.get("message_id") or 0)
            if message_id and channel.last_message_id == message_id:
                await self._delete_extra_panels(channel, message_id)
                return

            view = discord.ui.View(timeout=None)
            view.add_item(ChatRecruitButton(panel_id))
            try:
                sent = await channel.send("雑談募集", view=view)
            except discord.HTTPException:
                logger.warning("雑談募集ボタンを下へ移せませんでした: channel=%s", channel.id)
                return
            update_chat_recruit_panel_message(
                channel.guild.id,
                panel_id,
                channel.id,
                sent.id,
            )
            await self._delete_extra_panels(channel, sent.id)

    async def _delete_extra_panels(
        self,
        channel: discord.TextChannel | discord.Thread,
        keep_id: int,
    ) -> None:
        if self.bot.user is None:
            return
        try:
            async for msg in channel.history(limit=50):
                if msg.id == keep_id:
                    continue
                if msg.author.id != self.bot.user.id or _recruit_panel_id(msg) is None:
                    continue
                try:
                    await msg.delete()
                except discord.NotFound:
                    pass
                except discord.HTTPException:
                    logger.warning(
                        "古い雑談募集ボタンを消せませんでした: channel=%s message=%s",
                        channel.id,
                        msg.id,
                    )
        except discord.HTTPException:
            logger.warning("雑談募集ボタンの重複を確認できませんでした: channel=%s", channel.id)


    @app_commands.command(
        name="other_recruit_panel",
        description="ゲーム・カラオケ等のロール向けにメンション付き募集をかけられるパネルを設置します",
    )
    @app_commands.describe(
        role1="募集対象ロール 1（例: @ゲーム）",
        role2="募集対象ロール 2（例: @カラオケ）",
        role3="募集対象ロール 3（任意）",
        role4="募集対象ロール 4（任意）",
        role5="募集対象ロール 5（任意）",
        title="パネルの見出し（省略時: その他募集）",
        description="説明文（省略時はゲーム・カラオケ募集の案内文）",
        post_channel="募集を投稿するチャンネル（省略時はこのチャンネル）",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def other_recruit_panel(
        self,
        interaction: discord.Interaction,
        role1: discord.Role,
        role2: discord.Role | None = None,
        role3: discord.Role | None = None,
        role4: discord.Role | None = None,
        role5: discord.Role | None = None,
        title: str = "その他募集",
        description: str = "一緒にゲームやカラオケを楽しみませんか？\n募集したい内容のボタンを押してください。",
        post_channel: discord.TextChannel | None = None,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("テキストチャンネルで実行してください。", ephemeral=True)
            return

        roles = list(dict.fromkeys(r for r in (role1, role2, role3, role4, role5) if r is not None))
        role_lines = "\n".join(r.mention for r in roles)
        embed = discord.Embed(
            title=title,
            description=f"{description.replace('\\n', chr(10))}\n\n{role_lines}",
            color=discord.Color.blurple(),
        )

        styles = (
            discord.ButtonStyle.primary,
            discord.ButtonStyle.success,
            discord.ButtonStyle.secondary,
            discord.ButtonStyle.primary,
            discord.ButtonStyle.success,
        )
        target_cid = post_channel.id if post_channel is not None else 0
        view = discord.ui.View(timeout=None)
        for idx, role in enumerate(roles):
            view.add_item(
                RoleRecruitButton(
                    role_id=role.id,
                    channel_id=target_cid,
                    label=f"{role.name}募集",
                    emoji=_role_recruit_emoji(role.name),
                    style=styles[idx % len(styles)],
                )
            )

        await defer_safely(interaction, ephemeral=True)
        await interaction.channel.send(embed=embed, view=view)
        await reply_ephemeral(interaction, "✅ ロールメンション付きの募集パネルを設置しました。")


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(ChatRecruitButton)
    bot.add_dynamic_items(RoleRecruitButton)
    await bot.add_cog(ChatRecruitCog(bot))
