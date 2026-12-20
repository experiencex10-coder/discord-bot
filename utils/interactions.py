"""スラッシュコマンドの最初の応答を安定させる。"""

from __future__ import annotations

import asyncio
import logging

import discord

logger = logging.getLogger(__name__)


async def interaction_acknowledged(interaction: discord.Interaction) -> bool:
    """Discord側に最初の応答が残っているかを確認する。"""
    for _ in range(4):
        try:
            await interaction.original_response()
            return True
        except discord.NotFound:
            await asyncio.sleep(0.35)
        except discord.HTTPException:
            await asyncio.sleep(0.35)
    return False


async def defer_safely(interaction: discord.Interaction, *, ephemeral: bool = False) -> bool:
    """保留する。Discordが誤って Unknown interaction を返しても、応答済みなら続行する。"""
    try:
        await interaction.response.defer(ephemeral=ephemeral)
        return True
    except discord.HTTPException as exc:
        if exc.code not in (10062, 40060):
            raise
        logger.warning("保留応答が %s になりました。応答の有無を確認します。", exc.code)

    if await interaction_acknowledged(interaction):
        logger.warning("保留はDiscord側で受け付け済みだったので、処理を続けます。")
        return True
    return False


async def reply_ephemeral(interaction: discord.Interaction, content: str) -> None:
    """保留前ならそのまま返し、保留後ならフォローアップする。"""
    try:
        if interaction.response.is_done():
            await interaction.followup.send(content, ephemeral=True)
        else:
            await interaction.response.send_message(content, ephemeral=True)
    except discord.HTTPException:
        await reply_safely(interaction, content, ephemeral=True)


async def reply_safely(
    interaction: discord.Interaction,
    content: str,
    *,
    ephemeral: bool = False,
) -> None:
    """フォローアップを送り、使えなければチャンネルへ送る。"""
    try:
        if interaction.response.is_done() or await interaction_acknowledged(interaction):
            await interaction.followup.send(content, ephemeral=ephemeral)
            return
    except discord.HTTPException:
        logger.warning("フォローアップを送れませんでした", exc_info=True)

    channel = interaction.channel
    if isinstance(channel, discord.abc.Messageable):
        prefix = "" if ephemeral else f"{interaction.user.mention} "
        await channel.send(f"{prefix}{content}")
