"""VC入室時にメンバーのプロフィールを参照し、そのVC内のテキストチャット（インチャ）へ掲載する。"""

from __future__ import annotations

import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import (
    clear_vc_profile_channels,
    get_guild_config,
    get_vc_profile_channels,
    save_vc_profile_channels,
)
from utils.profiles import get_member_profile

logger = logging.getLogger(__name__)

# 同じVCへ短時間で再入室した場合の連続投稿を防ぐクールダウン（秒）
REJOIN_COOLDOWN_SEC = 5 * 60
# プロフィールチャンネル検索時のキャッシュ有効期間（秒）
SEARCH_CACHE_TTL_SEC = 10 * 60
# 各プロフィールチャンネルから遡る最大メッセージ数
HISTORY_SCAN_LIMIT = 200

GENDER_LABELS: dict[str, str] = {
    "male": "男性",
    "female": "女性",
    "other": "その他・非公開",
}

GENDER_COLORS: dict[str, discord.Color] = {
    "male": discord.Color.blue(),
    "female": discord.Color.from_rgb(235, 69, 158),
    "other": discord.Color.green(),
}


def _build_saved_profile_embed(member: discord.Member, data: dict) -> discord.Embed:
    gender_key = str(data.get("gender_key") or "other")
    gender_label = GENDER_LABELS.get(gender_key, "未設定")
    nickname = str(data.get("nickname") or member.display_name)
    color = GENDER_COLORS.get(gender_key, discord.Color.green())

    embed = discord.Embed(
        title=f"📋 {nickname} さんのプロフィール",
        color=color,
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="ユーザー", value=member.mention, inline=True)
    embed.add_field(name="呼び名", value=nickname, inline=True)
    embed.add_field(name="性別", value=gender_label, inline=True)

    age = str(data.get("age") or "").strip()
    active_time = str(data.get("active_time") or "").strip()
    hobbies = str(data.get("hobbies") or "").strip()
    bio = str(data.get("bio") or "").strip()
    jump_url = str(data.get("jump_url") or "").strip()

    if age:
        embed.add_field(name="年齢・年代", value=age, inline=True)
    if active_time:
        embed.add_field(name="主な活動時間帯", value=active_time, inline=True)
    if hobbies:
        embed.add_field(name="よく遊ぶゲーム・趣味", value=hobbies, inline=False)
    if bio:
        embed.add_field(name="ひとこと自己紹介", value=bio, inline=False)
    if jump_url:
        embed.add_field(name="元の投稿", value=f"[プロフィールを見る]({jump_url})", inline=False)
    return embed


def _embed_matches_member(embed: discord.Embed, member: discord.Member) -> bool:
    footer_text = (embed.footer.text or "") if embed.footer else ""
    if f"ID: {member.id}" in footer_text:
        return True
    mention_patterns = (f"<@{member.id}>", f"<@!{member.id}>")
    for field in embed.fields:
        val = field.value or ""
        if any(p in val for p in mention_patterns):
            return True
    desc = embed.description or ""
    if any(p in desc for p in mention_patterns):
        return True
    return False


def _register_panel_channel_ids(guild_id: int) -> list[int]:
    conf = get_guild_config(guild_id)
    panels = conf.get("register_panels", {})
    if not isinstance(panels, dict):
        return []
    ids: list[int] = []
    for panel in panels.values():
        if not isinstance(panel, dict):
            continue
        for key in ("profile_channel_id", "log_channel_id"):
            cid = panel.get(key)
            if cid and int(cid) not in ids:
                ids.append(int(cid))
        g_channels = panel.get("gender_channel_ids", {})
        if isinstance(g_channels, dict):
            for cid in g_channels.values():
                if cid and int(cid) not in ids:
                    ids.append(int(cid))
    return ids


