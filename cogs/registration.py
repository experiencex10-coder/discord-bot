import re
import secrets

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    get_register_panel,
    get_rule_panel,
    save_register_panel,
    save_rule_panel,
)
from utils.interactions import defer_safely, reply_ephemeral
from utils.profiles import save_member_profile

GENDER_LABELS: dict[str, str] = {
    "male": "男性",
    "female": "女性",
    "other": "その他・非公開",
}


class ProfileModal(discord.ui.Modal, title="プロフィール記入"):
    """性別選択後に開くプロフィール入力モーダル。"""

    def __init__(self, panel_id: str, gender_key: str) -> None:
        super().__init__()
        self.panel_id = panel_id
        self.gender_key = gender_key

        self.nickname = discord.ui.TextInput(
            label="呼び名",
            placeholder="例: るみ / たろう",
            max_length=50,
            required=True,
        )
        self.age = discord.ui.TextInput(
            label="年齢・年代（任意）",
            placeholder="例: 20代前半 / 秘密",
            max_length=30,
            required=False,
        )
        self.hobbies = discord.ui.TextInput(
            label="よく遊ぶゲーム・趣味（任意）",
            placeholder="例: Apex, Valorant, 雑談, アニメ",
            max_length=150,
            required=False,
        )
        self.active_time = discord.ui.TextInput(
            label="主な活動時間帯（任意）",
            placeholder="例: 平日21時〜24時 / 休日昼〜夜",
            max_length=80,
            required=False,
        )
        self.bio = discord.ui.TextInput(
            label="ひとこと自己紹介",
            placeholder="よろしくお願いします！",
            style=discord.TextStyle.paragraph,
            max_length=500,
            required=True,
        )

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

        panel_conf = get_register_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ 登録パネルの設定が見つかりませんでした。管理者に連絡してください。",
                ephemeral=True,
            )
            return

        member = interaction.user
        guild = interaction.guild
        await defer_safely(interaction, ephemeral=True)
        assigned_roles: list[discord.Role] = []
        role_errors: list[str] = []

        # 仮メンバーロールを付与
        temp_role_id = panel_conf.get("temp_role_id")
        if temp_role_id:
            temp_role = guild.get_role(int(temp_role_id))
            if temp_role is not None:
                try:
                    if temp_role not in member.roles:
                        await member.add_roles(temp_role, reason="仮メンバー登録")
                    assigned_roles.append(temp_role)
                except discord.Forbidden:
                    role_errors.append(f"`{temp_role.name}`（権限不足）")

        # 性別ロールが設定されている場合は付与（他の性別ロールがあれば解除）
        gender_role_ids: dict[str, int | None] = panel_conf.get("gender_role_ids", {})
        target_gender_role_id = gender_role_ids.get(self.gender_key)
        other_gender_roles: list[discord.Role] = []
        for g_key, g_rid in gender_role_ids.items():
            if g_key != self.gender_key and g_rid:
                r = guild.get_role(int(g_rid))
                if r is not None and r in member.roles:
                    other_gender_roles.append(r)

        if other_gender_roles:
            try:
                await member.remove_roles(*other_gender_roles, reason="性別ロール更新")
            except discord.Forbidden:
                pass

        if target_gender_role_id:
            g_role = guild.get_role(int(target_gender_role_id))
            if g_role is not None:
                try:
                    if g_role not in member.roles:
                        await member.add_roles(g_role, reason="仮メンバー登録（性別）")
                    assigned_roles.append(g_role)
                except discord.Forbidden:
                    role_errors.append(f"`{g_role.name}`（権限不足）")

        # プロフィールチャンネルに投稿（性別ごとの専用チャンネルを優先し、未指定時は共通チャンネルへ）
        gender_label = GENDER_LABELS.get(self.gender_key, "未設定")
        gender_colors = {
            "male": discord.Color.blue(),
            "female": discord.Color.from_rgb(235, 69, 158),
            "other": discord.Color.green(),
        }
        embed = discord.Embed(
            title=f"🌱 {self.nickname.value} さんのプロフィール",
            color=gender_colors.get(self.gender_key, discord.Color.green()),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="ユーザー", value=member.mention, inline=True)
        embed.add_field(name="呼び名", value=self.nickname.value, inline=True)
        embed.add_field(name="性別", value=gender_label, inline=True)

        if self.age.value.strip():
            embed.add_field(name="年齢・年代", value=self.age.value.strip(), inline=True)
        if self.active_time.value.strip():
            embed.add_field(
                name="主な活動時間帯", value=self.active_time.value.strip(), inline=True
            )
        if self.hobbies.value.strip():
            embed.add_field(
                name="よく遊ぶゲーム・趣味", value=self.hobbies.value.strip(), inline=False
            )
        embed.add_field(name="ひとこと自己紹介", value=self.bio.value.strip(), inline=False)
        embed.set_footer(text=f"ID: {member.id}")

        profile_msg_link = ""
        profile_jump_url = ""
        gender_channel_ids: dict[str, int | None] = panel_conf.get("gender_channel_ids", {})
        profile_channel_id = (
            gender_channel_ids.get(self.gender_key)
            or panel_conf.get("profile_channel_id")
            or panel_conf.get("log_channel_id")
        )
        if profile_channel_id:
            ch = guild.get_channel(int(profile_channel_id))
            if isinstance(ch, (discord.TextChannel, discord.Thread)):
                try:
                    sent = await ch.send(embed=embed)
                    profile_jump_url = sent.jump_url
                    profile_msg_link = f"\n📝 プロフィールを {sent.jump_url} に投稿しました。"
                except discord.Forbidden:
                    role_errors.append("プロフィールチャンネルへの送信権限がありません")

        save_member_profile(
            guild.id,
            member.id,
            nickname=self.nickname.value.strip(),
            gender_key=self.gender_key,
            age=self.age.value.strip(),
            hobbies=self.hobbies.value.strip(),
            active_time=self.active_time.value.strip(),
            bio=self.bio.value.strip(),
            jump_url=profile_jump_url,
        )
        profile_cog = interaction.client.get_cog("VcProfileCog")
        if profile_cog is not None and hasattr(profile_cog, "refresh_member"):
            await profile_cog.refresh_member(member)

        role_text = (
            "付与ロール: " + " ".join(r.mention for r in assigned_roles)
            if assigned_roles
            else ""
        )
        warning_text = (
            "\n⚠️ 一部の処理に失敗しました: " + " / ".join(role_errors)
            if role_errors
            else ""
        )

        await reply_ephemeral(
            interaction,
            f"✅ 仮メンバー登録が完了しました！\n{role_text}{profile_msg_link}{warning_text}",
        )


