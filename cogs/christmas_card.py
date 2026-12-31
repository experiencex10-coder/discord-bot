"""ユーザー同士で年賀状カードを送る（旧クリスマスカード機能を年賀状仕様へ切替）。"""

from __future__ import annotations

import asyncio
import io
import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils.christmas_card import message_lines, render_christmas_card
from utils.interactions import defer_safely, reply_ephemeral

logger = logging.getLogger(__name__)

MESSAGE_LIMIT = 80


class ChristmasCardCog(commands.Cog):
    """年賀状カード送信を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _send_newyear_card(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        message: str,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使えます。",
                ephemeral=True,
            )
            return
        if user.bot:
            await interaction.response.send_message(
                "Botには年賀状を送れません。",
                ephemeral=True,
            )
            return
        if user.id == interaction.user.id:
            await interaction.response.send_message(
                "自分以外のメンバーを指定してください。",
                ephemeral=True,
            )
            return

        text = message.replace("\\n", "\n").strip()
        if not text:
            await interaction.response.send_message(
                "メッセージを入力してください。",
                ephemeral=True,
            )
            return
        if len(text) > MESSAGE_LIMIT:
            await interaction.response.send_message(
                f"メッセージは{MESSAGE_LIMIT}文字までです。",
                ephemeral=True,
            )
            return
        if message_lines(text) is None:
            await interaction.response.send_message(
                "メッセージはカードの3行に収まる長さにしてください。",
                ephemeral=True,
            )
            return

        acknowledged = await defer_safely(interaction, ephemeral=True)
        if not acknowledged:
            return

        sender = interaction.user
        try:
            avatar_bytes = await sender.display_avatar.replace(size=256, format="png").read()
        except discord.HTTPException:
            logger.warning("年賀状用のアイコン取得に失敗しました: user=%s", sender.id)
            avatar_bytes = None

        try:
            card_bytes = await asyncio.to_thread(
                render_christmas_card,
                sender_name=sender.display_name,
                recipient_name=user.display_name,
                message=text,
                avatar_bytes=avatar_bytes,
            )
        except OSError:
            logger.exception("年賀状を描けませんでした")
            await reply_ephemeral(interaction, "年賀状を作れませんでした。")
            return

        filename = "newyear_card.png"
        try:
            await user.send(
                f"🎍 {sender.mention} さんから年賀状が届きました！",
                file=discord.File(io.BytesIO(card_bytes), filename=filename),
            )
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                f"{user.mention} さんのDMが閉じているため、年賀状を送れませんでした。",
            )
            return
        except discord.HTTPException:
            logger.warning("年賀状のDM送信に失敗しました: user=%s", user.id)
            await reply_ephemeral(interaction, "年賀状を送れませんでした。")
            return

        await interaction.followup.send(
            f"🎍 {user.mention} さんに年賀状を送りました！",
            file=discord.File(io.BytesIO(card_bytes), filename=filename),
            ephemeral=True,
        )

    @app_commands.command(
        name="newyear_card",
        description="ほかのメンバーに年賀状（DM）を送ります",
    )
    @app_commands.describe(
        user="年賀状を送る相手",
        message="カードに書くメッセージ（3行まで・\\nで改行可）",
    )
    @app_commands.guild_only()
    async def newyear_card(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        message: str,
    ) -> None:
        await self._send_newyear_card(interaction, user, message)

    @app_commands.command(
        name="christmas_card",
        description="ほかのメンバーに年賀状（DM）を送ります",
    )
    @app_commands.describe(
        user="年賀状を送る相手",
        message="カードに書くメッセージ（3行まで・\\nで改行可）",
    )
    @app_commands.guild_only()
    async def christmas_card(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        message: str,
    ) -> None:
        await self._send_newyear_card(interaction, user, message)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChristmasCardCog(bot))
