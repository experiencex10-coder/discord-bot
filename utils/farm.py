"""農園・牧場スローライフ（種まき・水やり・収穫・ペット料理クラフト）。"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FARM_DB = DATA_DIR / "farm.db"
PLOT_COUNT = 4


@dataclass(frozen=True)
class CropDef:
    key: str
    name: str
    emoji: str
    grow_sec: int
    sell_coins: int
    pet_xp: int
    rarity: str


CROPS: dict[str, CropDef] = {
    "strawberry": CropDef("strawberry", "あまおう苺", "🍓", 600, 45, 2, "N"),
    "carrot": CropDef("carrot", "黄金にんじん", "🥕", 900, 65, 3, "N"),
    "melon": CropDef("melon", "クラウンメロン", "🍈", 1800, 130, 4, "R"),
    "pumpkin": CropDef("pumpkin", "魔法のかぼちゃ", "🎃", 2400, 175, 5, "R"),
    "sakura_herb": CropDef("sakura_herb", "桜もち草", "🌸", 3600, 260, 7, "SR"),
    "star_berry": CropDef("star_berry", "星屑ベリー", "🌟", 5400, 420, 10, "SSR"),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS farm_plots (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    crop_key TEXT NOT NULL,
    planted_at REAL NOT NULL,
    ready_at REAL NOT NULL,
    watered INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, slot)
);
CREATE TABLE IF NOT EXISTS farm_stats (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    harvests INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS farm_bag (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    crop_key TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, crop_key)
);
"""


@dataclass(frozen=True)
class PlotState:
    slot: int
    crop_key: str
    planted_at: float
    ready_at: float
    watered: bool


class FarmStore:
    def __init__(self, path: Path = FARM_DB) -> None:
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

    def get_plots(self, guild_id: int, user_id: int) -> dict[int, PlotState]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT slot, crop_key, planted_at, ready_at, watered FROM farm_plots WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchall()
        return {
            int(s): PlotState(int(s), str(k), float(p), float(r), bool(w))
            for s, k, p, r, w in rows
            if str(k) in CROPS
        }

    def plant(self, guild_id: int, user_id: int, crop_key: str) -> tuple[bool, str]:
        crop = CROPS.get(crop_key)
        if crop is None:
            return False, "その種はありません。"
        plots = self.get_plots(guild_id, user_id)
        empty = next((i for i in range(1, PLOT_COUNT + 1) if i not in plots), None)
        if empty is None:
            return False, "すべての畑区画（4区画）が埋まっています。収穫してから植えてください！"
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO farm_plots (guild_id, user_id, slot, crop_key, planted_at, ready_at, watered) VALUES (?, ?, ?, ?, ?, ?, 0)",
                (guild_id, user_id, empty, crop.key, now, now + crop.grow_sec),
            )
            self._conn.commit()
        mins = crop.grow_sec // 60
        return True, f"🌱 区画{empty} に {crop.emoji} **{crop.name}** の種をまきました！（収穫まで約 {mins}分）"

    def water_all(self, guild_id: int, user_id: int) -> tuple[int, str]:
        """未水やりの畑すべてに水やりし、残り成長時間を40%短縮する。"""
        plots = self.get_plots(guild_id, user_id)
        now = time.time()
        count = 0
        with self._lock:
            for p in plots.values():
                if not p.watered and p.ready_at > now:
                    remain = p.ready_at - now
                    new_ready = now + remain * 0.6
                    self._conn.execute(
                        "UPDATE farm_plots SET ready_at = ?, watered = 1 WHERE guild_id = ? AND user_id = ? AND slot = ?",
                        (new_ready, guild_id, user_id, p.slot),
                    )
                    count += 1
            self._conn.commit()
        if count == 0:
            return 0, "水やりできる畑がありません（すでに水やり済み、または収穫可能です）。"
        return count, f"💧 **{count}区画** に水やりをしました！成長時間が **40%短縮** ＆豊作率UP！"

    def harvest_ready(self, guild_id: int, user_id: int) -> list[tuple[CropDef, int]]:
        plots = self.get_plots(guild_id, user_id)
        now = time.time()
        harvested: list[tuple[CropDef, int]] = []
        with self._lock:
            for p in plots.values():
                if p.ready_at <= now:
                    crop = CROPS[p.crop_key]
                    qty = 2 if (p.watered and random.random() < 0.45) else 1
                    harvested.append((crop, qty))
                    self._conn.execute(
                        "DELETE FROM farm_plots WHERE guild_id = ? AND user_id = ? AND slot = ?",
                        (guild_id, user_id, p.slot),
                    )
                    self._conn.execute(
                        """
                        INSERT INTO farm_bag (guild_id, user_id, crop_key, quantity) VALUES (?, ?, ?, ?)
                        ON CONFLICT(guild_id, user_id, crop_key) DO UPDATE SET quantity = farm_bag.quantity + excluded.quantity
                        """,
                        (guild_id, user_id, crop.key, qty),
                    )
            if harvested:
                self._conn.execute(
                    """
                    INSERT INTO farm_stats (guild_id, user_id, harvests) VALUES (?, ?, ?)
                    ON CONFLICT(guild_id, user_id) DO UPDATE SET harvests = farm_stats.harvests + excluded.harvests
                    """,
                    (guild_id, user_id, len(harvested)),
                )
            self._conn.commit()
        return harvested

    def get_bag(self, guild_id: int, user_id: int) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT crop_key, quantity FROM farm_bag WHERE guild_id = ? AND user_id = ? AND quantity > 0",
                (guild_id, user_id),
            ).fetchall()
        return {str(k): int(q) for k, q in rows if str(k) in CROPS}

    def clear_bag(self, guild_id: int, user_id: int) -> dict[str, int]:
        bag = self.get_bag(guild_id, user_id)
        if not bag:
            return {}
        with self._lock:
            self._conn.execute("DELETE FROM farm_bag WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
            self._conn.commit()
        return bag

    def get_harvest_count(self, guild_id: int, user_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT harvests FROM farm_stats WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        return int(row[0]) if row else 0
