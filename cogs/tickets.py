import re
import secrets

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    add_ticket,
    find_user_ticket,
    get_ticket,
    get_ticket_panel,
    remove_ticket,
    save_ticket_panel,
)
from utils.interactions import defer_safely, reply_ephemeral


def _sanitize_channel_name(name: str) -> str:
    cleaned = re.sub(r"[^\w\-ぁ-んァ-ヶ一-龥ー]", "-", name.lower()).strip("-")
    return (cleaned or "user")[:30]


class TicketCloseConfirmView(discord.ui.View):
    """誤操作防止のための相談部屋クローズ確認ビュー。"""

    def __init__(self, channel_id: int) -> None:
        super().__init__(timeout=60)
        self.channel_id = channel_id

    @discord.ui.button(label="本当に閉じる（削除）", style=discord.ButtonStyle.danger)
    async def confirm_close(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.guild is None:
            return

        channel = interaction.guild.get_channel(self.channel_id)
        if channel is None:
            remove_ticket(interaction.guild.id, self.channel_id)
            await interaction.response.edit_message(
                content="⚠️ 相談部屋はすでに削除されています。", view=None
            )
            return

        try:
            await interaction.response.edit_message(
                content="🔒 相談部屋を閉じて削除します...", view=None
            )
            await channel.delete(reason=f"相談部屋クローズ by {interaction.user}")
            remove_ticket(interaction.guild.id, self.channel_id)
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ チャンネルを削除できませんでした。Botの権限を確認してください。",
                ephemeral=True,
            )

    @discord.ui.button(label="キャンセル", style=discord.ButtonStyle.secondary)
    async def cancel_close(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.edit_message(
            content="キャンセルしました。", view=None
        )


class TicketCloseButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"ticket_panel:close:(?P<channel_id>[0-9]+)",
):
    """Bot再起動後も動作する相談部屋クローズボタン。"""

    def __init__(self, channel_id: int) -> None:
        self.channel_id = channel_id
        super().__init__(
            discord.ui.Button(
                label="相談部屋を閉じる",
                emoji="🔒",
                style=discord.ButtonStyle.danger,
                custom_id=f"ticket_panel:close:{channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "TicketCloseButton":
        return cls(channel_id=int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return

        ticket_info = get_ticket(interaction.guild.id, self.channel_id)
        is_admin = interaction.user.guild_permissions.manage_channels
        is_owner = ticket_info is not None and ticket_info.get("user_id") == interaction.user.id
        staff_role_id = ticket_info.get("staff_role_id") if ticket_info else None
        is_staff = staff_role_id is not None and any(
            r.id == int(staff_role_id) for r in interaction.user.roles
        )

        if not (is_owner or is_staff or is_admin):
            await interaction.response.send_message(
                "❌ この相談部屋を閉じられるのは、相談者または運営メンバーのみです。",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "この相談部屋を閉じて削除してもよろしいですか？",
            view=TicketCloseConfirmView(self.channel_id),
            ephemeral=True,
        )


class TicketCreateButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"ticket_panel:create:(?P<panel_id>[a-zA-Z0-9]+)",
):
    """Bot再起動後も動作する「運営に相談する」ボタン。"""

    def __init__(self, panel_id: str, label: str = "運営に相談する") -> None:
        self.panel_id = panel_id
        super().__init__(
            discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.primary,
                custom_id=f"ticket_panel:create:{panel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "TicketCreateButton":
        return cls(
            panel_id=match["panel_id"],
            label=item.label or "運営に相談する",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        guild = interaction.guild
        member = interaction.user

        # すでに開いている相談部屋があれば重複作成を防ぐ
        existing_ch_id = find_user_ticket(guild.id, member.id)
        if existing_ch_id is not None:
            existing_ch = guild.get_channel(existing_ch_id)
            if existing_ch is not None:
                await interaction.response.send_message(
                    f"⚠️ すでに専用の相談部屋が開いています: {existing_ch.mention}",
                    ephemeral=True,
                )
                return
            remove_ticket(guild.id, existing_ch_id)

        panel_conf = get_ticket_panel(guild.id, self.panel_id)
        if panel_conf is None:
            await interaction.response.send_message(
                "⚠️ 相談パネルの設定が見つかりませんでした。管理者に連絡してください。",
                ephemeral=True,
            )
            return

        staff_role_id = panel_conf.get("staff_role_id")
        staff_role = guild.get_role(int(staff_role_id)) if staff_role_id else None

        category: discord.CategoryChannel | None = None
        cat_id = panel_conf.get("category_id")
        if cat_id:
            ch = guild.get_channel(int(cat_id))
            if isinstance(ch, discord.CategoryChannel):
                category = ch

        overwrites: dict[discord.Role | discord.Member, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            member: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
            ),
        }
        if staff_role is not None:
            overwrites[staff_role] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
                manage_messages=True,
            )
        if guild.me is not None:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True,
            )

        channel_name = f"相談-{_sanitize_channel_name(member.display_name)}"
        await defer_safely(interaction, ephemeral=True)
        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"運営への相談部屋作成 by {member}",
            )
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ 相談部屋を作成できませんでした。Botに「チャンネルの管理」権限があるか確認してください。",
            )
            return
        except discord.HTTPException as e:
            await reply_ephemeral(interaction, f"❌ 相談部屋の作成に失敗しました: {e}")
            return

        add_ticket(guild.id, channel.id, member.id, staff_role.id if staff_role else 0)

        view = discord.ui.View(timeout=None)
        view.add_item(TicketCloseButton(channel_id=channel.id))

        mention_line = (
            f"{member.mention} {staff_role.mention}"
            if staff_role is not None
            else member.mention
        )
        embed = discord.Embed(
            title="📩 運営への相談部屋",
            description=(
                f"{member.mention} さん専用の相談部屋を作成しました。\n"
                "ご相談内容をこちらにご記入ください。運営が確認次第お返事いたします。\n\n"
                "相談が完了しましたら、下の **「🔒 相談部屋を閉じる」** ボタンを押してください。"
            ),
            color=discord.Color.blurple(),
        )
        try:
            await channel.send(content=mention_line, embed=embed, view=view)
        except (discord.Forbidden, discord.HTTPException):
            pass

        await reply_ephemeral(
            interaction,
            f"✅ 専用の相談部屋を作成しました: {channel.mention}",
        )


