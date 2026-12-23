"""匿名募集・名前あり募集パネル（性別ごとの自動振り分け対応）。

男性ユーザーが募集した場合 → 女性募集チャンネルへ投稿
女性ユーザーが募集した場合 → 男性募集チャンネルへ投稿
"""

from __future__ import annotations

import logging
import re
import secrets
import time
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import get_recruit_post_panel, save_recruit_post_panel
from utils.profiles import get_member_profile

logger = logging.getLogger(__name__)

MAX_CONTENT_LEN = 500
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

    # ロール名からの自動判定（例: 男性 / 女性 / ♂ / ♀）
    for role in member.roles:
        rname = role.name
        if "男性" in rname or "♂" in rname:
            return "male"
        if "女性" in rname or "♀" in rname:
            return "female"

    # 仮メンバー登録プロフィールの性別から判定
    profile = get_member_profile(member.guild.id, member.id)
    if profile:
        gkey = profile.get("gender_key")
        if gkey in ("male", "female"):
            return str(gkey)
    return None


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


def build_recruit_post_view(panel_id: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(RecruitPostButton("anon", panel_id))
    view.add_item(RecruitPostButton("named", panel_id))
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
            text=str(self.body.value),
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
        panel_cfg = get_recruit_post_panel(guild.id, panel_id)
        if panel_cfg is None:
            await interaction.response.send_message("⚠️ 募集パネルの設定が見つかりません。", ephemeral=True)
            return

        # 性別による投稿先振り分け：
        # 男性ユーザー → 女性募集チャンネル / 女性ユーザー → 男性募集チャンネル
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
            await interaction.response.send_message(
                "⚠️ 投稿に失敗しました。Bot の送信権限を確認してください。", ephemeral=True
            )
            return

        log_channel_id = panel_cfg.get("log_channel_id")
        if log_channel_id:
            log_ch = guild.get_channel(int(log_channel_id))
            if isinstance(log_ch, (discord.TextChannel, discord.Thread)):
                mode_label = "名前あり募集" if mode == "named" else "匿名募集"
                log_embed = discord.Embed(
                    title=f"📮 {mode_label} ログ",
                    description=cleaned[:1024],
                    color=0x5865F2 if mode == "named" else 0x95A5A6,
                )
                log_embed.add_field(name="投稿者", value=f"{member.mention}（{gender_label} / `{member.id}`）", inline=True)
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

    @app_commands.command(
        name="recruit_post_panel",
        description="匿名募集・名前あり募集パネルを設置します（男性→女性募集 / 女性→男性募集へ自動振分）",
    )
    @app_commands.describe(
        female_recruit_channel="男性ユーザーが募集したときの投稿先（例: #女性募集）",
        male_recruit_channel="女性ユーザーが募集したときの投稿先（例: #男性募集）",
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
    bot.add_dynamic_items(RecruitPostButton)
    await bot.add_cog(RecruitPostCog(bot))
