"""Botからサーバーのチャンネル、または個人のDMへメッセージを送る。"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)

MESSAGE_LIMIT = 1800


def _normalize_message(message: str) -> str:
    return message.replace("\\n", "\n").strip()


class MessengerCog(commands.Cog):
    """運営がBot名義でメッセージを送るCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="send_channel",
        description="指定したテキストチャンネルに、Botからメッセージを送ります",
    )
    @app_commands.describe(
        channel="送る先のテキストチャンネル",
        message="送る文章。\\n で改行できます",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def send_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message: str,
    ) -> None:
        text = _normalize_message(message)
        if not text:
            await interaction.response.send_message("メッセージを入力してください。", ephemeral=True)
            return
        if len(text) > MESSAGE_LIMIT:
            await interaction.response.send_message(
                f"メッセージは{MESSAGE_LIMIT}文字までです。",
                ephemeral=True,
            )
            return

        try:
            await channel.send(text)
        except discord.Forbidden:
            await interaction.response.send_message(
                f"{channel.mention} に送信できません。Botの権限を確認してください。",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception("チャンネルへの送信に失敗しました")
            await interaction.response.send_message("メッセージを送れませんでした。", ephemeral=True)
            return

        await interaction.response.send_message(
            f"{channel.mention} に送信しました。",
            ephemeral=True,
        )

    @app_commands.command(
        name="send_dm",
        description="指定したメンバーに、BotからDMを送ります",
    )
    @app_commands.describe(
        user="送る相手",
        message="送る文章。\\n で改行できます",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def send_dm(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        message: str,
    ) -> None:
        if user.bot:
            await interaction.response.send_message("BotにはDMを送れません。", ephemeral=True)
            return

        text = _normalize_message(message)
        if not text:
            await interaction.response.send_message("メッセージを入力してください。", ephemeral=True)
            return
        if len(text) > MESSAGE_LIMIT:
            await interaction.response.send_message(
                f"メッセージは{MESSAGE_LIMIT}文字までです。",
                ephemeral=True,
            )
            return

        try:
            await user.send(text)
        except discord.Forbidden:
            await interaction.response.send_message(
                f"{user.mention} さんにDMを送れませんでした。相手のDM設定を確認してください。",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception("DM送信に失敗しました")
            await interaction.response.send_message("DMを送れませんでした。", ephemeral=True)
            return

        await interaction.response.send_message(
            f"{user.mention} さんにDMを送りました。",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MessengerCog(bot))
