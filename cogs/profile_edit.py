"""登録済みプロフィールをボタンから変更するパネル。"""

from __future__ import annotations

import re
import secrets
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import get_profile_edit_panel, save_profile_edit_panel
from utils.interactions import defer_safely, reply_ephemeral
from utils.profiles import GENDER_LABELS, get_member_profile, save_member_profile

GENDER_COLORS: dict[str, discord.Color] = {
    "male": discord.Color.blue(),
    "female": discord.Color.from_rgb(235, 69, 158),
    "other": discord.Color.green(),
}


def _clip(value: str, limit: int) -> str:
    text = (value or "").strip()
    return text[:limit]


def _profile_values(member: discord.Member) -> dict[str, str]:
    profile = get_member_profile(member.guild.id, member.id) or {}
    nickname = _clip(str(profile.get("nickname") or member.display_name), 50)
    gender_key = str(profile.get("gender_key") or "")
    if gender_key not in GENDER_LABELS:
        gender_key = "other"
    return {
        "nickname": nickname or member.display_name[:50],
        "gender_key": gender_key,
        "age": _clip(str(profile.get("age") or ""), 30),
        "hobbies": _clip(str(profile.get("hobbies") or ""), 150),
        "active_time": _clip(str(profile.get("active_time") or ""), 80),
        "bio": _clip(str(profile.get("bio") or ""), 500),
    }


def build_profile_embed(member: discord.Member, values: dict[str, str]) -> discord.Embed:
    gender_key = values.get("gender_key") or "other"
    gender_label = GENDER_LABELS.get(gender_key, "未設定")
    nickname = values.get("nickname") or member.display_name
    embed = discord.Embed(
        title=f"🌱 {nickname} さんのプロフィール",
        color=GENDER_COLORS.get(gender_key, discord.Color.green()),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="ユーザー", value=member.mention, inline=True)
    embed.add_field(name="呼び名", value=nickname, inline=True)
    embed.add_field(name="性別", value=gender_label, inline=True)
    if values.get("age"):
        embed.add_field(name="年齢・年代", value=values["age"], inline=True)
    if values.get("active_time"):
        embed.add_field(name="主な活動時間帯", value=values["active_time"], inline=True)
    if values.get("hobbies"):
        embed.add_field(name="よく遊ぶゲーム・趣味", value=values["hobbies"], inline=False)
    if values.get("bio"):
        embed.add_field(name="ひとこと自己紹介", value=values["bio"], inline=False)
    embed.set_footer(text=f"ID: {member.id}")
    return embed


def _current_profile_text(member: discord.Member) -> str:
    profile = get_member_profile(member.guild.id, member.id)
    if profile is None:
        return (
            "まだ保存済みのプロフィールがありません。\n"
            "「内容を変更」から入力して保存できます。"
        )
    values = _profile_values(member)
    lines = [
        "**現在のプロフィール**",
        f"呼び名: {values['nickname']}",
        f"性別: {GENDER_LABELS.get(values['gender_key'], '未設定')}",
    ]
    if values["age"]:
        lines.append(f"年齢・年代: {values['age']}")
    if values["active_time"]:
        lines.append(f"主な活動時間帯: {values['active_time']}")
    if values["hobbies"]:
        lines.append(f"よく遊ぶゲーム・趣味: {values['hobbies']}")
    if values["bio"]:
        lines.append(f"ひとこと自己紹介: {values['bio']}")
    lines.append("\n変更したい項目を選んでください。")
    return "\n".join(lines)


async def _apply_gender_roles(
    member: discord.Member,
    panel_conf: dict[str, Any],
    gender_key: str,
) -> list[str]:
    errors: list[str] = []
    gender_role_ids: dict[str, int | None] = panel_conf.get("gender_role_ids", {})
    target_gender_role_id = gender_role_ids.get(gender_key)
    other_gender_roles: list[discord.Role] = []
    for g_key, g_rid in gender_role_ids.items():
        if g_key != gender_key and g_rid:
            role = member.guild.get_role(int(g_rid))
            if role is not None and role in member.roles:
                other_gender_roles.append(role)

    if other_gender_roles:
        try:
            await member.remove_roles(*other_gender_roles, reason="プロフィール変更（性別）")
        except discord.Forbidden:
            errors.append("以前の性別ロールを外せませんでした")

    if target_gender_role_id:
        role = member.guild.get_role(int(target_gender_role_id))
        if role is not None:
            try:
                if role not in member.roles:
                    await member.add_roles(role, reason="プロフィール変更（性別）")
            except discord.Forbidden:
                errors.append(f"`{role.name}`（権限不足）")
    return errors


