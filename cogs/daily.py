"""デイリーログインボーナス＆おみくじ Cog（マイルームコイン・ペットエサ・マイクラ素材連動）。"""

from __future__ import annotations

import datetime
import random
import sqlite3
import threading
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from utils.minecraft import MC_MATERIALS, MinecraftStore
from utils.myroom import RoomStore
from utils.pets import PetStore

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DAILY_DB = DATA_DIR / "daily.db"
JST = datetime.timezone(datetime.timedelta(hours=9))

FORTUNES: tuple[dict[str, object], ...] = (
    {
        "rank": "大吉",
        "emoji": "🌟",
        "weight": 14,
        "coins": 160,
        "food": 3,
        "ore": "diamond",
        "ore_qty": 1,
        "color": 0xFFD700,
        "msg": "最高の一日！レア鉱石もペットの笑顔もあなたのもとへ！",
    },
    {
        "rank": "中吉",
        "emoji": "✨",
        "weight": 26,
        "coins": 110,
        "food": 2,
        "ore": "gold",
        "ore_qty": 2,
        "color": 0xF5A623,
        "msg": "いい流れが来ています。VCやミニゲームでツキを活かそう！",
    },
    {
        "rank": "小吉",
        "emoji": "🍀",
        "weight": 28,
        "coins": 80,
        "food": 2,
        "ore": "iron",
        "ore_qty": 2,
        "color": 0x56B870,
        "msg": "穏やかで良い日。コツコツ積み上げると嬉しいことがありそう。",
    },
    {
        "rank": "吉",
        "emoji": "🎋",
        "weight": 18,
        "coins": 65,
        "food": 1,
        "ore": "coal",
        "ore_qty": 3,
        "color": 0x5FA8D3,
        "msg": "いつもの日常に小さなラッキーが隠れています。",
    },
    {
        "rank": "末吉",
        "emoji": "🌙",
        "weight": 10,
        "coins": 50,
        "food": 1,
        "ore": "cobble",
        "ore_qty": 4,
        "color": 0x8C9EFF,
        "msg": "後半から運気上昇！焦らずマイペースに過ごそう。",
    },
    {
        "rank": "凶",
        "emoji": "⚡",
        "weight": 4,
        "coins": 40,
        "food": 1,
        "ore": "wood",
        "ore_qty": 4,
        "color": 0x9E9E9E,
        "msg": "これ以上は下がらない！むしろ厄落とし完了のお守り付き！",
    },
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_claims (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    last_date TEXT NOT NULL,
    streak INTEGER NOT NULL DEFAULT 1,
    total_claims INTEGER NOT NULL DEFAULT 1,
    best_streak INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (guild_id, user_id)
);
"""


class DailyStore:
    def __init__(self, path: Path = DAILY_DB) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def claim(self, guild_id: int, user_id: int, today: datetime.date | None = None) -> tuple[bool, int, int, int]:
        """(claimed_now, streak, total_claims, best_streak) を返す。"""
        now_date = today or datetime.datetime.now(JST).date()
        today_str = now_date.isoformat()
        yesterday_str = (now_date - datetime.timedelta(days=1)).isoformat()

        with self._lock:
            row = self._conn.execute(
                "SELECT last_date, streak, total_claims, best_streak FROM daily_claims WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is not None and str(row[0]) == today_str:
                return False, int(row[1]), int(row[2]), int(row[3])
            if row is None:
                streak, total, best = 1, 1, 1
            else:
                streak = int(row[1]) + 1 if str(row[0]) == yesterday_str else 1
                total = int(row[2]) + 1
                best = max(int(row[3]), streak)
            self._conn.execute(
                """
                INSERT INTO daily_claims (guild_id, user_id, last_date, streak, total_claims, best_streak)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    last_date = excluded.last_date,
                    streak = excluded.streak,
                    total_claims = excluded.total_claims,
                    best_streak = excluded.best_streak
                """,
                (guild_id, user_id, today_str, streak, total, best),
            )
            self._conn.commit()
        return True, streak, total, best

    def get_stats(self, guild_id: int, user_id: int) -> tuple[int, int, int]:
        """(streak, total_claims, best_streak)"""
        with self._lock:
            row = self._conn.execute(
                "SELECT streak, total_claims, best_streak FROM daily_claims WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        if row is None:
            return 0, 0, 0
        return int(row[0]), int(row[1]), int(row[2])


class DailyCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = DailyStore()
        self._fallback_room: RoomStore | None = None
        self._fallback_pet: PetStore | None = None
        self._fallback_mc: MinecraftStore | None = None

    def _room_store(self) -> RoomStore:
        cog = self.bot.get_cog("MyRoomCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_room is None:
            self._fallback_room = RoomStore()
        return self._fallback_room

    def _pet_store(self) -> PetStore:
        cog = self.bot.get_cog("PetCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_pet is None:
            self._fallback_pet = PetStore()
        return self._fallback_pet

    def _mc_store(self) -> MinecraftStore:
        cog = self.bot.get_cog("MinecraftCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_mc is None:
            self._fallback_mc = MinecraftStore()
        return self._fallback_mc

    async def cog_unload(self) -> None:
        self.store.close()
        if self._fallback_room is not None:
            self._fallback_room.close()
        if self._fallback_pet is not None:
            self._fallback_pet.close()
        if self._fallback_mc is not None:
            self._fallback_mc.close()

    @app_commands.command(name="daily", description="1日1回のおみくじ＆連続ログインボーナスを受け取ります")
    @app_commands.guild_only()
    async def daily(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        ok, streak, total, best = self.store.claim(gid, uid)
        if not ok:
            await interaction.response.send_message(
                f"🎁 本日のデイリー＆おみくじは受取済みです！（現在 **{streak}日連続** / 累計 {total}回・最高 {best}日連続）\n明日 0:00（日本時間）以降にまた引けます！",
                ephemeral=True,
            )
            return

        fortune = random.choices(FORTUNES, weights=[int(f["weight"]) for f in FORTUNES], k=1)[0]
        streak_bonus = min(150, (streak - 1) * 15)
        milestone_bonus = 200 if streak % 7 == 0 else 0
        total_coins_gain = int(fortune["coins"]) + streak_bonus + milestone_bonus
        balance = self._room_store().add_coins(gid, uid, total_coins_gain)

        ore_key = str(fortune["ore"])
        ore_qty = int(fortune["ore_qty"]) + (1 if streak % 7 == 0 else 0)
        self._mc_store().add_material(gid, uid, ore_key, ore_qty)
        ore_info = MC_MATERIALS.get(ore_key, {"emoji": "📦", "name": ore_key})

        food_gain = int(fortune["food"]) + (2 if streak % 7 == 0 else 0)
        pstore = self._pet_store()
        pet = pstore.get(gid, uid)
        if pet is not None:
            pstore.apply_adventure_result(gid, uid, xp_gain=1, food_gain=food_gain)
            pet_note = f"🍖 ペットのエサ **+{food_gain}** & 成長 +1（{pet.name}）"
        else:
            pet_note = "🐾 `/pet adopt` でペットを迎えると毎日エサも貰えます！"

        lines = [
            f"**{fortune['emoji']} 今日の運勢：【{fortune['rank']}】**",
            f"*{fortune['msg']}*",
            "",
            f"🪙 マイルームコイン **+{total_coins_gain}**（基本 {fortune['coins']} ＋ 連続ボーナス {streak_bonus}"
            + (f" ＋ 7日達成記念 {milestone_bonus}" if milestone_bonus else "")
            + f" → 所持 **{balance}**）",
            f"{ore_info['emoji']} マイクラ素材: **{ore_info['name']} ×{ore_qty}**",
            pet_note,
        ]
        if streak % 7 == 0:
            lines.append("")
            lines.append(f"🎉 **{streak}日連続ログイン達成ボーナス発動！** 豪華報酬をゲットしました！")

        embed = discord.Embed(
            title=f"🎁 デイリーおみくじ — {interaction.user.display_name}",
            description="\n".join(lines),
            color=int(fortune["color"]),
        )
        embed.set_footer(text=f"連続ログイン: {streak}日目 | 累計: {total}回 | 最高記録: {best}日連続")
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(DailyCog(bot))
