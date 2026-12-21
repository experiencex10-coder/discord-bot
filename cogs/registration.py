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

def _can_grant_from_log(member: discord.Member) -> bool:
    perms = member.guild_permissions
    return perms.administrator or perms.manage_roles


class RegisterApproveButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"register_panel:approve:(?P<panel_id>[a-zA-Z0-9]+):(?P<user_id>[0-9]+)",
):
    """登録ログのボタン。押すと指定ロールを、登録した人へ付与する。"""

    def __init__(self, panel_id: str, user_id: int) -> None:
        self.panel_id = panel_id
        self.user_id = user_id
        super().__init__(
            discord.ui.Button(
                label="ロールを付与",
                style=discord.ButtonStyle.success,
                custom_id=f"register_panel:approve:{panel_id}:{user_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RegisterApproveButton":
        return cls(panel_id=match["panel_id"], user_id=int(match["user_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return
        if not _can_grant_from_log(interaction.user):
            await interaction.response.send_message(
                "このボタンを押せるのは、ロール管理の権限がある人だけです。",
                ephemeral=True,
            )
            return

        panel_conf = get_register_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None or not panel_conf.get("approve_role_id"):
            await interaction.response.send_message(
                "⚠️ 登録パネルの設定が見つかりませんでした。管理者に再設置を依頼してください。",
                ephemeral=True,
            )
            return

        role = interaction.guild.get_role(int(panel_conf["approve_role_id"]))
        target = interaction.guild.get_member(self.user_id)
        if role is None:
            await interaction.response.send_message(
                "⚠️ 付与するロールが見つかりませんでした。", ephemeral=True
            )
            return
        if target is None:
            await interaction.response.send_message(
                "⚠️ 対象のメンバーがサーバーにいません。", ephemeral=True
            )
            return
        if role in target.roles:
            await interaction.response.send_message(
                f"{target.mention} にはすでに {role.mention} が付いています。",
                ephemeral=True,
            )
            return

        await defer_safely(interaction, ephemeral=True)
        try:
            await target.add_roles(role, reason=f"登録ログのボタン by {interaction.user}")
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ ロールを付与できませんでした。Botのロール位置と権限を確認してください。",
            )
            return

        await reply_ephemeral(
            interaction,
            f"✅ {target.mention} に {role.mention} を付与しました。",
        )
        if interaction.message is not None:
            try:
                await interaction.message.edit(view=None)
            except discord.HTTPException:
                pass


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
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_register_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None or not panel_conf.get("log_channel_id"):
            await interaction.response.send_message(
                "⚠️ 登録パネルの設定が見つかりませんでした。管理者に再設置を依頼してください。",
                ephemeral=True,
            )
            return

        role_id = panel_conf.get("temp_role_id")
        role = interaction.guild.get_role(int(role_id)) if role_id else None
        if role is None:
            await interaction.response.send_message(
                "⚠️ 付与するロールが見つかりませんでした。", ephemeral=True
            )
            return

        member = interaction.user
        if role in member.roles:
            await interaction.response.send_message(
                f"✅ すでに {role.mention} が付いています。", ephemeral=True
            )
            return

        await defer_safely(interaction, ephemeral=True)
        try:
            await member.add_roles(role, reason="仮メンバー登録")
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ ロールを付与できませんでした。Botのロール位置と権限を確認してください。",
            )
            return

        log_channel = interaction.guild.get_channel(int(panel_conf["log_channel_id"]))
        logged = False
        if isinstance(log_channel, (discord.TextChannel, discord.Thread)):
            view = discord.ui.View(timeout=None)
            view.add_item(RegisterApproveButton(self.panel_id, member.id))
            try:
                await log_channel.send(
                    f"{member.mention} が仮メンバー登録しました。\n付与ロール: {role.mention}",
                    view=view,
                    allowed_mentions=discord.AllowedMentions(users=True, roles=False),
                )
                logged = True
            except discord.HTTPException:
                logged = False

        if logged:
            await reply_ephemeral(
                interaction,
                f"✅ {role.mention} を付与しました。",
            )
        else:
            await reply_ephemeral(
                interaction,
                f"✅ {role.mention} を付与しました。ログは送れませんでした。",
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
    """仮メンバー登録パネル（ボタンでロール付与し、ログのボタンで次のロールを付与）を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="register_panel",
        description="「🌱 仮メンバー登録」パネルを設置します",
    )
    @app_commands.describe(
        temp_role="ボタンを押した人に付与するロール（例: @仮メンバー）",
        log_channel="ロール付与のログを送るテキストチャンネル",
        approve_role="ログのボタンを押したときに付与するロール",
        title="パネルの見出し（省略時: 仮メンバー登録）",
        description="パネルの説明文",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def register_panel(
        self,
        interaction: discord.Interaction,
        temp_role: discord.Role,
        log_channel: discord.TextChannel,
        approve_role: discord.Role,
        title: str = "仮メンバー登録",
        description: str = "ボタンを押すと登録されます。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        roles_to_check = [temp_role, approve_role]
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
            log_channel_id=log_channel.id,
            approve_role_id=approve_role.id,
        )

        view = discord.ui.View(timeout=None)
        view.add_item(RegisterStartButton(panel_id=panel_id))

        content = f"🌱 **{title}**\n{description}"

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(content=content, view=view)
            await interaction.response.send_message(
                "✅ 仮メンバー登録パネルを設置しました。", ephemeral=True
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
    bot.add_dynamic_items(RegisterApproveButton)
    bot.add_dynamic_items(RuleAgreeButton)
    await bot.add_cog(RegistrationCog(bot))
