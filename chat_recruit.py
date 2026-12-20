"""雑談募集ボタン。日本時間で昼と深夜の通知ロールを切り替える。"""

from __future__ import annotations

import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import get_chat_recruit_panel, save_chat_recruit_panel
from utils.interactions import defer_safely

logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9))
COOLDOWN_SEC = 10 * 60
DAY_START_HOUR = 7
NOTE_LIMIT = 200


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


class ChatRecruitCog(commands.Cog):
    """雑談募集パネルを管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._cooldowns: dict[tuple[int, int], float] = {}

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
            await interaction.channel.send("雑談募集", view=view)
            await interaction.response.send_message(
                "✅ 雑談募集ボタンを設置しました。",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "このチャンネルにはパネルを設置できません。",
                ephemeral=True,
            )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(ChatRecruitButton)
    await bot.add_cog(ChatRecruitCog(bot))
