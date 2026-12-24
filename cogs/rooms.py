import re
import secrets
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    add_temp_room,
    get_guild_config,
    get_room_panel,
    get_temp_room,
    remove_temp_room,
    save_room_panel,
)
from utils.interactions import defer_safely, reply_ephemeral

# プリセット定義: (ラベル, モード["public"|"private"], 人数制限[0=無制限], ボタンスタイル)
PresetDef = tuple[str, Literal["public", "private"], int, discord.ButtonStyle]

PANEL_PRESETS: dict[str, tuple[PresetDef, ...]] = {
    "standard": (
        ("3人部屋", "public", 3, discord.ButtonStyle.primary),
        ("4人部屋", "public", 4, discord.ButtonStyle.primary),
        ("5人部屋", "public", 5, discord.ButtonStyle.primary),
        ("フリールーム", "public", 0, discord.ButtonStyle.secondary),
        ("個室", "private", 0, discord.ButtonStyle.danger),
    ),
    "temp_member": (
        ("3人部屋", "public", 3, discord.ButtonStyle.primary),
        ("4人部屋", "public", 4, discord.ButtonStyle.primary),
        ("5人部屋", "public", 5, discord.ButtonStyle.primary),
        ("大部屋", "public", 0, discord.ButtonStyle.secondary),
    ),
}

PANEL_DEFAULTS: dict[str, tuple[str, str]] = {
    "standard": ("VC作成", "作りたい部屋を選んでください。"),
    "temp_member": ("仮メンバー用VC作成", "仮メンバー・正式メンバー・運営が利用できます。"),
}


