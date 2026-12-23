"""匿名募集・名前あり募集パネル。ボタンを押すと本人だけの入力画面（モーダル）が開く。"""

from __future__ import annotations

import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)

MAX_CONTENT_LEN = 500
COOLDOWN_SEC = 30


class RecruitPostButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"recruit_post:(?P<mode>anon|named):(?P<target_ch>[0-9]+):(?P<log_ch>[0-9]+)",
):
    """Bot再起動後も動作する永続の『匿名募集』『名前あり募集』ボタン。"""

    def __init__(self, mode: str, target_channel_id: int, log_channel_id: int = 0) -> None:
        self.mode = mode
        self.target_channel_id = target_channel_id
        self.log_channel_id = log_channel_id
        is_named = mode == "named"
        super().__init__(
            discord.ui.Button(
                label="名前あり募集" if is_named else "匿名募集",
                style=discord.ButtonStyle.primary if is_named else discord.ButtonStyle.secondary,
                custom_id=f"recruit_post:{mode}:{target_channel_id}:{log_channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> RecruitPostButton:
        return cls(
            match["mode"],
            int(match["target_ch"]),
            int(match["log_ch"]),
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("RecruitPostCog")
        if not isinstance(cog, RecruitPostCog):
            await interaction.response.send_message("募集機能を利用できません。", ephemeral=True)
            return
        await cog.open_modal(
            interaction,
            mode=self.mode,
            target_channel_id=self.target_channel_id,
            log_channel_id=self.log_channel_id,
        )


def build_recruit_post_view(target_channel_id: int, log_channel_id: int = 0) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(RecruitPostButton("anon", target_channel_id, log_channel_id))
    view.add_item(RecruitPostButton("named", target_channel_id, log_channel_id))
    return view


class RecruitPostModal(discord.ui.Modal):
    """本人だけに見える募集内容の入力画面。"""

    body = discord.ui.TextInput(
        label="募集内容",
        style=discord.TextStyle.paragraph,
        placeholder="例：個通のお誘いになります",
        max_length=MAX_CONTENT_LEN,
        required=True,
    )

    def __init__(
        self,
        cog: RecruitPostCog,
        *,
        mode: str,
        target_channel_id: int,
        log_channel_id: int,
    ) -> None:
        super().__init__(title="名前あり募集" if mode == "named" else "匿名募集")
        self.cog = cog
        self.mode = mode
        self.target_channel_id = target_channel_id
        self.log_channel_id = log_channel_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.submit_post(
            interaction,
            mode=self.mode,
            target_channel_id=self.target_channel_id,
            log_channel_id=self.log_channel_id,
            text=str(self.body.value),
        )


class RecruitPostCog(commands.Cog):
    """『📮 募集を出す（匿名募集／名前あり募集）』パネルを管理する Cog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._cooldowns: dict[tuple[int, int], float] = {}

    async def open_modal(
        self,
        interaction: discord.Interaction,
        *,
        mode: str,
        target_channel_id: int,
        log_channel_id: int,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return

        cd_key = (interaction.guild.id, interaction.user.id)
        left = COOLDOWN_SEC - (time.monotonic() - self._cooldowns.get(cd_key, 0.0))
        if left > 0:
            await interaction.response.send_message(
                f"⏳ 連続投稿を防ぐため、あと **{int(left + 0.99)}秒** 待ってから募集してください。",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            RecruitPostModal(
                self,
                mode=mode,
                target_channel_id=target_channel_id,
                log_channel_id=log_channel_id,
            )
        )

    async def submit_post(
        self,
        interaction: discord.Interaction,
        *,
        mode: str,
        target_channel_id: int,
        log_channel_id: int,
        text: str,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return

        cleaned = text.strip()
        if not cleaned:
            await interaction.response.send_message("募集内容を入力してください。", ephemeral=True)
            return

        guild = interaction.guild
        member = interaction.user

        # 投稿先チャンネルの解決（指定チャンネル優先、なければボタン押下元チャンネル）
        target_ch = guild.get_channel(target_channel_id) if target_channel_id else None
        if target_ch is None and isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            target_ch = interaction.channel
        if not isinstance(target_ch, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("⚠️ 投稿先チャンネルが見つかりませんでした。", ephemeral=True)
            return

        self._cooldowns[(guild.id, member.id)] = time.monotonic()

        try:
            if mode == "named":
                await target_ch.send(
                    f"{member.mention}\n{cleaned}",
                    allowed_mentions=discord.AllowedMentions(users=[member], everyone=False, roles=False),
                )
            else:
                await target_ch.send(
                    cleaned,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        except discord.HTTPException:
            logger.exception("募集の投稿に失敗しました: guild=%s channel=%s", guild.id, target_ch.id)
            await interaction.response.send_message("⚠️ 投稿に失敗しました。Bot の送信権限を確認してください。", ephemeral=True)
            return

        # 運営用ログチャンネルが指定されていれば記録（匿名投稿の安全管理用）
        if log_channel_id:
            log_ch = guild.get_channel(log_channel_id)
            if isinstance(log_ch, (discord.TextChannel, discord.Thread)):
                mode_label = "名前あり募集" if mode == "named" else "匿名募集"
                log_embed = discord.Embed(
                    title=f"📮 {mode_label} ログ",
                    description=cleaned[:1024],
                    color=0x5865F2 if mode == "named" else 0x95A5A6,
                )
                log_embed.add_field(name="投稿者", value=f"{member.mention} (`{member.id}`)", inline=True)
                log_embed.add_field(name="投稿先", value=target_ch.mention, inline=True)
                try:
                    await log_ch.send(embed=log_embed)
                except discord.HTTPException:
                    logger.warning("募集ログの送信に失敗しました: log_ch=%s", log_channel_id)

        label = "名前あり募集" if mode == "named" else "匿名募集"
        await interaction.response.send_message(
            f"✅ **{label}** を {target_ch.mention} に投稿しました。",
            ephemeral=True,
        )

    @app_commands.command(name="recruit_post_panel", description="匿名募集・名前あり募集のパネルを設置します")
    @app_commands.describe(
        post_channel="募集を投稿するチャンネル（省略時はこのチャンネル）",
        log_channel="運営用の送信者ログチャンネル（省略可）",
        title="見出し（省略時は『📮 募集を出す』）",
        description="案内文（省略時はデフォルト文）",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def recruit_post_panel(
        self,
        interaction: discord.Interaction,
        post_channel: discord.TextChannel | None = None,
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

        target_id = post_channel.id if post_channel else interaction.channel.id
        log_id = log_channel.id if log_channel else 0
        heading = (title or "📮 募集を出す").strip()
        desc = (description or "下のボタンを押すと、自分だけに入力画面が開きます。").strip()

        await interaction.response.send_message("募集パネルを設置しました。", ephemeral=True)
        await interaction.channel.send(
            content=f"**{heading}**\n{desc}",
            view=build_recruit_post_view(target_id, log_id),
        )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(RecruitPostButton)
    await bot.add_cog(RecruitPostCog(bot))