async def publish_updated_profile(
    interaction: discord.Interaction,
    member: discord.Member,
    panel_conf: dict[str, Any],
    values: dict[str, str],
    *,
    update_gender_roles: bool,
) -> tuple[str, list[str]]:
    save_member_profile(
        member.guild.id,
        member.id,
        nickname=values["nickname"],
        gender_key=values["gender_key"],
        age=values["age"],
        hobbies=values["hobbies"],
        active_time=values["active_time"],
        bio=values["bio"],
    )

    errors: list[str] = []
    if update_gender_roles:
        errors.extend(await _apply_gender_roles(member, panel_conf, values["gender_key"]))

    embed = build_profile_embed(member, values)
    gender_channel_ids: dict[str, int | None] = panel_conf.get("gender_channel_ids", {})
    profile_channel_id = (
        gender_channel_ids.get(values["gender_key"])
        or panel_conf.get("profile_channel_id")
    )
    profile_msg_link = ""
    if profile_channel_id:
        channel = member.guild.get_channel(int(profile_channel_id))
        if isinstance(channel, (discord.TextChannel, discord.Thread)):
            try:
                sent = await channel.send(embed=embed)
                profile_msg_link = f"\n📝 更新したプロフィールを {sent.jump_url} に投稿しました。"
            except discord.Forbidden:
                errors.append("プロフィールチャンネルへの送信権限がありません")

    profile_cog = interaction.client.get_cog("VcProfileCog")
    if profile_cog is not None:
        if hasattr(profile_cog, "forget_source"):
            profile_cog.forget_source(member.guild.id, member.id)
        if hasattr(profile_cog, "refresh_member"):
            await profile_cog.refresh_member(member)

    return profile_msg_link, errors


class ProfileEditModal(discord.ui.Modal, title="プロフィール変更"):
    """保存済みの内容を初期値にして、プロフィールを書き換えるモーダル。"""

    def __init__(self, panel_id: str, values: dict[str, str]) -> None:
        super().__init__()
        self.panel_id = panel_id
        self.gender_key = values.get("gender_key") or "other"

        nickname_kwargs: dict[str, Any] = {
            "label": "呼び名",
            "placeholder": "例: るみ / たろう",
            "max_length": 50,
            "required": True,
        }
        if values.get("nickname"):
            nickname_kwargs["default"] = values["nickname"]
        self.nickname = discord.ui.TextInput(**nickname_kwargs)

        age_kwargs: dict[str, Any] = {
            "label": "年齢・年代（任意）",
            "placeholder": "例: 20代前半 / 秘密",
            "max_length": 30,
            "required": False,
        }
        if values.get("age"):
            age_kwargs["default"] = values["age"]
        self.age = discord.ui.TextInput(**age_kwargs)

        hobbies_kwargs: dict[str, Any] = {
            "label": "よく遊ぶゲーム・趣味（任意）",
            "placeholder": "例: Apex, Valorant, 雑談, アニメ",
            "max_length": 150,
            "required": False,
        }
        if values.get("hobbies"):
            hobbies_kwargs["default"] = values["hobbies"]
        self.hobbies = discord.ui.TextInput(**hobbies_kwargs)

        active_kwargs: dict[str, Any] = {
            "label": "主な活動時間帯（任意）",
            "placeholder": "例: 平日21時〜24時 / 休日昼〜夜",
            "max_length": 80,
            "required": False,
        }
        if values.get("active_time"):
            active_kwargs["default"] = values["active_time"]
        self.active_time = discord.ui.TextInput(**active_kwargs)

        bio_kwargs: dict[str, Any] = {
            "label": "ひとこと自己紹介",
            "placeholder": "よろしくお願いします！",
            "style": discord.TextStyle.paragraph,
            "max_length": 500,
            "required": True,
        }
        if values.get("bio"):
            bio_kwargs["default"] = values["bio"]
        self.bio = discord.ui.TextInput(**bio_kwargs)

        self.add_item(self.nickname)
        self.add_item(self.age)
        self.add_item(self.hobbies)
        self.add_item(self.active_time)
        self.add_item(self.bio)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_profile_edit_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ プロフィール変更パネルの設定が見つかりませんでした。管理者に連絡してください。",
                ephemeral=True,
            )
            return

        nickname = self.nickname.value.strip()
        bio = self.bio.value.strip()
        if not nickname or not bio:
            await interaction.response.send_message(
                "呼び名とひとこと自己紹介は必須です。", ephemeral=True
            )
            return

        await defer_safely(interaction, ephemeral=True)
        values = {
            "nickname": nickname,
            "gender_key": self.gender_key,
            "age": self.age.value.strip(),
            "hobbies": self.hobbies.value.strip(),
            "active_time": self.active_time.value.strip(),
            "bio": bio,
        }
        profile_msg_link, errors = await publish_updated_profile(
            interaction,
            interaction.user,
            panel_conf,
            values,
            update_gender_roles=False,
        )
        warning_text = (
            "\n⚠️ 一部の処理に失敗しました: " + " / ".join(errors) if errors else ""
        )
        await reply_ephemeral(
            interaction,
            f"✅ プロフィールを変更しました。{profile_msg_link}{warning_text}",
        )


