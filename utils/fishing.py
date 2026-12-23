"""釣り＆図鑑ゲーム（エリア・魚24種・サイズ記録・ペットおやつ＆コイン連動）。"""

from __future__ import annotations

import random
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FISHING_DB = DATA_DIR / "fishing.db"

FISH_AREAS: dict[str, dict[str, object]] = {
    "pond": {"name": "せせらぎの池", "emoji": "🏞️", "desc": "初心者向け。のどかな川魚が集まる"},
    "sea": {"name": "碧の海", "emoji": "🌊", "desc": "定番の海の幸や大型魚が狙える"},
    "deep": {"name": "深海トレンチ", "emoji": "🌑", "desc": "神秘的な深海魚や超大型レア魚が潜む"},
    "star_lake": {"name": "星空の湖", "emoji": "🌌", "desc": "幻想的な光る魚・幻の魚が眠る秘境"},
}


@dataclass(frozen=True)
class FishSpec:
    key: str
    name: str
    emoji: str
    area: str
    rarity: str  # N / R / SR / SSR / 幻
    min_cm: int
    max_cm: int
    base_coins: int
    pet_xp: int
    weight: int


FISH_LIST: tuple[FishSpec, ...] = (
    # 池
    FishSpec("funa", "フナ", "🐟", "pond", "N", 12, 32, 18, 1, 35),
    FishSpec("yamame", "ヤマメ", "🐟", "pond", "N", 18, 38, 24, 1, 30),
    FishSpec("koi", "錦鯉", "🎏", "pond", "R", 35, 85, 55, 2, 20),
    FishSpec("namazu", "大ナマズ", "🐡", "pond", "SR", 60, 140, 110, 3, 10),
    FishSpec("golden_koi", "黄金の錦鯉", "✨", "pond", "SSR", 75, 130, 260, 5, 4),
    FishSpec("river_lord", "せせらぎの主", "🐉", "pond", "幻", 150, 240, 520, 8, 1),
    # 海
    FishSpec("aji", "マアジ", "🐟", "sea", "N", 15, 35, 22, 1, 34),
    FishSpec("tai", "マダイ", "🐠", "sea", "R", 35, 85, 60, 2, 26),
    FishSpec("ika", "アオリイカ", "🦑", "sea", "R", 25, 65, 52, 2, 22),
    FishSpec("maguro", "本マグロ", "🐟", "sea", "SR", 130, 280, 145, 3, 12),
    FishSpec("kajiki", "バショウカジキ", "🗡️", "sea", "SSR", 180, 340, 300, 5, 5),
    FishSpec("sea_leviathan", "蒼海のリヴァイアサン幼魚", "🐋", "sea", "幻", 350, 520, 620, 9, 1),
    # 深海
    FishSpec("ankou", "チョウチンアンコウ", "🐡", "deep", "N", 25, 65, 35, 1, 32),
    FishSpec("mendako", "メンダコ", "🐙", "deep", "R", 15, 35, 72, 2, 26),
    FishSpec("ryugunotsukai", "リュウグウノツカイ", "🐉", "deep", "SR", 260, 580, 175, 4, 15),
    FishSpec("daiouika", "ダイオウイカ", "🦑", "deep", "SSR", 400, 850, 350, 6, 6),
    FishSpec("coelacanth", "シーラカンス", "🐟", "deep", "SSR", 120, 200, 380, 6, 4),
    FishSpec("abyss_whale", "深淵の星鯨", "🌌", "deep", "幻", 600, 999, 750, 10, 1),
    # 星空の湖
    FishSpec("star_guppy", "星屑グッピー", "✨", "star_lake", "N", 8, 22, 32, 1, 32),
    FishSpec("moon_jelly", "月光クラゲ", "🪼", "star_lake", "R", 20, 55, 78, 2, 26),
    FishSpec("aurora_trout", "オーロラトラウト", "🌈", "star_lake", "SR", 45, 110, 165, 4, 18),
    FishSpec("crystal_carp", "クリスタルカープ", "💎", "star_lake", "SSR", 70, 150, 360, 6, 7),
    FishSpec("nebula_ray", "星雲エイ", "🌠", "star_lake", "SSR", 140, 260, 410, 7, 4),
    FishSpec("celestial_dragonfish", "天界龍魚・ルミナス", "👑", "star_lake", "幻", 280, 450, 880, 12, 1),
)