class GenderSelectView(discord.ui.View):
    """「仮メンバーとして登録」ボタン押下後に表示される性別選択ボタン。"""

    def __init__(self, panel_id: str) -> None:
        super().__init__(timeout=300)
        self.panel_id = panel_id

    @discord.ui.button(label="男性", style=discord.ButtonStyle.primary)
    async def select_male(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.send_modal(ProfileModal(self.panel_id, "male"))

    @discord.ui.button(label="女性", style=discord.ButtonStyle.danger)
    async def select_female(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.send_modal(ProfileModal(self.panel_id, "female"))

    @discord.ui.button(label="その他・非公開", style=discord.ButtonStyle.secondary)
    async def select_other(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.send_modal(ProfileModal(self.panel_id, "other"))


class RegisterStartButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"register_panel:start:(?P<panel_id>[a-zA-Z0-9]+)",
):
    """Bot再起動後も動作する「仮メンバーとして登録」ボタン。"""

    def __init__(self, panel_id: str, label: str = "仮メンバーとして登録") -> None:
        self.panel_id = panel_id
        super().__init__(
            discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.success,
                custom_id=f"register_panel:start:{panel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RegisterStartButton":
        return cls(
            panel_id=match["panel_id"],
            label=item.label or "仮メンバーとして登録",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_register_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ 登録パネルの設定が見つかりませんでした。管理者に再設置を依頼してください。",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "性別を選択してください。選択後、プロフィール入力画面が開きます。",
            view=GenderSelectView(self.panel_id),
            ephemeral=True,
        )


class RuleAgreeButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"rule_panel:agree:(?P<panel_id>[a-zA-Z0-9]+)",
):
    """Bot再起動後も動作する「ルールに同意する」ボタン。"""

    def __init__(self, panel_id: str, label: str = "ルールに同意する") -> None:
        self.panel_id = panel_id
        super().__init__(
            discord.ui.Button(
                label=label,
                emoji="✅",
                style=discord.ButtonStyle.success,
                custom_id=f"rule_panel:agree:{panel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RuleAgreeButton":
        return cls(
            panel_id=match["panel_id"],
            label=item.label or "ルールに同意する",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_rule_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ ルール同意パネルの設定が見つかりませんでした。管理者に連絡してください。",
                ephemeral=True,
            )
            return

        role_id = panel_conf.get("agreed_role_id")
        role = interaction.guild.get_role(int(role_id)) if role_id else None
        if role is None:
            await interaction.response.send_message(
                "⚠️ 付与対象のロールが見つかりませんでした。", ephemeral=True
            )
            return

        next_ch_id = panel_conf.get("next_channel_id")
        next_guide = (
            f"\n続いて <#{next_ch_id}> の案内に沿って登録を進めてください。"
            if next_ch_id
            else "\n案内に沿って登録を進めてください。"
        )

        member = interaction.user
        if role in member.roles:
            await interaction.response.send_message(
                f"✅ すでにルールに同意済みです。{next_guide}", ephemeral=True
            )
            return

        await defer_safely(interaction, ephemeral=True)
        try:
            await member.add_roles(role, reason="ルール同意")
            await reply_ephemeral(
                interaction,
                f"✅ ルールへの同意ありがとうございます！{role.mention} を付与しました。{next_guide}",
            )
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ ロールを付与できませんでした。Botのロール位置と権限を確認してください。",
            )


class RegistrationCog(commands.Cog):
    """仮メンバー登録パネル（性別選択＋プロフィール記入＋ロール付与）を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="register_panel",
        description="「🌱 仮メンバー登録」パネルを設置します（性別ごとのプロフィール送信先指定に対応）",
    )
    @app_commands.describe(
        temp_role="登録完了時に付与するロール（例: @仮メンバー）",
        male_profile_channel="「男性」選択時のプロフィール投稿先（例: #男性プロフィール）",
        female_profile_channel="「女性」選択時のプロフィール投稿先（例: #女性プロフィール）",
        other_profile_channel="「その他・非公開」選択時のプロフィール投稿先（省略時は共通チャンネルへ）",
        profile_channel="共通のプロフィール投稿先（性別別チャンネル未指定の選択肢に使われます）",
        male_role="性別「男性」を選んだときに付与するロール（任意）",
        female_role="性別「女性」を選んだときに付与するロール（任意）",
        other_role="性別「その他・非公開」を選んだときに付与するロール（任意）",
        title="パネルの見出し（省略時: 仮メンバー登録）",
        description="パネルの説明文",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def register_panel(
        self,
        interaction: discord.Interaction,
        temp_role: discord.Role,
        male_profile_channel: discord.TextChannel,
        female_profile_channel: discord.TextChannel,
        other_profile_channel: discord.TextChannel | None = None,
        profile_channel: discord.TextChannel | None = None,
        male_role: discord.Role | None = None,
        female_role: discord.Role | None = None,
        other_role: discord.Role | None = None,
        title: str = "仮メンバー登録",
        description: str = "ルール同意を済ませたら、ボタンを押してください。次に性別を選択し、プロフィールを記入してください。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        roles_to_check = [
            r for r in (temp_role, male_role, female_role, other_role) if r is not None
        ]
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
        save_register_panel(
            guild_id=interaction.guild.id,
            panel_id=panel_id,
            temp_role_id=temp_role.id,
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
        view.add_item(RegisterStartButton(panel_id=panel_id))

        content = f"🌱 **{title}**\n{description}"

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
                f"✅ 仮メンバー登録パネルを設置しました。\n**プロフィール送信先:**\n{dest_text}",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )


    @app_commands.command(
        name="rule_panel",
        description="『✅ ルールに同意する』ボタン付きパネルを設置します",
    )
    @app_commands.describe(
        agreed_role="同意したメンバーに付与するロール（例: @ルール同意済み）",
        next_channel="同意後に案内する登録チャンネル（任意・例: #仮メンバー登録）",
        title="太字の見出し文（省略時: ルールを最後まで読み、内容に同意できる方だけ押してください。）",
        description="補足文（省略時: 同意したら、仮メンバー登録に進んでください。\\n で改行可）",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def rule_panel(
        self,
        interaction: discord.Interaction,
        agreed_role: discord.Role,
        next_channel: discord.TextChannel | None = None,
        title: str = "ルールを最後まで読み、内容に同意できる方だけ押してください。",
        description: str = "同意したら、仮メンバー登録に進んでください。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        if agreed_role.is_default() or agreed_role.managed:
            await interaction.response.send_message(
                f"⚠️ `{agreed_role.name}` は設定できないロールです。", ephemeral=True
            )
            return

        bot_member = interaction.guild.me
        if bot_member is not None and agreed_role >= bot_member.top_role:
            await interaction.response.send_message(
                f"⚠️ `{agreed_role.name}` はBotのロールより上位にあるため付与できません。",
                ephemeral=True,
            )
            return

        panel_id = secrets.token_hex(4)
        save_rule_panel(
            guild_id=interaction.guild.id,
            panel_id=panel_id,
            agreed_role_id=agreed_role.id,
            next_channel_id=next_channel.id if next_channel else None,
        )

        view = discord.ui.View(timeout=None)
        view.add_item(RuleAgreeButton(panel_id=panel_id))

        formatted_desc = description.replace("\\n", "\n")
        content = f"**{title}**\n{formatted_desc}"

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(content=content, view=view)
            await interaction.response.send_message(
                "✅ ルール同意パネルを設置しました。", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(RegisterStartButton)
    bot.add_dynamic_items(RuleAgreeButton)
    await bot.add_cog(RegistrationCog(bot))
