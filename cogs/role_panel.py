import re
import secrets

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import get_multi_role_panel, save_multi_role_panel
from utils.interactions import defer_safely, reply_ephemeral


class RoleToggleButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"role_panel:toggle:(?P<role_id>[0-9]+)",
):
    """Bot再起動後も動作し続けるロール付与・解除ボタン。"""

    def __init__(
        self,
        role_id: int,
        label: str = "ロール",
        style: discord.ButtonStyle = discord.ButtonStyle.primary,
    ) -> None:
        self.role_id = role_id
        super().__init__(
            discord.ui.Button(
                label=label,
                style=style,
                custom_id=f"role_panel:toggle:{role_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RoleToggleButton":
        role_id = int(match["role_id"])
        return cls(
            role_id=role_id,
            label=item.label or "ロール",
            style=item.style or discord.ButtonStyle.primary,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        role = interaction.guild.get_role(self.role_id)
        if role is None:
            await interaction.response.send_message(
                "⚠️ 対象のロールが見つかりませんでした（削除された可能性があります）。",
                ephemeral=True,
            )
            return

        member = interaction.user
        await defer_safely(interaction, ephemeral=True)
        try:
            if role in member.roles:
                await member.remove_roles(role, reason="ロールパネルによる解除")
                await reply_ephemeral(interaction, f"➖ {role.mention} を解除しました。")
            else:
                await member.add_roles(role, reason="ロールパネルによる付与")
                await reply_ephemeral(interaction, f"✅ {role.mention} を付与しました。")
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ ロールを変更できませんでした。Botに「ロールの管理」権限があり、"
                "Botのロールが対象ロールより上位に配置されているか確認してください。",
            )
        except discord.HTTPException:
            await reply_ephemeral(
                interaction,
                "❌ ロールの更新中にエラーが発生しました。少し待ってから再度お試しください。",
            )


class ExclusiveRoleButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"role_panel:exclusive:(?P<target_id>[0-9]+):(?P<other_id>[0-9]+)",
):
    """Bot再起動後も動作する、2択切り替え式（排他選択）のロールボタン。"""

    def __init__(
        self,
        target_id: int,
        other_id: int,
        label: str = "選択",
        emoji: str | None = None,
        style: discord.ButtonStyle = discord.ButtonStyle.primary,
    ) -> None:
        self.target_id = target_id
        self.other_id = other_id
        super().__init__(
            discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style,
                custom_id=f"role_panel:exclusive:{target_id}:{other_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "ExclusiveRoleButton":
        return cls(
            target_id=int(match["target_id"]),
            other_id=int(match["other_id"]),
            label=item.label or "選択",
            emoji=str(item.emoji) if item.emoji else None,
            style=item.style or discord.ButtonStyle.primary,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        target_role = interaction.guild.get_role(self.target_id)
        other_role = interaction.guild.get_role(self.other_id)
        if target_role is None:
            await interaction.response.send_message(
                "⚠️ 対象のロールが見つかりませんでした（削除された可能性があります）。",
                ephemeral=True,
            )
            return

        member = interaction.user
        await defer_safely(interaction, ephemeral=True)
        try:
            if target_role in member.roles:
                await member.remove_roles(target_role, reason="参加目的ロールの解除")
                await reply_ephemeral(interaction, f"➖ {target_role.mention} を解除しました。")
                return

            switched = False
            if other_role is not None and other_role in member.roles:
                await member.remove_roles(other_role, reason="参加目的ロールの切り替え")
                switched = True

            await member.add_roles(target_role, reason="参加目的ロールの選択")
            if switched:
                await reply_ephemeral(
                    interaction,
                    f"🔄 参加目的を {target_role.mention} に変更しました。",
                )
            else:
                await reply_ephemeral(
                    interaction,
                    f"✅ 参加目的を {target_role.mention} に設定しました。",
                )
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ ロールを変更できませんでした。Botに「ロールの管理」権限があり、"
                "Botのロールが対象ロールより上位に配置されているか確認してください。",
            )
        except discord.HTTPException:
            await reply_ephemeral(
                interaction,
                "❌ ロールの更新中にエラーが発生しました。少し待ってから再度お試しください。",
            )


class MultiRoleDropdown(discord.ui.Select):
    """複数ロールを選択・変更できるプルダウンメニュー。"""

    def __init__(self, roles: list[discord.Role], member: discord.Member) -> None:
        self.panel_role_ids = [r.id for r in roles]
        member_role_ids = {r.id for r in member.roles}
        options = [
            discord.SelectOption(
                label=r.name[:100],
                value=str(r.id),
                default=(r.id in member_role_ids),
            )
            for r in roles
        ]
        super().__init__(
            placeholder="付けたいロールを選択してください（複数選択可・0個で全解除）",
            min_values=0,
            max_values=len(options),
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        member = interaction.user
        selected_ids = {int(v) for v in self.values}

        to_add: list[discord.Role] = []
        to_remove: list[discord.Role] = []
        for rid in self.panel_role_ids:
            role = interaction.guild.get_role(rid)
            if role is None:
                continue
            has_role = role in member.roles
            if rid in selected_ids and not has_role:
                to_add.append(role)
            elif rid not in selected_ids and has_role:
                to_remove.append(role)

        await interaction.response.defer()
        try:
            if to_add:
                await member.add_roles(*to_add, reason="その他ロールパネルによる付与")
            if to_remove:
                await member.remove_roles(*to_remove, reason="その他ロールパネルによる解除")
        except discord.Forbidden:
            await interaction.edit_original_response(
                content=(
                    "❌ ロールを変更できませんでした。Botに「ロールの管理」権限があり、"
                    "Botのロールが対象ロールより上位に配置されているか確認してください。"
                ),
                view=None,
            )
            return
        except discord.HTTPException:
            await interaction.edit_original_response(
                content="❌ ロールの更新中にエラーが発生しました。少し待ってから再度お試しください。",
                view=None,
            )
            return

        lines: list[str] = []
        if to_add:
            lines.append("✅ 付与: " + " ".join(r.mention for r in to_add))
        if to_remove:
            lines.append("➖ 解除: " + " ".join(r.mention for r in to_remove))
        if not lines:
            lines.append("ℹ️ ロールの変更はありませんでした。")

        await interaction.edit_original_response(
            content="\n".join(lines),
            view=None,
        )


class MultiRoleSelectButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"role_panel:multi:(?P<panel_id>[a-zA-Z0-9]+)",
):
    """Bot再起動後も動作する「ロールを選択・変更」ボタン。"""

    def __init__(self, panel_id: str, label: str = "ロールを選択・変更") -> None:
        self.panel_id = panel_id
        super().__init__(
            discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.primary,
                custom_id=f"role_panel:multi:{panel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "MultiRoleSelectButton":
        return cls(
            panel_id=match["panel_id"],
            label=item.label or "ロールを選択・変更",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_multi_role_panel(interaction.guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ パネルの設定が見つかりませんでした。管理者に再設置を依頼してください。",
                ephemeral=True,
            )
            return

        roles = [
            r
            for rid in panel_conf.get("role_ids", [])
            if (r := interaction.guild.get_role(int(rid))) is not None
        ]
        if not roles:
            await interaction.response.send_message(
                "⚠️ 選択可能なロールが見つかりませんでした。", ephemeral=True
            )
            return

        view = discord.ui.View(timeout=180)
        view.add_item(MultiRoleDropdown(roles=roles, member=interaction.user))
        await interaction.response.send_message(
            "ご希望のロールを選択してください（現在付いているロールはチェック済みです）。",
            view=view,
            ephemeral=True,
        )


def _validate_roles(
    guild: discord.Guild, raw_roles: list[discord.Role | None]
) -> tuple[list[discord.Role], str | None]:
    seen_ids: set[int] = set()
    roles: list[discord.Role] = []
    for r in raw_roles:
        if r is None or r.id in seen_ids:
            continue
        if r.is_default() or r.managed:
            return (
                [],
                f"⚠️ `{r.name}` はパネルに設定できないロールです（@everyone や連携ロールは不可）。",
            )
        seen_ids.add(r.id)
        roles.append(r)

    bot_member = guild.me
    if bot_member is not None:
        too_high = [r for r in roles if r >= bot_member.top_role]
        if too_high:
            names = ", ".join(f"`{r.name}`" for r in too_high)
            return (
                [],
                f"⚠️ 以下のロールはBotのロールより上位にあるため付与できません: {names}\n"
                "サーバー設定の「ロール」で、Botのロールを対象ロールより上に移動してください。",
            )
    return roles, None


class RolePanelCog(commands.Cog):
    """ボタン操作による各種ロール付与パネルを管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="role_panel",
        description="ボタンを押してロールを付与・解除できるパネルを設置します（最大5ロール）",
    )
    @app_commands.describe(
        title="パネルのタイトル",
        description="パネルの説明文",
        role1="ボタンにするロール 1（必須）",
        role2="ボタンにするロール 2（任意）",
        role3="ボタンにするロール 3（任意）",
        role4="ボタンにするロール 4（任意）",
        role5="ボタンにするロール 5（任意）",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def role_panel(
        self,
        interaction: discord.Interaction,
        title: str,
        description: str,
        role1: discord.Role,
        role2: discord.Role | None = None,
        role3: discord.Role | None = None,
        role4: discord.Role | None = None,
        role5: discord.Role | None = None,
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        roles, err = _validate_roles(interaction.guild, [role1, role2, role3, role4, role5])
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return

        view = discord.ui.View(timeout=None)
        role_lines: list[str] = []
        for role in roles:
            view.add_item(RoleToggleButton(role_id=role.id, label=role.name[:80]))
            role_lines.append(f"• {role.mention}")

        embed = discord.Embed(
            title=title,
            description=f"{description}\n\n**対象ロール:**\n" + "\n".join(role_lines),
            color=discord.Color.blurple(),
        )
        embed.set_footer(text="ボタンをもう一度押すとロールを解除できます")

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(embed=embed, view=view)
            await interaction.response.send_message(
                "✅ ロールパネルを設置しました。", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )

    @app_commands.command(
        name="purpose_panel",
        description="「💎 参加目的を選択してください（💕 恋愛 / ☕ ノンプレ）」パネルを設置します",
    )
    @app_commands.describe(
        love_role="「💕 恋愛」ボタンで付与するロール",
        nonplay_role="「☕ ノンプレ」ボタンで付与するロール",
        title="パネルのタイトル（省略時: 💎 参加目的を選択してください）",
        description="パネルの説明文（省略時: ご自身の参加目的に合わせて選択してください。後から変更できます。）",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def purpose_panel(
        self,
        interaction: discord.Interaction,
        love_role: discord.Role,
        nonplay_role: discord.Role,
        title: str = "💎 参加目的を選択してください",
        description: str = "ご自身の参加目的に合わせて選択してください。後から変更できます。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        if love_role.id == nonplay_role.id:
            await interaction.response.send_message(
                "⚠️ 恋愛ロールとノンプレロールには別々のロールを指定してください。",
                ephemeral=True,
            )
            return

        _, err = _validate_roles(interaction.guild, [love_role, nonplay_role])
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return

        embed = discord.Embed(
            title=title,
            description=description,
            color=discord.Color.blurple(),
        )

        view = discord.ui.View(timeout=None)
        view.add_item(
            ExclusiveRoleButton(
                target_id=love_role.id,
                other_id=nonplay_role.id,
                label="恋愛",
                emoji="💕",
                style=discord.ButtonStyle.primary,
            )
        )
        view.add_item(
            ExclusiveRoleButton(
                target_id=nonplay_role.id,
                other_id=love_role.id,
                label="ノンプレ",
                emoji="☕",
                style=discord.ButtonStyle.secondary,
            )
        )

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(embed=embed, view=view)
            await interaction.response.send_message(
                "✅ 参加目的選択パネルを設置しました。", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )

    @app_commands.command(
        name="notify_role_panel",
        description="「💬 雑談通知ロール」パネル（緑ボタン・グレーボタンのトグル式）を設置します",
    )
    @app_commands.describe(
        role1="「えぶりわん」ボタンで付与するロール",
        role2="「えぶりわん(深夜）」ボタンで付与するロール",
        title="見出し（省略時: 雑談通知ロール）",
        description="説明文（省略時: 下のボタンで通知ロールを付けられます。もう一度押すと外れます。）",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def notify_role_panel(
        self,
        interaction: discord.Interaction,
        role1: discord.Role,
        role2: discord.Role,
        title: str = "雑談通知ロール",
        description: str = "下のボタンで通知ロールを付けられます。もう一度押すと外れます。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        roles, err = _validate_roles(interaction.guild, [role1, role2])
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        if len(roles) != 2:
            await interaction.response.send_message(
                "⚠️ 2つのロールは別々にしてください。", ephemeral=True
            )
            return

        view = discord.ui.View(timeout=None)
        labels = ("えぶりわん", "えぶりわん(深夜）")
        styles = (discord.ButtonStyle.success, discord.ButtonStyle.secondary)
        for role, label, style in zip(roles, labels, styles, strict=True):
            view.add_item(
                RoleToggleButton(
                    role_id=role.id,
                    label=label,
                    style=style,
                )
            )

        content = f"💬 **{title}**\n{description}"
        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(content=content, view=view)
            await interaction.response.send_message(
                "✅ 通知ロールパネルを設置しました。", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )

    @app_commands.command(
        name="multi_role_panel",
        description="「その他ロール」パネル（複数選択プルダウンでロールを選択・変更）を設置します",
    )
    @app_commands.describe(
        role1="選択肢にするロール 1（必須）",
        role2="選択肢にするロール 2（任意）",
        role3="選択肢にするロール 3（任意）",
        role4="選択肢にするロール 4（任意）",
        role5="選択肢にするロール 5（任意）",
        role6="選択肢にするロール 6（任意）",
        role7="選択肢にするロール 7（任意）",
        role8="選択肢にするロール 8（任意）",
        role9="選択肢にするロール 9（任意）",
        role10="選択肢にするロール 10（任意）",
        title="パネルのタイトル（省略時: その他ロール）",
        description="パネルの説明文",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def multi_role_panel(
        self,
        interaction: discord.Interaction,
        role1: discord.Role,
        role2: discord.Role | None = None,
        role3: discord.Role | None = None,
        role4: discord.Role | None = None,
        role5: discord.Role | None = None,
        role6: discord.Role | None = None,
        role7: discord.Role | None = None,
        role8: discord.Role | None = None,
        role9: discord.Role | None = None,
        role10: discord.Role | None = None,
        title: str = "その他ロール",
        description: str = "ご希望のロールを選択してください。\n複数選択が可能です。\nロールはいつでも変更できます。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        roles, err = _validate_roles(
            interaction.guild,
            [role1, role2, role3, role4, role5, role6, role7, role8, role9, role10],
        )
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return

        panel_id = secrets.token_hex(4)
        save_multi_role_panel(
            guild_id=interaction.guild.id,
            panel_id=panel_id,
            role_ids=[r.id for r in roles],
        )

        role_mentions = "\n".join(r.mention for r in roles)
        embed = discord.Embed(
            title=title,
            description=f"{description}\n\n{role_mentions}",
            color=discord.Color.blurple(),
        )

        view = discord.ui.View(timeout=None)
        view.add_item(MultiRoleSelectButton(panel_id=panel_id))

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(embed=embed, view=view)
            await interaction.response.send_message(
                "✅ その他ロールパネルを設置しました。", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(RoleToggleButton)
    bot.add_dynamic_items(ExclusiveRoleButton)
    bot.add_dynamic_items(MultiRoleSelectButton)
    await bot.add_cog(RolePanelCog(bot))
