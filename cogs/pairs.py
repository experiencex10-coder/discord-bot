"""ペア申請とペア解消。許可されると指定ロールが付き、解消すると外れる。"""

from __future__ import annotations

import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    get_pair_log_channel_id,
    get_pair_role_id,
    save_pair_log_channel,
    save_pair_role,
)
from utils.interactions import defer_safely, reply_safely
from utils.pairs import (
    clear_pair,
    create_request,
    find_pending,
    get_partner,
    get_request,
    save_pair,
    set_request_status,
)

logger = logging.getLogger(__name__)


class PairPanelButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pair:panel:(?P<action>apply|dissolve)",
):
    def __init__(self, action: str) -> None:
        self.action = action
        apply = action == "apply"
        super().__init__(
            discord.ui.Button(
                label="ペア申請" if apply else "ペア解消",
                style=discord.ButtonStyle.success if apply else discord.ButtonStyle.danger,
                custom_id=f"pair:panel:{action}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> PairPanelButton:
        return cls(match["action"])

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("PairCog")
        if not isinstance(cog, PairCog):
            await interaction.response.send_message("ペア機能を利用できません。", ephemeral=True)
            return
        if self.action == "apply":
            await cog.open_user_select(interaction)
            return
        await cog.dissolve(interaction)


class PairDecisionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pair:decide:(?P<action>approve|reject):(?P<guild_id>[0-9]+):(?P<request_id>[0-9]+)",
):
    def __init__(self, action: str, guild_id: int, request_id: int) -> None:
        self.action = action
        self.guild_id = guild_id
        self.request_id = request_id
        approve = action == "approve"
        super().__init__(
            discord.ui.Button(
                label="許可" if approve else "拒否",
                style=discord.ButtonStyle.success if approve else discord.ButtonStyle.danger,
                custom_id=f"pair:decide:{action}:{guild_id}:{request_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> PairDecisionButton:
        return cls(match["action"], int(match["guild_id"]), int(match["request_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("PairCog")
        if not isinstance(cog, PairCog):
            await interaction.response.send_message("ペア機能を利用できません。", ephemeral=True)
            return
        await cog.handle_decision(
            interaction,
            self.guild_id,
            self.request_id,
            self.action == "approve",
        )


def pair_panel_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(PairPanelButton("apply"))
    view.add_item(PairPanelButton("dissolve"))
    return view


def pair_decision_view(guild_id: int, request_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(PairDecisionButton("approve", guild_id, request_id))
    view.add_item(PairDecisionButton("reject", guild_id, request_id))
    return view


class PairUserSelect(discord.ui.UserSelect):
    def __init__(self, cog: PairCog) -> None:
        super().__init__(
            placeholder="ペア申請する相手を選んでください",
            min_values=1,
            max_values=1,
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.handle_user_select(interaction, self.values[0])


class PairSelectView(discord.ui.View):
    def __init__(self, cog: PairCog, owner_id: int) -> None:
        super().__init__(timeout=120)
        self.owner_id = owner_id
        self.add_item(PairUserSelect(cog))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたの選択ではありません。", ephemeral=True)
            return False
        return True


class PairCog(commands.Cog):
    """ペア申請、許可、解消、VC接続の通知。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _pair_role(self, guild: discord.Guild) -> discord.Role | None:
        role_id = get_pair_role_id(guild.id)
        if role_id is None:
            return None
        return guild.get_role(role_id)

    async def _dm(
        self,
        user_id: int,
        content: str | None = None,
        *,
        embed: discord.Embed | None = None,
        view: discord.ui.View | None = None,
    ) -> bool:
        user = self.bot.get_user(user_id)
        if user is None:
            try:
                user = await self.bot.fetch_user(user_id)
            except discord.HTTPException:
                return False
        try:
            await user.send(content=content, embed=embed, view=view)
            return True
        except discord.HTTPException:
            return False

    async def _notify_log(self, guild: discord.Guild, embed: discord.Embed) -> None:
        channel_id = get_pair_log_channel_id(guild.id)
        if channel_id is None:
            return
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                fetched = await guild.fetch_channel(channel_id)
            except discord.HTTPException:
                logger.warning("ペア通知チャンネルを取得できませんでした: %s", channel_id)
                return
            channel = fetched
        if not isinstance(channel, discord.TextChannel):
            return
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            logger.warning("ペア通知を送れませんでした: channel=%s", channel_id)

    async def _set_pair_role(self, member: discord.Member, role: discord.Role, *, add: bool) -> bool:
        try:
            if add:
                if role not in member.roles:
                    await member.add_roles(role, reason="ペア成立")
            elif role in member.roles:
                await member.remove_roles(role, reason="ペア解消")
            return True
        except discord.HTTPException:
            logger.warning("ペアロールを変更できませんでした: user=%s role=%s", member.id, role.id)
            return False

    @app_commands.command(name="pair_panel", description="ペア申請とペア解消のボタンを設置します")
    @app_commands.describe(
        role="ペアが成立したときに付き、解消すると外れるロール",
        title="見出し（省略時: ペア）",
        description="説明文",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def pair_panel(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
        title: str = "ペア",
        description: str = "ペア申請を押して相手を選んでください。相手が許可するとペアになります。ペア解消を押すとペアが解けます。",
    ) -> None:
        assert interaction.guild is not None
        if role.is_default() or role.managed:
            await interaction.response.send_message("このロールはペア用に使えません。", ephemeral=True)
            return
        me = interaction.guild.me
        if me is None or role >= me.top_role:
            await interaction.response.send_message(
                "Botのロールより下にあるロールを指定してください。",
                ephemeral=True,
            )
            return
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("テキストチャンネルで設置してください。", ephemeral=True)
            return

        save_pair_role(interaction.guild.id, role.id)
        embed = discord.Embed(title=title[:80], description=description[:1000], color=0xE89AB5)
        embed.add_field(name="成立時のロール", value=role.mention, inline=False)
        await interaction.response.send_message("ペアのボタンを設置しました。", ephemeral=True)
        await interaction.channel.send(embed=embed, view=pair_panel_view())

    @app_commands.command(name="pair_log_set", description="ペアの申請と許可通知を送るテキストチャンネルを設定します")
    @app_commands.describe(channel="申請通知と許可通知を送るテキストチャンネル")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def pair_log_set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        assert interaction.guild is not None
        save_pair_log_channel(interaction.guild.id, channel.id)
        await interaction.response.send_message(
            f"ペアの申請と許可通知を {channel.mention} に送るようにしました。",
            ephemeral=True,
        )

    @app_commands.command(name="pair_log_off", description="ペアの申請と許可通知をオフにします")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def pair_log_off(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        save_pair_log_channel(interaction.guild.id, None)
        await interaction.response.send_message(
            "ペアの申請と許可通知をオフにしました。",
            ephemeral=True,
        )

    async def open_user_select(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if get_pair_role_id(interaction.guild.id) is None:
            await interaction.response.send_message(
                "ペア用ロールがまだ設定されていません。管理者に `/pair_panel` で設置してもらってください。",
                ephemeral=True,
            )
            return
        if get_partner(interaction.guild.id, interaction.user.id) is not None:
            await interaction.response.send_message(
                "すでにペアがいます。解消してから申請してください。",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "ペア申請する相手を選んでください。",
            view=PairSelectView(self, interaction.user.id),
            ephemeral=True,
        )

    async def handle_user_select(self, interaction: discord.Interaction, target: discord.abc.User) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        member = interaction.guild.get_member(target.id)
        if member is None:
            await interaction.response.send_message("その人はこのサーバーにいません。", ephemeral=True)
            return
        if member.bot:
            await interaction.response.send_message("Botには申請できません。", ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.response.send_message("自分自身には申請できません。", ephemeral=True)
            return
        if get_partner(interaction.guild.id, interaction.user.id) is not None:
            await interaction.response.send_message("すでにペアがいます。", ephemeral=True)
            return
        if get_partner(interaction.guild.id, member.id) is not None:
            await interaction.response.send_message(
                f"{member.display_name} さんは、すでにペアがいます。",
                ephemeral=True,
            )
            return
        if find_pending(interaction.guild.id, interaction.user.id, member.id) is not None:
            await interaction.response.send_message(
                f"{member.display_name} さんへの申請は、まだ返事待ちです。",
                ephemeral=True,
            )
            return

        acknowledged = await defer_safely(interaction, ephemeral=True)
        request_id = create_request(interaction.guild.id, interaction.user.id, member.id)
        embed = discord.Embed(
            title="ペア申請が届きました",
            description=(
                f"**{interaction.guild.name}** の **{interaction.user.display_name}** さんから、"
                "ペア申請が届きました。\n許可か拒否を選んでください。"
            ),
            color=0xE89AB5,
        )
        embed.add_field(name="申請者", value=interaction.user.mention, inline=False)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)

        sent = await self._dm(
            member.id,
            embed=embed,
            view=pair_decision_view(interaction.guild.id, request_id),
        )
        log = discord.Embed(
            title="ペア申請",
            description=f"{interaction.user.mention} さんが {member.mention} さんにペア申請しました。",
            color=0xE89AB5,
        )
        log.add_field(name="申請者", value=interaction.user.mention, inline=True)
        log.add_field(name="相手", value=member.mention, inline=True)
        await self._notify_log(interaction.guild, log)
        if not sent:
            set_request_status(interaction.guild.id, request_id, "failed")
            text = (
                f"{member.mention} さんにDMを送れませんでした。"
                "相手がサーバーメンバーからのDMを受け取れる設定か確認してください。"
            )
        else:
            text = f"{member.mention} さんにペア申請を送りました。許可か拒否の返事を待ちます。"

        if acknowledged:
            await reply_safely(interaction, text, ephemeral=True)
        else:
            await interaction.followup.send(text, ephemeral=True)

    async def handle_decision(
        self,
        interaction: discord.Interaction,
        guild_id: int,
        request_id: int,
        approved: bool,
    ) -> None:
        request = get_request(guild_id, request_id)
        if request is None or request["status"] != "pending":
            await interaction.response.send_message(
                "この申請はすでに処理済みか、見つかりません。",
                ephemeral=True,
            )
            return
        if interaction.user.id != request["to_id"]:
            await interaction.response.send_message(
                "この申請に返事できるのは、申請を受け取った本人だけです。",
                ephemeral=True,
            )
            return

        guild = self.bot.get_guild(guild_id)
        if guild is None:
            await interaction.response.send_message("サーバーが見つかりません。", ephemeral=True)
            return

        requester = guild.get_member(request["from_id"])
        target = guild.get_member(request["to_id"])
        if not approved:
            set_request_status(guild_id, request_id, "rejected")
            await interaction.response.edit_message(
                content="このペア申請を拒否しました。",
                embed=None,
                view=None,
            )
            if requester is not None:
                await self._dm(
                    requester.id,
                    f"{interaction.user.display_name} さんがペア申請を拒否しました。",
                )
            return

        if requester is None or target is None:
            set_request_status(guild_id, request_id, "failed")
            await interaction.response.edit_message(
                content="相手がサーバーにいないため、ペアにできませんでした。",
                embed=None,
                view=None,
            )
            return
        if get_partner(guild_id, requester.id) is not None or get_partner(guild_id, target.id) is not None:
            set_request_status(guild_id, request_id, "failed")
            await interaction.response.edit_message(
                content="どちらかがすでにペアのため、この申請は成立しませんでした。",
                embed=None,
                view=None,
            )
            return

        role = self._pair_role(guild)
        if role is None:
            await interaction.response.send_message(
                "ペア用ロールが見つかりません。管理者に設定を確認してもらってください。",
                ephemeral=True,
            )
            return

        save_pair(guild_id, requester.id, target.id)
        set_request_status(guild_id, request_id, "approved")
        role_ok = await self._set_pair_role(requester, role, add=True)
        role_ok = await self._set_pair_role(target, role, add=True) and role_ok

        result = f"{requester.display_name} さんとペアになりました。"
        if not role_ok:
            result += "\nロールを付けられませんでした。Botの権限とロールの位置を確認してください。"
        await interaction.response.edit_message(content=result, embed=None, view=None)
        await self._dm(
            requester.id,
            f"{target.display_name} さんがペア申請を許可しました。ペアが成立しました。",
        )
        log = discord.Embed(
            title="ペア成立",
            description=f"{target.mention} さんがペア申請を許可しました。",
            color=0x7DCEA0,
        )
        log.add_field(name="ペア", value=f"{requester.mention} と {target.mention}", inline=False)
        await self._notify_log(guild, log)

    async def dissolve(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        partner_id = get_partner(interaction.guild.id, interaction.user.id)
        if partner_id is None:
            await interaction.response.send_message("いまはペアがいません。", ephemeral=True)
            return

        clear_pair(interaction.guild.id, interaction.user.id)
        myroom = interaction.client.get_cog("MyRoomCog")
        if myroom is not None:
            myroom.store.clear_pair_room(interaction.guild.id, interaction.user.id, partner_id)
        role = self._pair_role(interaction.guild)
        if role is not None:
            await self._set_pair_role(interaction.user, role, add=False)
            partner = interaction.guild.get_member(partner_id)
            if partner is not None:
                await self._set_pair_role(partner, role, add=False)

        partner_name = f"<@{partner_id}>"
        partner_member = interaction.guild.get_member(partner_id)
        if partner_member is not None:
            partner_name = partner_member.display_name
        await interaction.response.send_message(
            f"{partner_name} さんとのペアを解消しました。",
            ephemeral=True,
        )
        await self._dm(
            partner_id,
            f"{interaction.user.display_name} さんがペアを解消しました。",
        )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot or after.channel is None:
            return
        if before.channel is not None and before.channel.id == after.channel.id:
            return
        partner_id = get_partner(member.guild.id, member.id)
        if partner_id is None:
            return
        partner = member.guild.get_member(partner_id)
        if partner is None:
            return
        permissions = after.channel.permissions_for(partner)
        if not permissions.view_channel or not permissions.connect:
            return
        await self._dm(
            partner_id,
            f"{member.display_name} さんが **{after.channel.name}** に入りました。",
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        partner_id = clear_pair(member.guild.id, member.id)
        if partner_id is None:
            return
        myroom = self.bot.get_cog("MyRoomCog")
        if myroom is not None:
            myroom.store.clear_pair_room(member.guild.id, member.id, partner_id)
        role = self._pair_role(member.guild)
        partner = member.guild.get_member(partner_id)
        if role is not None and partner is not None:
            await self._set_pair_role(partner, role, add=False)
        await self._dm(partner_id, f"{member.display_name} さんがサーバーを抜けたため、ペアを解消しました。")


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(PairPanelButton, PairDecisionButton)
    await bot.add_cog(PairCog(bot))
