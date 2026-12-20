"""すべてのVCの入室・退出・移動と、VC内チャットを指定チャンネルへ記録する。"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import get_guild_config, update_guild_config

logger = logging.getLogger(__name__)


def _is_voice(channel: discord.abc.GuildChannel | None) -> bool:
    return isinstance(channel, (discord.VoiceChannel, discord.StageChannel))


class VcLogCog(commands.Cog):
    """VCの入退室ログを管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _log_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel_id = get_guild_config(guild.id).get("vc_log_channel_id")
        if not channel_id:
            return None
        channel = guild.get_channel(int(channel_id))
        if isinstance(channel, discord.TextChannel):
            return channel
        return None

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot:
            return
        before_ch = before.channel if _is_voice(before.channel) else None
        after_ch = after.channel if _is_voice(after.channel) else None
        if before_ch is after_ch or (
            before_ch is not None
            and after_ch is not None
            and before_ch.id == after_ch.id
        ):
            return

        log_channel = self._log_channel(member.guild)
        if log_channel is None:
            return

        name = discord.utils.escape_markdown(member.display_name)
        if before_ch is None and after_ch is not None:
            text = f"🔊 **{name}** が {after_ch.mention} に参加しました"
            color = discord.Color.green()
        elif before_ch is not None and after_ch is None:
            text = f"🔇 **{name}** が {before_ch.mention} から退出しました"
            color = discord.Color.red()
        elif before_ch is not None and after_ch is not None:
            text = f"↔️ **{name}** が {before_ch.mention} から {after_ch.mention} に移動しました"
            color = discord.Color.gold()
        else:
            return

        embed = discord.Embed(description=text, color=color)
        embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
        try:
            await log_channel.send(
                embed=embed,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.warning(
                "VCログを送れませんでした: guild=%s channel=%s",
                member.guild.id,
                log_channel.id,
            )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or message.webhook_id:
            return
        if not isinstance(message.channel, (discord.VoiceChannel, discord.StageChannel)):
            return
        if message.type not in (discord.MessageType.default, discord.MessageType.reply):
            return

        log_channel = self._log_channel(message.guild)
        if log_channel is None or log_channel.id == message.channel.id:
            return

        content = (message.content or "").strip()
        extras: list[str] = []
        for attachment in message.attachments:
            extras.append(attachment.url)
        for sticker in message.stickers:
            extras.append(f"スタンプ: {sticker.name}")
        if not content and not extras:
            content = "（本文を取得できませんでした）"

        body = content
        if extras:
            body = (body + "\n" if body else "") + "\n".join(extras)
        if len(body) > 1800:
            body = body[:1800] + "…"

        embed = discord.Embed(
            description=body,
            color=discord.Color.blurple(),
        )
        embed.set_author(
            name=message.author.display_name,
            icon_url=message.author.display_avatar.url,
        )
        embed.add_field(name="VC", value=message.channel.mention, inline=True)
        try:
            await log_channel.send(
                embed=embed,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.warning(
                "VCチャットログを送れませんでした: guild=%s channel=%s",
                message.guild.id,
                log_channel.id,
            )

    @app_commands.command(
        name="vc_log_set",
        description="すべてのVCの入退室とVC内チャットを送るテキストチャンネルを設定します",
    )
    @app_commands.describe(channel="VCのインチャログを送るテキストチャンネル")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def vc_log_set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        assert interaction.guild is not None
        update_guild_config(interaction.guild.id, {"vc_log_channel_id": channel.id})
        await interaction.response.send_message(
            f"✅ VCの入退室とVC内チャットを {channel.mention} に送るようにしました。作成した一時VCも対象です。",
            ephemeral=True,
        )

    @app_commands.command(name="vc_log_off", description="VCの入退室ログをオフにします")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def vc_log_off(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        update_guild_config(interaction.guild.id, {"vc_log_channel_id": None})
        await interaction.response.send_message(
            "🔕 VCの入退室ログをオフにしました。",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(VcLogCog(bot))
