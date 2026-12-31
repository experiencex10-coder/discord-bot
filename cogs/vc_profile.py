"""VCに入った人のプロフィールを、指定テキストから拾ってそのVCのインチャへ出す。"""

from __future__ import annotations

import asyncio
import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    clear_vc_profile_channels,
    get_vc_profile_channels,
    save_vc_profile_channels,
)
from utils.interactions import defer_safely, reply_ephemeral
from utils.profiles import (
    GENDER_LABELS,
    clear_vc_profile_posts_for_channel,
    get_member_profile,
    get_vc_profile_post,
    list_vc_profile_posts,
    pop_vc_profile_post,
    save_vc_profile_post,
)

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 400
PROFILE_LABEL = re.compile(
    r"^\s*(?:【(?P<label1>[^】\n]{1,20})】|(?P<label2>[^\s:：\n]{1,20})\s*[:：])\s*(?P<value>.*)$"
)


def _is_voice(channel: object | None) -> bool:
    if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
        return True
    channel_type = getattr(channel, "type", None)
    return channel_type in (discord.ChannelType.voice, discord.ChannelType.stage_voice)


def _footer_user_id(message: discord.Message) -> int | None:
    for embed in message.embeds:
        text = embed.footer.text if embed.footer and embed.footer.text else ""
        match = re.search(r"ID:\s*(\d+)", text)
        if match:
            return int(match.group(1))
    return None


def _message_belongs_to(message: discord.Message, user_id: int) -> bool:
    if not message.author.bot and message.author.id == user_id:
        return True

    mention = f"<@{user_id}>"
    mention_nick = f"<@!{user_id}>"
    user_text = str(user_id)
    haystacks = [message.content or ""]
    for embed in message.embeds:
        haystacks.append(embed.title or "")
        haystacks.append(embed.description or "")
        if embed.footer and embed.footer.text:
            haystacks.append(embed.footer.text)
        if embed.author and embed.author.name:
            haystacks.append(embed.author.name)
        for field in embed.fields:
            haystacks.append(field.name or "")
            haystacks.append(field.value or "")
    joined = "\n".join(haystacks)
    return mention in joined or mention_nick in joined or f"ID: {user_text}" in joined