class TicketsCog(commands.Cog):
    """「📩 運営への相談」パネル（専用相談部屋作成）を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        remove_ticket(channel.guild.id, channel.id)

    @app_commands.command(
        name="ticket_panel",
        description="「📩 運営への相談」パネルを設置します",
    )
    @app_commands.describe(
        staff_role="相談部屋を閲覧・対応できる運営ロール（例: @運営）",
        category="相談部屋を作成するカテゴリー（省略時はこのチャンネルのカテゴリー）",
        title="見出し（省略時: 運営への相談）",
        description="説明文（省略時: 下のボタンで専用の相談部屋を作れます。）",
    )
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def ticket_panel(
        self,
        interaction: discord.Interaction,
        staff_role: discord.Role,
        category: discord.CategoryChannel | None = None,
        title: str = "運営への相談",
        description: str = "下のボタンで専用の相談部屋を作れます。",
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        target_category = category
        if target_category is None and isinstance(interaction.channel, discord.abc.GuildChannel):
            target_category = interaction.channel.category

        panel_id = secrets.token_hex(4)
        save_ticket_panel(
            guild_id=interaction.guild.id,
            panel_id=panel_id,
            staff_role_id=staff_role.id,
            category_id=target_category.id if target_category else None,
        )

        view = discord.ui.View(timeout=None)
        view.add_item(TicketCreateButton(panel_id=panel_id))

        content = f"📩 **{title}**\n{description}"

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.channel.send(content=content, view=view)
            await interaction.response.send_message(
                "✅ 運営への相談パネルを設置しました。", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "⚠️ このチャンネルにはパネルを設置できません。", ephemeral=True
            )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(TicketCreateButton)
    bot.add_dynamic_items(TicketCloseButton)
    await bot.add_cog(TicketsCog(bot))
