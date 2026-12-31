"""他のメンバーへのDM申請。Botが申請DMを送り、許可と拒否ができる。"""

from __future__ import annotations

import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import get_guild_config, update_guild_config
from utils.dm_requests import DmRequestStore
from utils.interactions import defer_safely, reply_safely

logger = logging.getLogger(__name__)

NOTE_LIMIT = 200
COOLDOWN_SEC = 30
USER_MENTIONS = discord.AllowedMentions(everyone=False, users=True, roles=False)


class DmRequestDecisionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"dmreq:(?P<action>approve|reject):(?P<request_id>[0-9]+)",
):
    def __init__(self, action: str, request_id: int) -> None:
        self.action = action
        self.request_id = request_id
        approve = action == "approve"
        super().__init__(
            discord.ui.Button(
                label="許可" if approve else "拒否",
                style=discord.ButtonStyle.success if approve else discord.ButtonStyle.danger,
                custom_id=f"dmreq:{action}:{request_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> DmRequestDecisionButton:
        return cls(match["action"], int(match["request_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("DmRequestCog")
        if not isinstance(cog, DmRequestCog):
            await interaction.response.send_message("申請機能を利用できません。", ephemeral=True)
            return
        await cog.handle_decision(interaction, self.request_id, self.action == "approve")


class DmRoomCloseButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"dmreq:close:(?P<channel_id>[0-9]+)",
):
    def __init__(self, channel_id: int) -> None:
        self.channel_id = channel_id
        super().__init__(
            discord.ui.Button(
                label="この部屋を閉じる",
                style=discord.ButtonStyle.secondary,
                custom_id=f"dmreq:close:{channel_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> DmRoomCloseButton:
        return cls(int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("DmRequestCog")
        if not isinstance(cog, DmRequestCog):
            await interaction.response.send_message("申請機能を利用できません。", ephemeral=True)
            return
        await cog.handle_close(interaction, self.channel_id)


def decision_view(request_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(DmRequestDecisionButton("approve", request_id))
    view.add_item(DmRequestDecisionButton("reject", request_id))
    return view


class DmRequestCog(commands.Cog):
    """DM申請を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = DmRequestStore()
        self._cooldowns: dict[int, float] = {}

    async def cog_unload(self) -> None:
        self.store.close()

    async def _log(self, guild_id: int, text: str) -> None:
        channel_id = get_guild_config(guild_id).get("dm_log_channel_id")
        if not channel_id:
            return
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return
        channel = guild.get_channel(int(channel_id))
        if not isinstance(channel, discord.TextChannel):
            return
        try:
            await channel.send(
                text,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.warning("DM申請ログを送れませんでした: guild=%s channel=%s", guild_id, channel_id)

    def _log_line(
        self,
        *,
        guild: discord.Guild | None,
        from_id: int,
        to_id: int,
        note: str,
        result: str,
    ) -> str:
        requester = guild.get_member(from_id) if guild else None
        target = guild.get_member(to_id) if guild else None
        left = requester.mention if requester else f"<@{from_id}>"
        right = target.mention if target else f"<@{to_id}>"
        line = f"DM申請 {left} → {right} ｜ {result}"
        if note:
            short = note if len(note) <= 40 else note[:40] + "…"
            line += f" ｜ {short}"
        return line

    async def _dm(self, user_id: int, content: str) -> bool:
        user = self.bot.get_user(user_id)
        if user is None:
            try:
                user = await self.bot.fetch_user(user_id)
            except discord.HTTPException:
                return False
        try:
            await user.send(content, allowed_mentions=USER_MENTIONS)
            return True
        except discord.HTTPException:
            return False

    @app_commands.command(
        name="dm_request",
        description="他のメンバーに、Bot経由でDM申請を送ります",
    )
    @app_commands.describe(
        user="申請を送る相手",
        message="相手に伝える一言（省略可）",
    )
    @app_commands.guild_only()
    async def dm_request(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        message: str | None = None,
    ) -> None:
        assert interaction.guild is not None
        if user.bot:
            await interaction.response.send_message("Botには申請できません。", ephemeral=True)
            return
        if user.id == interaction.user.id:
            await interaction.response.send_message("自分自身には申請できません。", ephemeral=True)
            return

        now = time.monotonic()
        last = self._cooldowns.get(interaction.user.id, 0.0)
        if now - last < COOLDOWN_SEC:
            wait = int(COOLDOWN_SEC - (now - last)) + 1
            await interaction.response.send_message(
                f"連続では送れません。{wait}秒後にもう一度お試しください。",
                ephemeral=True,
            )
            return

        pending = self.store.find_pending(interaction.guild.id, interaction.user.id, user.id)
        if pending is not None:
            await interaction.response.send_message(
                f"{user.mention} さんへの申請は、まだ返事待ちです。",
                ephemeral=True,
            )
            return

        note = (message or "").strip()
        if len(note) > NOTE_LIMIT:
            await interaction.response.send_message(
                f"メッセージは{NOTE_LIMIT}文字までです。",
                ephemeral=True,
            )
            return

        acknowledged = await defer_safely(interaction, ephemeral=True)
        request = self.store.create(interaction.guild.id, interaction.user.id, user.id, note)

        embed = discord.Embed(
            title="DM申請が届きました",
            description=(
                f"**{interaction.guild.name}** の **{interaction.user.display_name}** さんから、"
                "DM申請が届きました。\n許可か拒否を選んでください。"
            ),
            color=0x3DDC97,
        )
        embed.add_field(name="申請者", value=interaction.user.mention, inline=False)
        if note:
            embed.add_field(name="メッセージ", value=note, inline=False)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.set_footer(text="許可するか、拒否するかを選んでください。")

        async def tell(text: str) -> None:
            if acknowledged:
                await reply_safely(interaction, text, ephemeral=True)
            elif isinstance(interaction.channel, discord.abc.Messageable):
                await interaction.channel.send(f"{interaction.user.mention} {text}")

        try:
            await user.send(
                content=(
                    f"{user.mention} {interaction.user.mention} さんからDM申請が届きました。"
                    "許可か拒否を選んでください。"
                ),
                embed=embed,
                view=decision_view(request.id),
                allowed_mentions=USER_MENTIONS,
            )
        except discord.Forbidden:
            self.store.set_status(request.id, "failed")
            await tell(
                f"{user.mention} さんにDMを送れませんでした。相手がサーバーメンバーからのDMを受け取れる設定か確認してください。"
            )
            return
        except discord.HTTPException:
            self.store.set_status(request.id, "failed")
            logger.exception("DM申請の送信に失敗しました")
            await tell("申請DMを送れませんでした。")
            return

        self._cooldowns[interaction.user.id] = now
        await self._log(
            interaction.guild.id,
            self._log_line(
                guild=interaction.guild,
                from_id=interaction.user.id,
                to_id=user.id,
                note=note,
                result="返事待ち",
            ),
        )
        await tell(f"{user.mention} さんにDM申請を送りました。許可か拒否の返事を待ちます。")

    async def handle_decision(
        self,
        interaction: discord.Interaction,
        request_id: int,
        approved: bool,
    ) -> None:
        request = self.store.get(request_id)
        if request is None or request.status != "pending":
            await interaction.response.send_message(
                "この申請はすでに処理済みか、見つかりません。",
                ephemeral=True,
            )
            return
        if interaction.user.id != request.to_id:
            await interaction.response.send_message(
                "この申請に返事できるのは、申請を受け取った本人だけです。",
                ephemeral=True,
            )
            return

        if not approved:
            self.store.set_status(request.id, "rejected")
            await interaction.response.edit_message(
                content=f"<@{request.from_id}> さんからのDM申請を拒否しました。",
                embed=None,
                view=None,
                allowed_mentions=USER_MENTIONS,
            )
            await self._dm(
                request.from_id,
                f"<@{request.from_id}> <@{request.to_id}> さんがDM申請を拒否しました。",
            )
            guild = self.bot.get_guild(request.guild_id)
            await self._log(
                request.guild_id,
                self._log_line(
                    guild=guild,
                    from_id=request.from_id,
                    to_id=request.to_id,
                    note=request.note,
                    result="拒否",
                ),
            )
            return

        self.store.set_status(request.id, "approved")
        guild = self.bot.get_guild(request.guild_id)
        await interaction.response.edit_message(
            content=f"<@{request.from_id}> さんからのDM申請を許可しました。",
            embed=None,
            view=None,
            allowed_mentions=USER_MENTIONS,
        )
        await self._dm(
            request.from_id,
            f"<@{request.from_id}> <@{request.to_id}> さんがDM申請を許可しました。",
        )
        await self._log(
            request.guild_id,
            self._log_line(
                guild=guild,
                from_id=request.from_id,
                to_id=request.to_id,
                note=request.note,
                result="許可",
            ),
        )

    async def handle_close(self, interaction: discord.Interaction, channel_id: int) -> None:
        request = self.store.find_by_channel(channel_id)
        if request is None:
            await interaction.response.send_message(
                "この部屋の申請記録が見つかりません。",
                ephemeral=True,
            )
            return
        if interaction.user.id not in (request.from_id, request.to_id):
            await interaction.response.send_message(
                "この部屋を閉じられるのは、申請した人と受け取った人だけです。",
                ephemeral=True,
            )
            return
        if interaction.guild is None:
            return
        channel = interaction.guild.get_channel(channel_id)
        self.store.set_status(request.id, "closed", channel_id)
        await interaction.response.send_message("部屋を閉じます。", ephemeral=True)
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.delete(reason=f"DM申請の部屋を閉じる: {interaction.user}")
            except discord.HTTPException:
                logger.warning("DM申請の部屋を削除できませんでした: %s", channel_id)

    @app_commands.command(
        name="dm_log_set",
        description="DM申請の申請ログと結果ログを送るテキストチャンネルを設定します",
    )
    @app_commands.describe(channel="申請ログと結果ログを送るテキストチャンネル")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def dm_log_set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        assert interaction.guild is not None
        update_guild_config(interaction.guild.id, {"dm_log_channel_id": channel.id})
        await interaction.response.send_message(
            f"✅ DM申請のログを {channel.mention} に送るようにしました。",
            ephemeral=True,
        )

    @app_commands.command(name="dm_log_off", description="DM申請ログをオフにします")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def dm_log_off(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        update_guild_config(interaction.guild.id, {"dm_log_channel_id": None})
        await interaction.response.send_message(
            "🔕 DM申請ログをオフにしました。",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(DmRequestDecisionButton, DmRoomCloseButton)
    await bot.add_cog(DmRequestCog(bot))