async def _create_temp_room(
    interaction: discord.Interaction,
    room_type: Literal["text", "voice"],
    name: str,
    category: discord.CategoryChannel | None = None,
    user_limit: int = 0,
    allowed_role_ids: list[int] | None = None,
    is_private: bool = False,
) -> None:
    if interaction.guild is None or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message(
            "サーバー内でのみ使用できます。", ephemeral=True
        )
        return

    guild = interaction.guild
    if category is None:
        conf = get_guild_config(guild.id)
        cat_id = conf.get("room_category_id")
        if cat_id:
            ch = guild.get_channel(int(cat_id))
            if isinstance(ch, discord.CategoryChannel):
                category = ch
        if category is None and isinstance(interaction.channel, discord.abc.GuildChannel):
            category = interaction.channel.category

    clean_name = name.strip()[:90]
    if not clean_name:
        await reply_ephemeral(interaction, "⚠️ 部屋名を入力してください。")
        return

    # 部屋の作成は3秒を超えやすいので、先に応答して「応答しませんでした」を防ぐ
    if not interaction.response.is_done():
        await defer_safely(interaction, ephemeral=True)

    overwrites: dict[discord.Role | discord.Member, discord.PermissionOverwrite] | None = None

    if is_private:
        # 個室: 作成者とBotのみ閲覧・接続可能（招待ボタンで他メンバーを追加可能）
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False, connect=False
            ),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, connect=True, manage_channels=True
            ),
        }
        bot_member = guild.me
        if bot_member is None and interaction.client.user is not None:
            bot_member = guild.get_member(interaction.client.user.id)
        if bot_member is not None:
            overwrites[bot_member] = discord.PermissionOverwrite(
                view_channel=True,
                connect=True,
                manage_channels=True,
                send_messages=True,
                move_members=True,
            )
    elif allowed_role_ids:
        # 利用可能ロールが指定されている場合は、そのロールと作成者・Botのみアクセス可能に設定
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False, connect=False
            ),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, connect=True, manage_channels=True
            ),
        }
        bot_member = guild.me
        if bot_member is None and interaction.client.user is not None:
            bot_member = guild.get_member(interaction.client.user.id)
        if bot_member is not None:
            overwrites[bot_member] = discord.PermissionOverwrite(
                view_channel=True,
                connect=True,
                manage_channels=True,
                send_messages=True,
            )
        for role_id in allowed_role_ids:
            role = guild.get_role(role_id)
            if role is not None:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True, connect=True
                )

    try:
        if room_type == "text":
            kwargs: dict = {
                "name": clean_name,
                "category": category,
                "reason": f"一時テキスト部屋作成 by {interaction.user}",
            }
            if overwrites is not None:
                kwargs["overwrites"] = overwrites
            channel = await guild.create_text_channel(**kwargs)
        else:
            kwargs = {
                "name": clean_name,
                "category": category,
                "user_limit": max(0, min(99, user_limit)),
                "reason": f"一時ボイス部屋作成 by {interaction.user}",
            }
            if overwrites is not None:
                kwargs["overwrites"] = overwrites
            channel = await guild.create_voice_channel(**kwargs)
    except discord.Forbidden:
        await reply_ephemeral(
            interaction,
            "❌ チャンネルを作成できませんでした。Botに「チャンネルの管理」権限があるか確認してください。",
        )
        return
    except discord.HTTPException as e:
        await reply_ephemeral(interaction, f"❌ チャンネルの作成に失敗しました: {e}")
        return

    add_temp_room(guild.id, channel.id, interaction.user.id, room_type)

    # 部屋内に管理ボタン付きの案内メッセージを送信
    control_view = discord.ui.View(timeout=None)
    if is_private:
        control_view.add_item(RoomInviteButton(channel_id=channel.id))
        control_view.add_item(RoomRevokeButton(channel_id=channel.id))
    control_view.add_item(RoomRenameButton(channel_id=channel.id))
    control_view.add_item(RoomDeleteButton(channel_id=channel.id))

    if room_type == "text":
        desc = (
            f"{interaction.user.mention} が一時テキスト部屋を作成しました。\n"
            "• 下の **「✏️ 部屋名を変更」** ボタンから部屋名を変更できます。\n"
            "• 使い終わったら **「🗑️ 部屋を削除」** または `/room_delete` で削除できます。"
        )
        title = f"💬 {channel.name}"
        color = discord.Color.teal()
    elif is_private:
        desc = (
            f"{interaction.user.mention} が **個室（プライベートVC）** を作成しました。\n"
            "• 下の **「➕ メンバーを招待」** ボタンから入室を許可するメンバーを選べます。\n"
            "• **「✏️ 部屋名を変更」** ボタンから部屋名を変更できます。\n"
            "• 全員が退出すると自動で削除されます。"
        )
        title = f"🔒 {channel.name}"
        color = discord.Color.red()
    else:
        limit_text = f"{user_limit}人" if user_limit > 0 else "無制限"
        desc = (
            f"{interaction.user.mention} が一時ボイス部屋を作成しました（人数制限: {limit_text}）。\n"
            "• 下の **「✏️ 部屋名を変更」** ボタンから部屋名を変更できます。\n"
            "• 全員が退出すると自動で削除されます。手動で削除したい場合は下のボタンを押してください。"
        )
        title = f"🎙️ {channel.name}"
        color = discord.Color.teal()

    embed = discord.Embed(title=title, description=desc, color=color)
    try:
        await channel.send(embed=embed, view=control_view)
    except (discord.Forbidden, discord.HTTPException):
        pass

    await reply_ephemeral(interaction, f"✅ 部屋を作成しました: {channel.mention}")


