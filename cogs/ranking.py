"""チャット発言とVC参加時間で別々に伸びるランク。"""

from __future__ import annotations

import asyncio
import io
import logging
import random
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.interactions import defer_safely
from utils.ranks import (
    CHAT_COOLDOWN_SEC,
    CHAT_XP_MAX,
    CHAT_XP_MIN,
    MIN_MESSAGE_CHARS,
    MIN_VC_HUMANS,
    VC_XP_PER_MINUTE,
    RankStore,
    letter_rank,
    level_from_xp,
    progress_in_level,
    total_level,
)
from utils.rank_card import PIL_AVAILABLE, RankCardSpec, render_rank_card

logger = logging.getLogger(__name__)

_COUNTABLE_TYPES = frozenset(
    {
        discord.MessageType.default,
        discord.MessageType.reply,
    }
)


class RankingCog(commands.Cog):
    """チャットランクとVCランクを管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = RankStore()
        self._cooldowns: dict[tuple[int, int], float] = {}

    async def cog_load(self) -> None:
        self.vc_xp_loop.start()

    async def cog_unload(self) -> None:
        self.vc_xp_loop.cancel()
        self.store.close()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or message.webhook_id:
            return
        if message.type not in _COUNTABLE_TYPES:
            return

        text = (message.content or "").strip()
        has_media = bool(message.attachments or message.stickers)
        # 本文が読めるときだけ短文を弾く。INTENT がオフで本文が空の場合はクールダウン付きで数える。
        if text and len(text) < MIN_MESSAGE_CHARS and not has_media:
            return

        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        last = self._cooldowns.get(key, 0.0)
        if now - last < CHAT_COOLDOWN_SEC:
            return
        self._cooldowns[key] = now

        amount = random.randint(CHAT_XP_MIN, CHAT_XP_MAX)
        self.store.add_xp(message.guild.id, message.author.id, "chat", amount)

    def _voice_rooms(self, guild: discord.Guild) -> dict[int, list[discord.Member]]:
        """作成した一時VCも含め、今ボイスにいるメンバーを部屋ごとに集める。"""
        rooms: dict[int, list[discord.Member]] = {}

        def add(member: discord.Member) -> None:
            voice = member.voice
            if member.bot or voice is None or voice.channel is None:
                return
            if not isinstance(voice.channel, (discord.VoiceChannel, discord.StageChannel)):
                return
            bucket = rooms.setdefault(voice.channel.id, [])
            if all(existing.id != member.id for existing in bucket):
                bucket.append(member)

        for member in guild.members:
            add(member)
        for channel in [*guild.voice_channels, *guild.stage_channels]:
            for member in channel.members:
                add(member)
        return rooms

    @tasks.loop(seconds=60)
    async def vc_xp_loop(self) -> None:
        present: dict[tuple[int, int], tuple[discord.Guild, discord.Member]] = {}

        for guild in self.bot.guilds:
            for members in self._voice_rooms(guild).values():
                # 一人だけの部屋では、作成したVCでも経験値を付けない
                if len(members) < MIN_VC_HUMANS:
                    continue
                for member in members:
                    voice = member.voice
                    if voice is None or voice.afk or voice.self_deaf:
                        continue
                    present[(guild.id, member.id)] = (guild, member)

        if not present:
            return

        self.store.add_vc_batch(list(present))

    @vc_xp_loop.before_loop
    async def before_vc_xp_loop(self) -> None:
        await self.bot.wait_until_ready()

    @app_commands.command(name="rank", description="チャットランクとVCランクを表示します")
    @app_commands.describe(member="表示するメンバー（省略時は自分）")
    @app_commands.guild_only()
    async def rank(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ) -> None:
        assert interaction.guild is not None
        target = member or interaction.user
        if not isinstance(target, discord.Member):
            target = interaction.guild.get_member(target.id) or target
        if getattr(target, "bot", False):
            await interaction.response.send_message("Botにランクはありません。", ephemeral=True)
            return

        if not await defer_safely(interaction):
            if interaction.channel is not None:
                await interaction.channel.send("ランクカードを出せませんでした。もう一度 `/rank` を実行してください。")
            return
        stats = self.store.get_profile(interaction.guild.id, target.id)
        if not PIL_AVAILABLE:
            chat_lv, chat_into, chat_need = progress_in_level(stats.chat_xp)
            vc_lv, vc_into, vc_need = progress_in_level(stats.vc_xp)
            overall = total_level(chat_lv, vc_lv)
            embed = discord.Embed(
                title=f"🏆 {target.display_name} のランク（{letter_rank(overall)} RANK）",
                color=0xD4AF37,
            )
            embed.set_thumbnail(url=target.display_avatar.url)
            chat_prog = "MAX" if chat_need <= 0 else f"{chat_into:,} / {chat_need:,} XP"
            vc_prog = "MAX" if vc_need <= 0 else f"{vc_into:,} / {vc_need:,} XP"
            embed.add_field(
                name=f"💬 テキストランク ({letter_rank(chat_lv)})",
                value=f"Lv.{chat_lv}（{chat_prog}）\nメッセージ数: {stats.message_count:,}",
                inline=False,
            )
            embed.add_field(
                name=f"🎙️ VCランク ({letter_rank(vc_lv)})",
                value=f"Lv.{vc_lv}（{vc_prog}）\n通話時間: {stats.vc_minutes:,}分",
                inline=False,
            )
            await interaction.followup.send(embed=embed)
            return

        try:
            avatar = await target.display_avatar.replace(size=256, format="png").read()
        except discord.HTTPException:
            avatar = None

        try:
            png = await asyncio.to_thread(
                render_rank_card,
                RankCardSpec(
                    username=target.display_name,
                    guild_name=interaction.guild.name,
                    avatar=avatar,
                    chat_xp=stats.chat_xp,
                    vc_xp=stats.vc_xp,
                    message_count=stats.message_count,
                    vc_minutes=stats.vc_minutes,
                ),
            )
        except Exception:
            logger.exception("ランクカードの生成に失敗しました")
            await interaction.followup.send(
                "ランクカードを作れませんでした。", ephemeral=True
            )
            return

        await interaction.followup.send(
            file=discord.File(io.BytesIO(png), filename="rank-card.png")
        )

    @app_commands.command(name="rank_top", description="チャットまたはVCの上位10人を表示します")
    @app_commands.describe(kind="表示するランキング")
    @app_commands.choices(
        kind=[
            app_commands.Choice(name="チャット", value="chat"),
            app_commands.Choice(name="VC", value="vc"),
        ]
    )
    @app_commands.guild_only()
    async def rank_top(
        self,
        interaction: discord.Interaction,
        kind: app_commands.Choice[str],
    ) -> None:
        assert interaction.guild is not None
        label = "チャット" if kind.value == "chat" else "VC"
        ranked = self.store.top(interaction.guild.id, kind.value, 10)

        embed = discord.Embed(
            title=f"🏆 {label}ランキング",
            color=0xF1C40F if kind.value == "chat" else 0x9B59B6,
        )
        if not ranked:
            embed.description = "まだ記録がありません。"
        else:
            lines = []
            medals = {1: "🥇", 2: "🥈", 3: "🥉"}
            for index, (uid, xp) in enumerate(ranked, start=1):
                level, _into, _need = progress_in_level(xp)
                person = interaction.guild.get_member(uid)
                name = person.display_name if person else f"退出済み ({uid})"
                mark = medals.get(index, f"`{index}.`")
                lines.append(f"{mark} **{name}**　Lv.{level}（{xp:,} XP）")
            embed.description = "\n".join(lines)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RankingCog(bot))