FISH_BY_KEY: dict[str, FishSpec] = {f.key: f for f in FISH_LIST}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS fish_dex (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    fish_key TEXT NOT NULL,
    caught_count INTEGER NOT NULL DEFAULT 0,
    max_cm REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, fish_key)
);
CREATE TABLE IF NOT EXISTS fish_records (
    guild_id INTEGER NOT NULL,
    fish_key TEXT NOT NULL,
    holder_id INTEGER NOT NULL,
    max_cm REAL NOT NULL,
    PRIMARY KEY (guild_id, fish_key)
);
"""


@dataclass(frozen=True)
class CatchResult:
    fish: FishSpec
    size_cm: float
    coins: int
    is_new_dex: bool
    is_personal_best: bool
    is_server_record: bool


class FishingStore:
    def __init__(self, path: Path = FISHING_DB) -> None:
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

    def roll_and_record(self, guild_id: int, user_id: int, area: str, *, pet_level: int = 0) -> CatchResult:
        pool = [f for f in FISH_LIST if f.area == area] or [f for f in FISH_LIST if f.area == "pond"]
        rarity_boost = min(0.6, pet_level * 0.01)
        weights = [
            f.weight * (1.0 + rarity_boost * (2.0 if f.rarity in ("SSR", "幻") else (0.8 if f.rarity == "SR" else 0.0)))
            for f in pool
        ]
        fish = random.choices(pool, weights=weights, k=1)[0]
        # サイズ（正規分布寄りで大物がたまに出る）
        ratio = min(1.0, max(0.0, random.betavariate(2.2, 2.2)))
        size_cm = round(fish.min_cm + (fish.max_cm - fish.min_cm) * ratio, 1)
        size_bonus = 1.0 + (ratio * 0.5)
        coins = max(10, int(round(fish.base_coins * size_bonus)))

        with self._lock:
            row = self._conn.execute(
                "SELECT caught_count, max_cm FROM fish_dex WHERE guild_id = ? AND user_id = ? AND fish_key = ?",
                (guild_id, user_id, fish.key),
            ).fetchone()
            is_new = row is None
            prev_max = float(row[1]) if row else 0.0
            is_pb = size_cm > prev_max
            new_max = max(prev_max, size_cm)
            self._conn.execute(
                """
                INSERT INTO fish_dex (guild_id, user_id, fish_key, caught_count, max_cm)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(guild_id, user_id, fish_key) DO UPDATE SET
                    caught_count = fish_dex.caught_count + 1,
                    max_cm = MAX(fish_dex.max_cm, excluded.max_cm)
                """,
                (guild_id, user_id, fish.key, new_max),
            )

            srow = self._conn.execute(
                "SELECT holder_id, max_cm FROM fish_records WHERE guild_id = ? AND fish_key = ?",
                (guild_id, fish.key),
            ).fetchone()
            is_sr = srow is None or size_cm > float(srow[1])
            if is_sr:
                self._conn.execute(
                    """
                    INSERT INTO fish_records (guild_id, fish_key, holder_id, max_cm)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(guild_id, fish_key) DO UPDATE SET
                        holder_id = excluded.holder_id,
                        max_cm = excluded.max_cm
                    """,
                    (guild_id, fish.key, user_id, size_cm),
                )
            self._conn.commit()

        return CatchResult(
            fish=fish,
            size_cm=size_cm,
            coins=coins,
            is_new_dex=is_new,
            is_personal_best=is_pb,
            is_server_record=is_sr,
        )

    def get_dex(self, guild_id: int, user_id: int) -> dict[str, tuple[int, float]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT fish_key, caught_count, max_cm FROM fish_dex WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchall()
        return {str(k): (int(c), float(m)) for k, c, m in rows}

    def get_server_records(self, guild_id: int, limit: int = 12) -> list[tuple[str, int, float]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT fish_key, holder_id, max_cm FROM fish_records WHERE guild_id = ? ORDER BY max_cm DESC LIMIT ?",
                (guild_id, limit),
            ).fetchall()
        return [(str(k), int(h), float(m)) for k, h, m in rows]

    def get_achieve_stats(self, guild_id: int, user_id: int) -> tuple[int, bool]:
        """(累計釣果数, SSRまたは幻を釣ったことがあるか)"""
        dex = self.get_dex(guild_id, user_id)
        total = sum(c for c, _ in dex.values())
        has_rare = any(
            FISH_BY_KEY[k].rarity in ("SSR", "幻")
            for k in dex
            if k in FISH_BY_KEY
        )
        return total, has_rare
