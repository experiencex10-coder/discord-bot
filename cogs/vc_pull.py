"""指定のテキストチャンネルでユーザーをメンションすると、その人を指定VCへ移動する。"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import clear_vc_pull, get_vc_pull, save_vc_pull

logger = logging.getLogger(__name__)


class VcPullCog(commands.Cog):
    """指定チャンネルのメンションによるVC移動を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _admin_only(self, interaction: discord.Interaction) -> bool:
        member = interaction.user
        return isinstance(member, discord.Member) and member.guild_permissions.administrator

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or message.webhook_id:
            return
        if not isinstance(message.author, discord.Member):
            return

        rule = get_vc_pull(message.guild.id)
        if rule is None:
            return
        text_channel_id = int(rule.get("text_channel_id") or 0)
        if not text_channel_id or message.channel.id != text_channel_id:
            return
        if not message.mentions:
            return

        channel = message.guild.get_channel(int(rule.get("voice_channel_id") or 0))
        if not isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            return

        moved: list[str] = []
        skipped: list[str] = []
        for user in message.mentions:
            target = message.guild.get_member(user.id)
            if target is None or target.bot or target.id == message.author.id:
                continue
            if target.voice is None or target.voice.channel is None:
                skipped.append(f"{target.mention} はボイスにいません")
                continue
            if target.voice.channel.id == channel.id:
                skipped.append(f"{target.mention} はすでに {channel.mention} にいます")
                continue
            try:
                await target.move_to(channel, reason=f"メンションによる移動 by {message.author}")
            except discord.Forbidden:
                skipped.append(f"{target.mention} を移動できませんでした")
                logger.warning("VC移動の権限がありません: guild=%s user=%s", message.guild.id, target.id)
                continue
            except discord.HTTPException:
                skipped.append(f"{target.mention} を移動できませんでした")
                logger.warning("VC移動に失敗しました: guild=%s user=%s", message.guild.id, target.id)
                continue
            moved.append(target.mention)

        if not moved and not skipped:
            return
        lines: list[str] = []
        if moved:
            lines.append(f"{' '.join(moved)} を {channel.mention} へ移動しました。")
        lines.extend(skipped)
        try:
            await message.channel.send(
                "\n".join(lines),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.warning("VC移動の結果を送れませんでした: guild=%s", message.guild.id)

    @app_commands.command(
        name="vc_pull_set",
        description="指定のテキストチャンネルでユーザーをメンションすると、その人を指定VCへ移動します",
    )
    @app_commands.describe(
        text_channel="ここでユーザーをメンションすると移動します",
        voice_channel="移動先のボイスチャンネル",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def vc_pull_set(
        self,
        interaction: discord.Interaction,
        text_channel: discord.TextChannel,
        voice_channel: discord.VoiceChannel,
    ) -> None:
        assert interaction.guild is not None
        if not self._admin_only(interaction):
            await interaction.response.send_message(
                "この設定ができるのは、管理権限がある人だけです。",
                ephemeral=True,
            )
            return
        save_vc_pull(interaction.guild.id, text_channel.id, voice_channel.id)
        await interaction.response.send_message(
            f"✅ {text_channel.mention} でユーザーをメンションすると、{voice_channel.mention} へ移動します。\n"
            "相手は先にボイスへ入っている必要があります。",
            ephemeral=True,
        )

    @app_commands.command(name="vc_pull_off", description="メンションによるVC移動をオフにします")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def vc_pull_off(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        if not self._admin_only(interaction):
            await interaction.response.send_message(
                "この設定ができるのは、管理権限がある人だけです。",
                ephemeral=True,
            )
            return
        clear_vc_pull(interaction.guild.id)
        await interaction.response.send_message("✅ メンションによるVC移動をオフにしました。", ephemeral=True)

    @app_commands.command(name="vc_pull_status", description="メンションによるVC移動の設定を表示します")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def vc_pull_status(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        rule = get_vc_pull(interaction.guild.id)
        if rule is None or not rule.get("text_channel_id"):
            await interaction.response.send_message("メンションによるVC移動はオフです。", ephemeral=True)
            return
        text_channel = interaction.guild.get_channel(int(rule.get("text_channel_id") or 0))
        voice_channel = interaction.guild.get_channel(int(rule.get("voice_channel_id") or 0))
        text_label = text_channel.mention if text_channel is not None else "見つからないチャンネル"
        voice_label = voice_channel.mention if voice_channel is not None else "見つからないチャンネル"
        await interaction.response.send_message(
            f"メンションする場所: {text_label}\n移動先: {voice_label}",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(VcPullCog(bot))