class VcProfileCog(commands.Cog):
    """VC入室時にプロフィールをVC内チャット（インチャ）へ自動掲載するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._posted_cooldowns: dict[tuple[int, int, int], float] = {}
        self._search_cache: dict[tuple[int, int], tuple[float, discord.Embed | None]] = {}

    async def refresh_member(self, member: discord.Member) -> None:
        """プロフィール更新時に検索キャッシュをクリアする。"""
        self._search_cache.pop((member.guild.id, member.id), None)

    def _collect_channel_ids(self, guild_id: int) -> list[int]:
        ids = list(get_vc_profile_channels(guild_id))
        for cid in _register_panel_channel_ids(guild_id):
            if cid not in ids:
                ids.append(cid)
        return ids

    async def _find_profile_embed(
        self,
        guild: discord.Guild,
        member: discord.Member,
    ) -> discord.Embed | None:
        # 1. 仮メンバー登録で保存されたプロフィールを優先参照
        saved = get_member_profile(guild.id, member.id)
        if saved is not None:
            return _build_saved_profile_embed(member, saved)

        # 2. プロフィールチャンネルの過去投稿を検索（キャッシュ付き）
        cache_key = (guild.id, member.id)
        now = time.monotonic()
        cached = self._search_cache.get(cache_key)
        if cached is not None and cached[0] > now:
            return cached[1].copy() if cached[1] is not None else None

        channel_ids = self._collect_channel_ids(guild.id)
        found_embed: discord.Embed | None = None

        for cid in channel_ids:
            ch = guild.get_channel(cid)
            if not isinstance(ch, (discord.TextChannel, discord.Thread)):
                continue
            try:
                async for msg in ch.history(limit=HISTORY_SCAN_LIMIT):
                    for emb in msg.embeds:
                        if _embed_matches_member(emb, member):
                            copied = emb.copy()
                            copied.add_field(
                                name="元の投稿",
                                value=f"[プロフィールを見る]({msg.jump_url})",
                                inline=False,
                            )
                            found_embed = copied
                            break
                    if found_embed is not None:
                        break

                    if msg.author.id == member.id and not msg.author.bot:
                        text = (msg.content or "").strip()
                        if text or msg.attachments:
                            desc = text[:1800] + ("…" if len(text) > 1800 else "")
                            emb = discord.Embed(
                                title=f"📋 {member.display_name} さんのプロフィール",
                                description=desc or "（添付画像あり）",
                                color=discord.Color.blurple(),
                            )
                            emb.set_thumbnail(url=member.display_avatar.url)
                            for att in msg.attachments:
                                if (att.content_type or "").startswith("image/"):
                                    emb.set_image(url=att.url)
                                    break
                            emb.add_field(
                                name="元の投稿",
                                value=f"[{ch.name} で見る]({msg.jump_url})",
                                inline=False,
                            )
                            found_embed = emb
                            break
            except (discord.Forbidden, discord.HTTPException):
                continue

            if found_embed is not None:
                break

        self._search_cache[cache_key] = (now + SEARCH_CACHE_TTL_SEC, found_embed)
        return found_embed.copy() if found_embed is not None else None

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot:
            return
        if after.channel is None:
            return
        if before.channel is not None and before.channel.id == after.channel.id:
            return
        if not isinstance(after.channel, (discord.VoiceChannel, discord.StageChannel)):
            return

        guild = member.guild
        # 参照先チャンネルも保存プロフィールも無い場合は何もしない
        if not get_vc_profile_channels(guild.id) and get_member_profile(guild.id, member.id) is None:
            return

        cd_key = (guild.id, after.channel.id, member.id)
        now = time.monotonic()
        if now - self._posted_cooldowns.get(cd_key, 0.0) < REJOIN_COOLDOWN_SEC:
            return

        embed = await self._find_profile_embed(guild, member)
        if embed is None:
            return

        try:
            await after.channel.send(
                content=f"🔊 **{member.display_name}** さんが入室しました！",
                embed=embed,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            self._posted_cooldowns[cd_key] = now
        except (discord.Forbidden, discord.HTTPException):
            logger.warning(
                "VCインチャへプロフィールを送れませんでした: guild=%s channel=%s user=%s",
                guild.id,
                after.channel.id,
                member.id,
            )

    @app_commands.command(
        name="vc_profile_set",
        description="VC入室時にプロフィールを探すテキストチャンネルを最大4つ設定します",
    )
    @app_commands.describe(
        channel1="プロフィールを探すチャンネル 1（例: #男性プロフィール）",
        channel2="プロフィールを探すチャンネル 2（任意・例: #女性プロフィール）",
        channel3="プロフィールを探すチャンネル 3（任意）",
        channel4="プロフィールを探すチャンネル 4（任意）",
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
        channels = [ch for ch in (channel1, channel2, channel3, channel4) if ch is not None]
        channel_ids = list(dict.fromkeys(ch.id for ch in channels))[:4]
        save_vc_profile_channels(interaction.guild.id, channel_ids)
        self._search_cache.clear()

        mentions = " / ".join(f"<#{cid}>" for cid in channel_ids)
        await interaction.response.send_message(
            f"✅ VC入室時のプロフィール参照チャンネルを設定しました: {mentions}",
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
        configured = get_vc_profile_channels(interaction.guild.id)
        if not configured:
            await interaction.response.send_message(
                "VCプロフィールの参照チャンネルは未設定です（仮メンバー登録済みの保存データのみ参照されます）。",
                ephemeral=True,
            )
            return
        mentions = " / ".join(f"<#{cid}>" for cid in configured)
        await interaction.response.send_message(
            f"📋 現在のVCプロフィール参照チャンネル: {mentions}",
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
        clear_vc_profile_channels(interaction.guild.id)
        self._search_cache.clear()
        await interaction.response.send_message(
            "🔕 指定テキストチャンネルからのVCプロフィール参照をオフにしました。",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(VcProfileCog(bot))
