"""ユーザー同士でクリスマスカードを送る。"""

from __future__ import annotations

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
    """クリスマスカード送信を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="christmas_card",
        description="ほかのメンバーにクリスマスカードを送ります",
    )
    @app_commands.describe(
        user="カードを送る相手",
        message="カードの To のところに書くメッセージ",
    )
    @app_commands.guild_only()
    async def christmas_card(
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
                "Botにはカードを送れません。",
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
            logger.warning("クリスマスカード用のアイコン取得に失敗しました: user=%s", sender.id)
            avatar_bytes = None

        try:
            card_bytes = render_christmas_card(
                sender_name=sender.display_name,
                recipient_name=user.display_name,
                message=text,
                avatar_bytes=avatar_bytes,
            )
        except OSError:
            logger.exception("クリスマスカードを描けませんでした")
            await reply_ephemeral(interaction, "カードを作れませんでした。")
            return

        filename = "christmas_card.png"
        try:
            await user.send(
                f"{sender.mention} さんからクリスマスカードが届きました。",
                file=discord.File(io.BytesIO(card_bytes), filename=filename),
            )
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                f"{user.mention} さんのDMが閉じているため、カードを送れませんでした。",
            )
            return
        except discord.HTTPException:
            logger.warning("クリスマスカードのDM送信に失敗しました: user=%s", user.id)
            await reply_ephemeral(interaction, "カードを送れませんでした。")
            return

        await interaction.followup.send(
            f"{user.mention} さんにクリスマスカードを送りました。",
            file=discord.File(io.BytesIO(card_bytes), filename=filename),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChristmasCardCog(bot))