class ProfileEditGenderView(discord.ui.View):
    """プロフィール変更時の性別選択。"""

    def __init__(self, panel_id: str) -> None:
        super().__init__(timeout=300)
        self.panel_id = panel_id

    async def _apply(self, interaction: discord.Interaction, gender_key: str) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_profile_edit_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ プロフィール変更パネルの設定が見つかりませんでした。管理者に連絡してください。",
                ephemeral=True,
            )
            return

        await defer_safely(interaction, ephemeral=True)
        member = interaction.user
        values = _profile_values(member)
        values["gender_key"] = gender_key
        profile_msg_link, errors = await publish_updated_profile(
            interaction,
            member,
            panel_conf,
            values,
            update_gender_roles=True,
        )
        warning_text = (
            "\n⚠️ 一部の処理に失敗しました: " + " / ".join(errors) if errors else ""
        )
        gender_label = GENDER_LABELS.get(gender_key, "未設定")
        await reply_ephemeral(
            interaction,
            f"✅ 性別を **{gender_label}** に変更しました。{profile_msg_link}{warning_text}",
        )

    @discord.ui.button(label="男性", style=discord.ButtonStyle.primary)
    async def select_male(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._apply(interaction, "male")

    @discord.ui.button(label="女性", style=discord.ButtonStyle.danger)
    async def select_female(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._apply(interaction, "female")

    @discord.ui.button(label="その他・非公開", style=discord.ButtonStyle.secondary)
    async def select_other(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._apply(interaction, "other")


class ProfileEditMenuView(discord.ui.View):
    """内容変更と性別変更を選ぶメニュー。"""

    def __init__(self, panel_id: str) -> None:
        super().__init__(timeout=300)
        self.panel_id = panel_id

    @discord.ui.button(label="内容を変更", style=discord.ButtonStyle.primary)
    async def edit_content(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return
        panel_conf = get_profile_edit_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ プロフィール変更パネルの設定が見つかりませんでした。管理者に連絡してください。",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(
            ProfileEditModal(self.panel_id, _profile_values(interaction.user))
        )

    @discord.ui.button(label="性別を変更", style=discord.ButtonStyle.secondary)
    async def edit_gender(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return
        panel_conf = get_profile_edit_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ プロフィール変更パネルの設定が見つかりませんでした。管理者に連絡してください。",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "変更後の性別を選択してください。",
            view=ProfileEditGenderView(self.panel_id),
            ephemeral=True,
        )


class ProfileEditStartButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"profile_edit:start:(?P<panel_id>[a-zA-Z0-9]+)",
):
    """Bot再起動後も動作する「プロフィールを変更する」ボタン。"""

    def __init__(self, panel_id: str, label: str = "プロフィールを変更する") -> None:
        self.panel_id = panel_id
        super().__init__(
            discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.primary,
                custom_id=f"profile_edit:start:{panel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "ProfileEditStartButton":
        return cls(
            panel_id=match["panel_id"],
            label=item.label or "プロフィールを変更する",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_profile_edit_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ プロフィール変更パネルの設定が見つかりませんでした。管理者に再設置を依頼してください。",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            _current_profile_text(interaction.user),
            view=ProfileEditMenuView(self.panel_id),
            ephemeral=True,
        )


class ProfileEditCog(commands.Cog):
    """プロフィール変更パネルを管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="profile_edit_panel",
        description="「✏️ プロフィール変更」パネルを設置します",
    )
    @app_commands.describe(
        male_profile_channel="「男性」のプロフィール投稿先（例: #男性プロフィール）",
        female_profile_channel="「女性」のプロフィール投稿先（例: #女性プロフィール）",
        other_profile_channel="「その他・非公開」のプロフィール投稿先（省略時は共通チャンネルへ）",
        profile_channel="共通のプロフィール投稿先（性別別チャンネル未指定のときに使います）",
        male_role="性別「男性」に変更したときに付与するロール（任意）",
        female_role="性別「女性」に変更したときに付与するロール（任意）",
        other_role="性別「その他・非公開」に変更したときに付与するロール（任意）",
        title="パネルの見出し（省略時: プロフィール変更）",
        description="パネルの説明文",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def profile_edit_panel(
        self,
        interaction: discord.Interaction,
        male_profile_channel: discord.TextChannel,
        female_profile_channel: discord.TextChannel,
        other_profile_channel: discord.TextChannel | None = None,
        profile_channel: discord.TextChannel | None = None,
        male_role: discord.Role | None = None,
        female_role: discord.Role | None = None,
        other_role: discord.Role | None = None,
        title: str = "プロフィール変更",
        description: str = "ボタンを押すと、登録済みのプロフィールを変更できます。内容の変更と性別の変更ができます。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        roles_to_check = [r for r in (male_role, female_role, other_role) if r is not None]
        bot_member = interaction.guild.me
        if bot_member is not None:
            too_high = [r for r in roles_to_check if r >= bot_member.top_role]
            if too_high:
                names = ", ".join(f"`{r.name}`" for r in too_high)
                await interaction.response.send_message(
                    f"⚠️ 以下のロールはBotのロールより上位にあるため付与できません: {names}\n"
                    "サーバー設定の「ロール」で、Botのロールを対象ロールより上に移動してください。",
                    ephemeral=True,
                )
                return

        panel_id = secrets.token_hex(4)
        save_profile_edit_panel(
            guild_id=interaction.guild.id,
            panel_id=panel_id,
            profile_channel_id=profile_channel.id if profile_channel else None,
            gender_role_ids={
                "male": male_role.id if male_role else None,
                "female": female_role.id if female_role else None,
                "other": other_role.id if other_role else None,
            },
            gender_channel_ids={
                "male": male_profile_channel.id,
                "female": female_profile_channel.id,
                "other": other_profile_channel.id if other_profile_channel else None,
            },
        )

        view = discord.ui.View(timeout=None)
        view.add_item(ProfileEditStartButton(panel_id=panel_id))
        content = f"✏️ **{title}**\n{description}"

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(content=content, view=view)
            dest_lines = [
                f"• 男性: {male_profile_channel.mention}",
                f"• 女性: {female_profile_channel.mention}",
                f"• その他・非公開: {other_profile_channel.mention}" if other_profile_channel else None,
                f"• 共通（未指定時）: {profile_channel.mention}" if profile_channel else None,
            ]
            dest_text = "\n".join(line for line in dest_lines if line)
            await interaction.response.send_message(
                f"✅ プロフィール変更パネルを設置しました。\n**プロフィール送信先:**\n{dest_text}",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(ProfileEditStartButton)
    await bot.add_cog(ProfileEditCog(bot))