class MemberManageSelect(discord.ui.UserSelect):
    """個室へのメンバー招待・許可取消用のユーザー選択メニュー。"""

    def __init__(self, channel_id: int, action: Literal["invite", "revoke"]) -> None:
        self.channel_id = channel_id
        self.action = action
        placeholder = (
            "個室に招待するメンバーを選択（複数可）"
            if action == "invite"
            else "入室許可を取り消すメンバーを選択（複数可）"
        )
        super().__init__(placeholder=placeholder, min_values=1, max_values=10)

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        channel = interaction.guild.get_channel(self.channel_id)
        if not isinstance(channel, (discord.VoiceChannel, discord.TextChannel)):
            await interaction.response.send_message(
                "⚠️ 対象の部屋が見つかりませんでした。", ephemeral=True
            )
            return

        updated: list[str] = []
        for user in self.values:
            member = interaction.guild.get_member(user.id)
            if member is None or member.id == interaction.user.id:
                continue
            try:
                if self.action == "invite":
                    await channel.set_permissions(
                        member,
                        view_channel=True,
                        connect=True,
                        reason=f"個室へ招待 by {interaction.user}",
                    )
                    updated.append(member.mention)
                else:
                    await channel.set_permissions(
                        member,
                        overwrite=None,
                        reason=f"個室の許可取消 by {interaction.user}",
                    )
                    # VC接続中なら切断を試みる
                    if (
                        isinstance(channel, discord.VoiceChannel)
                        and member.voice
                        and member.voice.channel
                        and member.voice.channel.id == channel.id
                    ):
                        try:
                            await member.move_to(None, reason="個室の許可取消")
                        except discord.Forbidden:
                            pass
                    updated.append(member.mention)
            except discord.Forbidden:
                await interaction.response.send_message(
                    "❌ チャンネルの権限を変更できませんでした。Botの権限を確認してください。",
                    ephemeral=True,
                )
                return

        if not updated:
            await interaction.response.send_message(
                "⚠️ 変更対象のメンバーがいませんでした。", ephemeral=True
            )
            return

        if self.action == "invite":
            await interaction.response.send_message(
                f"✅ {', '.join(updated)} を {channel.mention} に招待しました。",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"➖ {', '.join(updated)} の {channel.mention} への入室許可を取り消しました。",
                ephemeral=True,
            )


class RoomInviteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"room_panel:invite:(?P<channel_id>[0-9]+)",
):
    """個室にメンバーを招待するボタン（Bot再起動後も動作）。"""

    def __init__(self, channel_id: int) -> None:
        self.channel_id = channel_id
        super().__init__(
            discord.ui.Button(
                label="メンバーを招待",
                emoji="➕",
                style=discord.ButtonStyle.success,
                custom_id=f"room_panel:invite:{channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RoomInviteButton":
        return cls(channel_id=int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return

        room_info = get_temp_room(interaction.guild.id, self.channel_id)
        is_admin = interaction.user.guild_permissions.manage_channels
        is_owner = room_info is not None and room_info.get("owner_id") == interaction.user.id
        if not (is_owner or is_admin):
            await interaction.response.send_message(
                "❌ メンバーを招待できるのは、個室の作成者または管理者のみです。",
                ephemeral=True,
            )
            return

        view = discord.ui.View(timeout=180)
        view.add_item(MemberManageSelect(self.channel_id, "invite"))
        await interaction.response.send_message(
            "招待したいメンバーを下のメニューから選んでください。",
            view=view,
            ephemeral=True,
        )


class RoomRevokeButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"room_panel:revoke:(?P<channel_id>[0-9]+)",
):
    """個室の入室許可を取り消すボタン（Bot再起動後も動作）。"""

    def __init__(self, channel_id: int) -> None:
        self.channel_id = channel_id
        super().__init__(
            discord.ui.Button(
                label="許可を取消",
                emoji="➖",
                style=discord.ButtonStyle.secondary,
                custom_id=f"room_panel:revoke:{channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RoomRevokeButton":
        return cls(channel_id=int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return

        room_info = get_temp_room(interaction.guild.id, self.channel_id)
        is_admin = interaction.user.guild_permissions.manage_channels
        is_owner = room_info is not None and room_info.get("owner_id") == interaction.user.id
        if not (is_owner or is_admin):
            await interaction.response.send_message(
                "❌ 許可を取り消せるのは、個室の作成者または管理者のみです。",
                ephemeral=True,
            )
            return

        view = discord.ui.View(timeout=180)
        view.add_item(MemberManageSelect(self.channel_id, "revoke"))
        await interaction.response.send_message(
            "入室許可を取り消したいメンバーを選んでください。",
            view=view,
            ephemeral=True,
        )


class RoomPresetButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"vc_panel:create:(?P<panel_id>[a-zA-Z0-9]+):(?P<mode>public|private):(?P<limit>[0-9]+)",
):
    """Bot再起動後も動作する、ワンクリックVC作成ボタン。"""

    def __init__(
        self,
        panel_id: str,
        mode: Literal["public", "private"],
        limit: int,
        label: str,
        style: discord.ButtonStyle = discord.ButtonStyle.primary,
    ) -> None:
        self.panel_id = panel_id
        self.mode = mode
        self.limit = limit
        self.room_label = label
        super().__init__(
            discord.ui.Button(
                label=label,
                style=style,
                custom_id=f"vc_panel:create:{panel_id}:{mode}:{limit}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RoomPresetButton":
        panel_id = match["panel_id"]
        mode: Literal["public", "private"] = (
            "private" if match["mode"] == "private" else "public"
        )
        limit = int(match["limit"])
        default_label = "個室" if mode == "private" else (f"{limit}人部屋" if limit > 0 else "フリールーム")
        label = item.label or default_label
        style = item.style or discord.ButtonStyle.primary
        return cls(panel_id=panel_id, mode=mode, limit=limit, label=label, style=style)

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        panel_conf = get_room_panel(interaction.guild.id, self.panel_id) or {}
        allowed_role_ids: list[int] = panel_conf.get("allowed_role_ids", [])

        # ロール制限が設定されている場合は権限チェック（管理者は常に許可）
        if allowed_role_ids and not interaction.user.guild_permissions.administrator:
            member_role_ids = {r.id for r in interaction.user.roles}
            if not any(rid in member_role_ids for rid in allowed_role_ids):
                await interaction.response.send_message(
                    "❌ このパネルを利用できるロールを持っていません。",
                    ephemeral=True,
                )
                return

        category: discord.CategoryChannel | None = None
        cat_id = panel_conf.get("category_id")
        if cat_id:
            ch = interaction.guild.get_channel(int(cat_id))
            if isinstance(ch, discord.CategoryChannel):
                category = ch

        is_private = self.mode == "private"
        prefix = "🔒 個室" if is_private else self.room_label
        default_name = f"{prefix}｜{interaction.user.display_name}"[:90]
        await interaction.response.send_modal(
            RoomCreateModal(
                default_name=default_name,
                category=category,
                user_limit=self.limit,
                allowed_role_ids=allowed_role_ids if allowed_role_ids else None,
                is_private=is_private,
            )
        )


class RoomCreateModal(discord.ui.Modal, title="部屋を作成（部屋名を設定）"):
    """VC作成パネルのボタンを押した際に部屋名を入力・編集できるモーダル。"""

    def __init__(
        self,
        *,
        default_name: str,
        category: discord.CategoryChannel | None,
        user_limit: int,
        allowed_role_ids: list[int] | None,
        is_private: bool,
    ) -> None:
        super().__init__()
        self.category = category
        self.user_limit = user_limit
        self.allowed_role_ids = allowed_role_ids
        self.is_private = is_private
        self.room_name_input = discord.ui.TextInput(
            label="部屋名（そのまま送信で初期名になります）",
            default=default_name[:90],
            placeholder="例: 雑談ルーム / ゲーム通話",
            required=True,
            max_length=90,
        )
        self.add_item(self.room_name_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await _create_temp_room(
            interaction=interaction,
            room_type="voice",
            name=str(self.room_name_input.value),
            category=self.category,
            user_limit=self.user_limit,
            allowed_role_ids=self.allowed_role_ids,
            is_private=self.is_private,
        )


class RoomRenameModal(discord.ui.Modal, title="部屋名を変更"):
    """作成済みの一時部屋のチャンネル名を変更するモーダル。"""

    def __init__(self, channel: discord.VoiceChannel | discord.TextChannel) -> None:
        super().__init__()
        self.channel = channel
        self.new_name_input = discord.ui.TextInput(
            label="新しい部屋名",
            default=channel.name[:90],
            placeholder="新しい部屋名を入力してください",
            required=True,
            max_length=90,
        )
        self.add_item(self.new_name_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        clean_name = str(self.new_name_input.value).strip()[:90]
        if not clean_name:
            await interaction.response.send_message(
                "⚠️ 部屋名を入力してください。", ephemeral=True
            )
            return
        if clean_name == self.channel.name:
            await interaction.response.send_message(
                "ℹ️ 現在の部屋名と同じです。", ephemeral=True
            )
            return

        await defer_safely(interaction, ephemeral=True)
        try:
            await self.channel.edit(
                name=clean_name,
                reason=f"一時部屋名変更 by {interaction.user}",
            )
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ チャンネル名を変更できませんでした。Botの「チャンネルの管理」権限を確認してください。",
            )
            return
        except discord.HTTPException as e:
            await reply_ephemeral(
                interaction,
                f"❌ チャンネル名の変更に失敗しました（Discordの仕様上、10分間に2回までの制限があります）: {e}",
            )
            return

        # 案内パネルの見出しも更新を試みる
        if interaction.message and interaction.message.embeds:
            embed = interaction.message.embeds[0].copy()
            old_title = embed.title or ""
            prefix = "🔒 " if old_title.startswith("🔒") else ("💬 " if old_title.startswith("💬") else "🎙️ ")
            embed.title = f"{prefix}{clean_name}"
            try:
                await interaction.message.edit(embed=embed)
            except (discord.Forbidden, discord.HTTPException):
                pass

        await reply_ephemeral(
            interaction, f"✅ 部屋名を **{clean_name}** に変更しました。"
        )


class RoomRenameButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"room_panel:rename:(?P<channel_id>[0-9]+)",
):
    """Bot再起動後も動作する一時部屋名変更ボタン。"""

    def __init__(self, channel_id: int) -> None:
        self.channel_id = channel_id
        super().__init__(
            discord.ui.Button(
                label="部屋名を変更",
                emoji="✏️",
                style=discord.ButtonStyle.primary,
                custom_id=f"room_panel:rename:{channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RoomRenameButton":
        return cls(channel_id=int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        room_info = get_temp_room(interaction.guild.id, self.channel_id)
        is_admin = interaction.user.guild_permissions.manage_channels
        is_owner = room_info is not None and room_info.get("owner_id") == interaction.user.id
        if not (is_owner or is_admin):
            await interaction.response.send_message(
                "❌ 部屋名を変更できるのは、部屋の作成者またはチャンネル管理権限を持つメンバーのみです。",
                ephemeral=True,
            )
            return

        channel = interaction.guild.get_channel(self.channel_id)
        if not isinstance(channel, (discord.VoiceChannel, discord.TextChannel)):
            await interaction.response.send_message(
                "⚠️ 対象の部屋が見つかりませんでした。", ephemeral=True
            )
            return

        await interaction.response.send_modal(RoomRenameModal(channel))


class RoomDeleteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"room_panel:delete:(?P<channel_id>[0-9]+)",
):
    """Bot再起動後も動作する一時部屋削除ボタン。"""

    def __init__(self, channel_id: int) -> None:
        self.channel_id = channel_id
        super().__init__(
            discord.ui.Button(
                label="部屋を削除",
                emoji="🗑️",
                style=discord.ButtonStyle.danger,
                custom_id=f"room_panel:delete:{channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "RoomDeleteButton":
        return cls(channel_id=int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ使用できます。", ephemeral=True
            )
            return

        room_info = get_temp_room(interaction.guild.id, self.channel_id)
        is_admin = interaction.user.guild_permissions.manage_channels
        is_owner = room_info is not None and room_info.get("owner_id") == interaction.user.id

        if not (is_owner or is_admin):
            await interaction.response.send_message(
                "❌ この部屋を削除できるのは、部屋の作成者またはチャンネル管理権限を持つメンバーのみです。",
                ephemeral=True,
            )
            return

        channel = interaction.guild.get_channel(self.channel_id)
        if channel is None:
            remove_temp_room(interaction.guild.id, self.channel_id)
            await interaction.response.send_message(
                "⚠️ チャンネルはすでに削除されています。", ephemeral=True
            )
            return

        try:
            await interaction.response.send_message(
                "🗑️ 部屋を削除します...", ephemeral=True
            )
            await channel.delete(reason=f"一時部屋削除 by {interaction.user}")
            remove_temp_room(interaction.guild.id, self.channel_id)
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ チャンネルを削除できませんでした。Botの権限を確認してください。",
                ephemeral=True,
            )


class RoomsCog(commands.Cog):
    """一時テキスト/ボイス部屋の作成・自動削除を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        # 退出元のチャンネルが一時ボイス部屋で、誰もいなくなったら自動削除
        if before.channel is None or before.channel == after.channel:
            return

        channel = before.channel
        room_info = get_temp_room(member.guild.id, channel.id)
        if room_info is None or room_info.get("type") != "voice":
            return

        if len(channel.members) == 0:
            try:
                await channel.delete(reason="一時ボイス部屋が空になったため自動削除")
            except (discord.Forbidden, discord.NotFound):
                pass
            finally:
                remove_temp_room(member.guild.id, channel.id)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        remove_temp_room(channel.guild.id, channel.id)

    @app_commands.command(
        name="room_panel",
        description="ボタン選択式のVC作成パネルを設置します",
    )
    @app_commands.describe(
        panel_type="パネルの種類（通常VCパネル / 仮メンバー用VCパネル）",
        title="パネルの見出し（省略時はパネル種類ごとのデフォルト）",
        description="説明文（省略時はパネル種類ごとのデフォルト）",
        category="作成したVCを配置するカテゴリー（省略時はこのチャンネルのカテゴリー）",
        allowed_role1="利用を許可するロール 1（任意・未指定なら全員利用可）",
        allowed_role2="利用を許可するロール 2（任意）",
        allowed_role3="利用を許可するロール 3（任意）",
    )
    @app_commands.choices(
        panel_type=[
            app_commands.Choice(
                name="通常VCパネル（3人/4人/5人/フリールーム/個室）", value="standard"
            ),
            app_commands.Choice(
                name="仮メンバー用VCパネル（3人/4人/5人/大部屋）", value="temp_member"
            ),
        ]
    )
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def room_panel(
        self,
        interaction: discord.Interaction,
        panel_type: str = "standard",
        title: str | None = None,
        description: str | None = None,
        category: discord.CategoryChannel | None = None,
        allowed_role1: discord.Role | None = None,
        allowed_role2: discord.Role | None = None,
        allowed_role3: discord.Role | None = None,
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None

        presets = PANEL_PRESETS.get(panel_type, PANEL_PRESETS["standard"])
        default_title, default_desc = PANEL_DEFAULTS.get(
            panel_type, PANEL_DEFAULTS["standard"]
        )

        target_category = category
        if target_category is None and isinstance(interaction.channel, discord.abc.GuildChannel):
            target_category = interaction.channel.category

        allowed_roles = [
            r for r in (allowed_role1, allowed_role2, allowed_role3) if r is not None
        ]
        allowed_role_ids = list(dict.fromkeys(r.id for r in allowed_roles))

        panel_id = secrets.token_hex(4)
        save_room_panel(
            guild_id=interaction.guild.id,
            panel_id=panel_id,
            category_id=target_category.id if target_category else None,
            allowed_role_ids=allowed_role_ids,
        )

        view = discord.ui.View(timeout=None)
        for label, mode, limit, style in presets:
            view.add_item(
                RoomPresetButton(
                    panel_id=panel_id,
                    mode=mode,
                    limit=limit,
                    label=label,
                    style=style,
                )
            )

        content = f"🎙️ **{title or default_title}**\n{description or default_desc}"

        if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            if not interaction.response.is_done():
                await defer_safely(interaction, ephemeral=True)
            await interaction.channel.send(content=content, view=view)
            await reply_ephemeral(interaction, "✅ VC作成パネルを設置しました。")
        else:
            await reply_ephemeral(interaction, "⚠️ このチャンネルにはパネルを設置できません。")

    @app_commands.command(
        name="room_create",
        description="一時的なテキスト部屋またはボイス部屋を作成します",
    )
    @app_commands.describe(
        room_type="作成する部屋の種類（text: テキスト / voice: ボイス）",
        name="部屋の名前",
        category="作成先のカテゴリー（任意）",
        user_limit="ボイス部屋の人数制限（0 で無制限、1〜99）",
    )
    @app_commands.guild_only()
    async def room_create(
        self,
        interaction: discord.Interaction,
        room_type: Literal["text", "voice"],
        name: str,
        category: discord.CategoryChannel | None = None,
        user_limit: app_commands.Range[int, 0, 99] = 0,
    ) -> None:
        await _create_temp_room(
            interaction=interaction,
            room_type=room_type,
            name=name,
            category=category,
            user_limit=user_limit,
        )

    @app_commands.command(
        name="room_rename",
        description="作成した一時部屋の名前を変更します",
    )
    @app_commands.describe(
        name="新しい部屋名",
        channel="変更する一時部屋（省略時はこのコマンドを実行したチャンネル）",
    )
    @app_commands.guild_only()
    async def room_rename(
        self,
        interaction: discord.Interaction,
        name: str,
        channel: discord.TextChannel | discord.VoiceChannel | None = None,
    ) -> None:
        assert interaction.guild is not None
        assert isinstance(interaction.user, discord.Member)

        target = channel or interaction.channel
        if not isinstance(target, (discord.TextChannel, discord.VoiceChannel)):
            await interaction.response.send_message(
                "⚠️ 名前を変更できるチャンネルを指定してください。", ephemeral=True
            )
            return

        room_info = get_temp_room(interaction.guild.id, target.id)
        if room_info is None:
            await interaction.response.send_message(
                "⚠️ このチャンネルはBotで作成された一時部屋ではありません。",
                ephemeral=True,
            )
            return

        is_admin = interaction.user.guild_permissions.manage_channels
        is_owner = room_info.get("owner_id") == interaction.user.id
        if not (is_owner or is_admin):
            await interaction.response.send_message(
                "❌ 部屋名を変更できるのは、作成者またはチャンネル管理権限を持つメンバーのみです。",
                ephemeral=True,
            )
            return

        clean_name = name.strip()[:90]
        if not clean_name:
            await interaction.response.send_message(
                "⚠️ 部屋名を入力してください。", ephemeral=True
            )
            return

        await defer_safely(interaction, ephemeral=True)
        try:
            await target.edit(
                name=clean_name,
                reason=f"一時部屋名変更 by {interaction.user}",
            )
        except discord.Forbidden:
            await reply_ephemeral(
                interaction,
                "❌ チャンネル名を変更できませんでした。Botの権限を確認してください。",
            )
            return
        except discord.HTTPException as e:
            await reply_ephemeral(
                interaction,
                f"❌ チャンネル名の変更に失敗しました（10分間に2回までの制限があります）: {e}",
            )
            return

        await reply_ephemeral(
            interaction, f"✅ 部屋名を **{clean_name}** に変更しました。"
        )

    @app_commands.command(
        name="room_delete",
        description="作成した一時部屋を削除します",
    )
    @app_commands.describe(
        channel="削除する一時部屋（省略時はこのコマンドを実行したチャンネル）"
    )
    @app_commands.guild_only()
    async def room_delete(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | discord.VoiceChannel | None = None,
    ) -> None:
        assert interaction.guild is not None
        assert isinstance(interaction.user, discord.Member)

        target = channel or interaction.channel
        if not isinstance(target, (discord.TextChannel, discord.VoiceChannel)):
            await interaction.response.send_message(
                "⚠️ 削除できるチャンネルを指定してください。", ephemeral=True
            )
            return

        room_info = get_temp_room(interaction.guild.id, target.id)
        if room_info is None:
            await interaction.response.send_message(
                "⚠️ このチャンネルはBotで作成された一時部屋ではありません。",
                ephemeral=True,
            )
            return

        is_admin = interaction.user.guild_permissions.manage_channels
        is_owner = room_info.get("owner_id") == interaction.user.id
        if not (is_owner or is_admin):
            await interaction.response.send_message(
                "❌ この部屋を削除できるのは、作成者またはチャンネル管理権限を持つメンバーのみです。",
                ephemeral=True,
            )
            return

        try:
            await interaction.response.send_message(
                f"🗑️ `{target.name}` を削除します...", ephemeral=True
            )
            await target.delete(reason=f"一時部屋削除 by {interaction.user}")
            remove_temp_room(interaction.guild.id, target.id)
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ チャンネルを削除できませんでした。Botの権限を確認してください。",
                ephemeral=True,
            )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(RoomPresetButton)
    bot.add_dynamic_items(RoomInviteButton)
    bot.add_dynamic_items(RoomRevokeButton)
    bot.add_dynamic_items(RoomRenameButton)
    bot.add_dynamic_items(RoomDeleteButton)
    await bot.add_cog(RoomsCog(bot))