class VcProfileCog(commands.Cog):
    """VC入退室に合わせて、インチャのプロフィール投稿を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._locks: dict[tuple[int, int], asyncio.Lock] = {}
        self._source_cache: dict[tuple[int, int], tuple[int, int]] = {}
        self._synced = False

    def _admin_only(self, interaction: discord.Interaction) -> bool:
        member = interaction.user
        return isinstance(member, discord.Member) and member.guild_permissions.administrator

    def _lock_for(self, guild_id: int, user_id: int) -> asyncio.Lock:
        key = (guild_id, user_id)
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    def _skip_channel(self, guild: discord.Guild, channel: discord.abc.GuildChannel) -> bool:
        if not _is_voice(channel):
            return True
        afk = guild.afk_channel
        return afk is not None and channel.id == afk.id

    def _source_channels(self, guild: discord.Guild) -> list[discord.TextChannel]:
        channels: list[discord.TextChannel] = []
        for channel_id in get_vc_profile_channels(guild.id):
            channel = guild.get_channel(channel_id)
            if isinstance(channel, discord.TextChannel):
                channels.append(channel)
        return channels

    def build_fallback_embed(self, member: discord.Member) -> discord.Embed:
        profile = get_member_profile(member.guild.id, member.id)
        if profile is None:
            embed = discord.Embed(
                title=f"{member.display_name} さんのプロフィール",
                color=discord.Color.green(),
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name="ユーザー", value=member.mention, inline=True)
            embed.set_footer(text=f"ID: {member.id}")
            return embed

        nickname = str(profile.get("nickname") or member.display_name)
        gender_label = GENDER_LABELS.get(str(profile.get("gender_key") or ""), "未設定")
        embed = discord.Embed(
            title=f"🌱 {nickname} さんのプロフィール",
            color=discord.Color.green(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="ユーザー", value=member.mention, inline=True)
        embed.add_field(name="呼び名", value=nickname, inline=True)
        embed.add_field(name="性別", value=gender_label, inline=True)

        age = str(profile.get("age") or "").strip()
        active_time = str(profile.get("active_time") or "").strip()
        hobbies = str(profile.get("hobbies") or "").strip()
        bio = str(profile.get("bio") or "").strip()
        if age:
            embed.add_field(name="年齢・年代", value=age, inline=True)
        if active_time:
            embed.add_field(name="主な活動時間帯", value=active_time, inline=True)
        if hobbies:
            embed.add_field(name="よく遊ぶゲーム・趣味", value=hobbies, inline=False)
        if bio:
            embed.add_field(name="ひとこと自己紹介", value=bio, inline=False)
        embed.set_footer(text=f"ID: {member.id}")
        return embed

    def forget_source(self, guild_id: int, user_id: int) -> None:
        self._source_cache.pop((guild_id, user_id), None)

    async def _cached_source(
        self,
        guild: discord.Guild,
        user_id: int,
    ) -> discord.Message | None:
        cached = self._source_cache.get((guild.id, user_id))
        if cached is None:
            return None
        channel_id, message_id = cached
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            self._source_cache.pop((guild.id, user_id), None)
            return None
        try:
            message = await channel.fetch_message(message_id)
        except discord.HTTPException:
            self._source_cache.pop((guild.id, user_id), None)
            return None
        if not _message_belongs_to(message, user_id):
            self._source_cache.pop((guild.id, user_id), None)
            return None
        return message

    async def find_source_message(
        self,
        guild: discord.Guild,
        user_id: int,
    ) -> discord.Message | None:
        cached = await self._cached_source(guild, user_id)
        if cached is not None:
            return cached
        newest: discord.Message | None = None
        for channel in self._source_channels(guild):
            try:
                async for message in channel.history(limit=HISTORY_LIMIT):
                    if not _message_belongs_to(message, user_id):
                        continue
                    if newest is None or message.created_at > newest.created_at:
                        newest = message
                    break
            except discord.HTTPException:
                logger.warning(
                    "プロフィールチャンネルを読めませんでした: guild=%s channel=%s",
                    guild.id,
                    channel.id,
                )
        if newest is not None:
            self._source_cache[(guild.id, user_id)] = (newest.channel.id, newest.id)
        return newest

    def _copy_embed(self, embed: discord.Embed) -> discord.Embed:
        return discord.Embed.from_dict(embed.to_dict())

    def _image_url(self, message: discord.Message) -> str | None:
        for attachment in message.attachments:
            if attachment.content_type and attachment.content_type.startswith("image/"):
                return attachment.url
            if attachment.url.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
                return attachment.url
        return None

    def _parse_profile_fields(self, text: str) -> tuple[list[tuple[str, str]], str]:
        fields: list[tuple[str, str]] = []
        leftover: list[str] = []
        current_label: str | None = None
        current_lines: list[str] = []

        def flush() -> None:
            nonlocal current_label, current_lines
            if current_label is None:
                return
            value = "\n".join(current_lines).strip()
            if value:
                fields.append((current_label, value[:1024]))
            current_label = None
            current_lines = []

        for raw_line in text.splitlines():
            line = raw_line.rstrip()
            match = PROFILE_LABEL.match(line)
            if match:
                flush()
                current_label = (match.group("label1") or match.group("label2") or "").strip()
                value = (match.group("value") or "").strip()
                current_lines = [value] if value else []
                continue
            if current_label is not None:
                current_lines.append(line)
            elif line.strip():
                leftover.append(line)
        flush()
        return fields[:25], "\n".join(leftover).strip()

    def _layout_from_text(self, member: discord.Member, text: str) -> discord.Embed:
        fields, leftover = self._parse_profile_fields(text)
        embed = discord.Embed(
            title=f"{member.display_name} さんのプロフィール",
            color=discord.Color.green(),
        )
        embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
        embed.set_thumbnail(url=member.display_avatar.url)
        if leftover:
            embed.description = leftover[:4096]
        elif not fields and text:
            embed.description = text[:4096]
        for name, value in fields:
            embed.add_field(name=name[:256], value=value, inline=len(value) <= 30)
        if not embed.description and not embed.fields and text:
            embed.description = text[:4096]
        return embed

    def _layout_from_message(
        self,
        member: discord.Member,
        message: discord.Message,
    ) -> list[discord.Embed]:
        embeds = [self._copy_embed(embed) for embed in message.embeds[:10]]
        image_url = self._image_url(message)
        text = (message.content or "").strip()

        if embeds:
            first = embeds[0]
            if text and not first.description and not first.fields:
                first.description = text[:4096]
            if first.thumbnail.url is None:
                first.set_thumbnail(url=member.display_avatar.url)
            if image_url and first.image.url is None:
                first.set_image(url=image_url)
            return embeds

        embed = self._layout_from_text(member, text) if text else self.build_fallback_embed(member)
        if image_url:
            embed.set_image(url=image_url)
        elif not text and message.attachments:
            embed.description = "\n".join(attachment.url for attachment in message.attachments)[:4096]
        return [embed]

    def _mark_embeds(self, embeds: list[discord.Embed], user_id: int) -> list[discord.Embed]:
        marked = list(embeds)
        if not marked:
            marker = discord.Embed(color=discord.Color.green())
            marker.set_footer(text=f"ID: {user_id}")
            return [marker]
        for embed in marked:
            footer = embed.footer.text if embed.footer and embed.footer.text else ""
            if f"ID: {user_id}" not in footer:
                embed.set_footer(text=f"ID: {user_id}" if not footer else f"{footer} | ID: {user_id}")
        return marked

    async def _resolve_voice_channel(
        self,
        guild: discord.Guild,
        channel: discord.VoiceChannel | discord.StageChannel | discord.abc.GuildChannel | None,
        channel_id: int,
    ) -> discord.VoiceChannel | discord.StageChannel | None:
        if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            return channel
        found = guild.get_channel(channel_id) or self.bot.get_channel(channel_id)
        if isinstance(found, (discord.VoiceChannel, discord.StageChannel)):
            return found
        try:
            fetched = await guild.fetch_channel(channel_id)
        except discord.HTTPException:
            return None
        if isinstance(fetched, (discord.VoiceChannel, discord.StageChannel)):
            return fetched
        return None

    async def _delete_message(
        self,
        channel: discord.VoiceChannel | discord.StageChannel,
        message_id: int,
    ) -> bool:
        try:
            await channel.get_partial_message(message_id).delete()
            return True
        except discord.NotFound:
            return True
        except discord.HTTPException:
            logger.warning(
                "VCプロフィールを消せませんでした: channel=%s message=%s",
                channel.id,
                message_id,
            )
            return False

    async def _purge_user_posts(
        self,
        channel: discord.VoiceChannel | discord.StageChannel,
        user_id: int,
    ) -> None:
        if self.bot.user is None:
            return
        try:
            async for message in channel.history(limit=80):
                if message.author.id != self.bot.user.id:
                    continue
                if not _message_belongs_to(message, user_id):
                    continue
                await self._delete_message(channel, message.id)
        except discord.HTTPException:
            logger.warning(
                "VCプロフィールの残りを確認できませんでした: channel=%s user=%s",
                channel.id,
                user_id,
            )

    async def _delete_post(
        self,
        guild: discord.Guild,
        channel_id: int,
        user_id: int,
        channel: discord.VoiceChannel | discord.StageChannel | discord.abc.GuildChannel | None = None,
    ) -> None:
        post = get_vc_profile_post(guild.id, channel_id, user_id)
        voice_channel = await self._resolve_voice_channel(guild, channel, channel_id)
        if voice_channel is None:
            return
        deleted = True
        if post is not None:
            deleted = await self._delete_message(voice_channel, int(post["message_id"]))
        await self._purge_user_posts(voice_channel, user_id)
        if deleted:
            pop_vc_profile_post(guild.id, channel_id, user_id)

    async def _send_post(
        self,
        member: discord.Member,
        channel: discord.VoiceChannel | discord.StageChannel,
    ) -> None:
        existing = get_vc_profile_post(member.guild.id, channel.id, member.id)
        if existing is not None:
            await self._delete_post(member.guild, channel.id, member.id)

        embeds: list[discord.Embed] = []
        if self._source_channels(member.guild):
            source = await self.find_source_message(member.guild, member.id)
            if source is not None:
                embeds = self._layout_from_message(member, source)
        if not embeds:
            embeds = [self.build_fallback_embed(member)]
        embeds = self._mark_embeds(embeds, member.id)

        try:
            sent = await channel.send(
                embeds=embeds,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.warning(
                "VCプロフィールを送れませんでした: guild=%s channel=%s user=%s",
                member.guild.id,
                channel.id,
                member.id,
            )
            return
        save_vc_profile_post(member.guild.id, channel.id, member.id, sent.id)
        current = member.voice.channel if member.voice is not None else None
        if current is None or current.id != channel.id:
            await self._delete_post(member.guild, channel.id, member.id, channel)

    async def refresh_member(self, member: discord.Member) -> None:
        voice = member.voice
        channel = voice.channel if voice is not None else None
        if channel is None or self._skip_channel(member.guild, channel):
            return
        if not isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            return
        async with self._lock_for(member.guild.id, member.id):
            await self._send_post(member, channel)

    async def _refresh_if_in_voice(self, guild: discord.Guild, user_id: int) -> None:
        member = guild.get_member(user_id)
        if member is None or member.bot:
            return
        await self.refresh_member(member)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot:
            return
        before_ch = before.channel if _is_voice(before.channel) else None
        after_ch = after.channel if _is_voice(after.channel) else None
        if before_ch is after_ch or (
            before_ch is not None
            and after_ch is not None
            and before_ch.id == after_ch.id
        ):
            return

        async with self._lock_for(member.guild.id, member.id):
            if before_ch is not None:
                await self._delete_post(
                    member.guild,
                    before_ch.id,
                    member.id,
                    before_ch,
                )
            if (
                after_ch is not None
                and isinstance(after_ch, (discord.VoiceChannel, discord.StageChannel))
                and not self._skip_channel(member.guild, after_ch)
            ):
                await self._send_post(member, after_ch)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or not isinstance(message.channel, discord.TextChannel):
            return
        if message.channel.id not in get_vc_profile_channels(message.guild.id):
            return
        user_ids: set[int] = set()
        if not message.author.bot:
            user_ids.add(message.author.id)
        for user in message.mentions:
            if not user.bot:
                user_ids.add(user.id)
        for embed in message.embeds:
            footer = embed.footer.text if embed.footer else ""
            if footer and footer.startswith("ID: "):
                raw = footer.removeprefix("ID: ").strip()
                if raw.isdigit():
                    user_ids.add(int(raw))
        for user_id in user_ids:
            if _message_belongs_to(message, user_id):
                self._source_cache[(message.guild.id, user_id)] = (
                    message.channel.id,
                    message.id,
                )
                await self._refresh_if_in_voice(message.guild, user_id)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        if _is_voice(channel):
            clear_vc_profile_posts_for_channel(channel.guild.id, channel.id)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._synced:
            return
        self._synced = True
        for guild in self.bot.guilds:
            await self._sync_guild(guild)

    async def _sync_guild(self, guild: discord.Guild) -> None:
        current: dict[tuple[int, int], discord.Member] = {}
        for channel in list(guild.voice_channels) + list(guild.stage_channels):
            if self._skip_channel(guild, channel):
                continue
            for member in channel.members:
                if member.bot:
                    continue
                current[(channel.id, member.id)] = member

        for post in list_vc_profile_posts(guild.id):
            channel_id = int(post.get("channel_id") or 0)
            user_id = int(post.get("user_id") or 0)
            if (channel_id, user_id) in current:
                continue
            async with self._lock_for(guild.id, user_id):
                await self._delete_post(guild, channel_id, user_id)

        for (channel_id, user_id), member in current.items():
            if get_vc_profile_post(guild.id, channel_id, user_id) is not None:
                continue
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
                continue
            async with self._lock_for(guild.id, user_id):
                if get_vc_profile_post(guild.id, channel_id, user_id) is not None:
                    continue
                await self._send_post(member, channel)

        await self._purge_absent_profiles(guild, current)

    async def _purge_absent_profiles(
        self,
        guild: discord.Guild,
        current: dict[tuple[int, int], discord.Member],
    ) -> None:
        if self.bot.user is None:
            return
        present = {(channel_id, user_id) for channel_id, user_id in current}
        for channel in list(guild.voice_channels) + list(guild.stage_channels):
            if self._skip_channel(guild, channel):
                continue
            try:
                async for message in channel.history(limit=80):
                    if message.author.id != self.bot.user.id:
                        continue
                    user_id = _footer_user_id(message)
                    if user_id is None or (channel.id, user_id) in present:
                        continue
                    await self._delete_message(channel, message.id)
            except discord.HTTPException:
                logger.warning(
                    "退出済みのVCプロフィールを確認できませんでした: channel=%s",
                    channel.id,
                )

    @app_commands.command(
        name="vc_profile_set",
        description="VC入室時にプロフィールを探すテキストチャンネルを最大4つ設定します",
    )
    @app_commands.describe(
        channel1="プロフィールがあるテキストチャンネル",
        channel2="2つ目のテキストチャンネル（任意）",
        channel3="3つ目のテキストチャンネル（任意）",
        channel4="4つ目のテキストチャンネル（任意）",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def vc_profile_set(
        self,
        interaction: discord.Interaction,
        channel1: discord.TextChannel,
        channel2: discord.TextChannel | None = None,
        channel3: discord.TextChannel | None = None,
        channel4: discord.TextChannel | None = None,
    ) -> None:
        assert interaction.guild is not None
        if not self._admin_only(interaction):
            await interaction.response.send_message(
                "この設定ができるのは、管理権限がある人だけです。",
                ephemeral=True,
            )
            return

        channels = [ch for ch in (channel1, channel2, channel3, channel4) if ch is not None]
        channel_ids: list[int] = []
        for channel in channels:
            if channel.id not in channel_ids:
                channel_ids.append(channel.id)
        save_vc_profile_channels(interaction.guild.id, channel_ids)
        self._source_cache.clear()
        mentions = " ".join(channel.mention for channel in channels)
        await interaction.response.send_message(
            f"✅ VCに入った人のプロフィールを {mentions} から探すようにしました。",
            ephemeral=True,
        )

    @app_commands.command(
        name="vc_profile_status",
        description="VCプロフィールの参照チャンネルを表示します",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def vc_profile_status(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        if not self._admin_only(interaction):
            await interaction.response.send_message(
                "この設定を見られるのは、管理権限がある人だけです。",
                ephemeral=True,
            )
            return
        channels = self._source_channels(interaction.guild)
        if not channels:
            await interaction.response.send_message(
                "プロフィールを探すテキストチャンネルはまだ設定されていません。",
                ephemeral=True,
            )
            return
        mentions = " ".join(channel.mention for channel in channels)
        await interaction.response.send_message(
            f"VCに入った人のプロフィールは {mentions} から探します。",
            ephemeral=True,
        )

    @app_commands.command(
        name="vc_profile_off",
        description="指定テキストからのVCプロフィール参照をやめます",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def vc_profile_off(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        if not self._admin_only(interaction):
            await interaction.response.send_message(
                "この設定ができるのは、管理権限がある人だけです。",
                ephemeral=True,
            )
            return
        acknowledged = await defer_safely(interaction, ephemeral=True)
        if not acknowledged:
            return
        clear_vc_profile_channels(interaction.guild.id)
        self._source_cache.clear()
        await reply_ephemeral(
            interaction,
            "✅ 指定テキストからのプロフィール参照をやめました。",
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(VcProfileCog(bot))
