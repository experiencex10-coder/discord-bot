"""マイルーム、家具、コインの保存。

コインはVC接続で貯まる。記録は SQLite に即時コミットする。
"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ROOM_DB = DATA_DIR / "myrooms.db"

COINS_PER_MINUTE = 5
ROOM_XP_PER_MINUTE = 1
NAME_MAX = 20
GACHA_COST = 150
GACHA_COST_10 = 1350
GACHA_RATES = (
    ("N", 70),
    ("R", 22),
    ("SR", 7),
    ("SSR", 1),
)

THEMES = {
    "natural": "ナチュラル",
    "pink": "ピンク",
    "night": "ナイト",
    "wood": "ウッド",
}

THEME_LOOKS = {
    "natural": ("cream", "wood"),
    "pink": ("floral", "carpet"),
    "night": ("nightsky", "nighttile"),
    "wood": ("woodpanel", "lightwood"),
}

WALLPAPERS = {
    "cream": {"name": "クリーム", "luxury": False},
    "stripe": {"name": "ストライプ", "luxury": False},
    "floral": {"name": "花柄", "luxury": False},
    "nightsky": {"name": "夜空", "luxury": False},
    "woodpanel": {"name": "木目", "luxury": False},
    "mint": {"name": "ミント", "luxury": False},
    "sakura": {"name": "桜", "luxury": False},
    "damask": {"name": "ダマスク", "luxury": True},
    "hangar": {"name": "リスダム格納庫（ハンガー）", "luxury": True},
}

FLOORS = {
    "wood": {"name": "木の床", "luxury": False},
    "lightwood": {"name": "明るい木", "luxury": False},
    "carpet": {"name": "カーペット", "luxury": False},
    "tatami": {"name": "畳", "luxury": False},
    "nighttile": {"name": "夜のタイル", "luxury": False},
    "marble": {"name": "大理石", "luxury": True},
    "parquet": {"name": "寄木", "luxury": True},
    "steel_deck": {"name": "格納庫スチール床", "luxury": True},
}

CATEGORIES = {
    "bed": "ベッド",
    "sofa": "ソファ",
    "table": "机",
    "storage": "収納",
    "decor": "装飾",
    "light": "照明",
    "tech": "家電",
    "pet": "ペット用品",
    "luxury": "高級家具",
}

VISIBILITY = {
    "public": "全員に公開",
    "pair": "ペアのみ",
    "invite": "招待した人のみ",
    "private": "非公開",
}

SLOTS = (
    "左奥",
    "中央奥",
    "右奥",
    "窓辺",
    "左中",
    "右中",
    "左手前",
    "中央",
    "右手前",
    "左壁",
    "右壁",
    "入口",
)

SLOT_XY = {
    "左奥": (26.0, 50.0),
    "中央奥": (50.0, 47.0),
    "右奥": (74.0, 50.0),
    "窓辺": (50.0, 40.0),
    "左中": (30.0, 60.0),
    "右中": (70.0, 60.0),
    "左手前": (24.0, 76.0),
    "中央": (50.0, 70.0),
    "右手前": (76.0, 76.0),
    "左壁": (16.0, 62.0),
    "右壁": (84.0, 62.0),
    "入口": (50.0, 84.0),
}

ITEMS: dict[str, dict[str, str | int]] = {
    "bed": {"name": "ベッド", "price": 500, "rarity": "R", "category": "bed", "kind": "bed"},
    "canopy": {"name": "天蓋ベッド", "price": 1100, "rarity": "SR", "category": "luxury", "kind": "bed"},
    "sofa": {"name": "ソファ", "price": 300, "rarity": "N", "category": "sofa", "kind": "sofa"},
    "loveseat": {"name": "ラブソファ", "price": 350, "rarity": "R", "category": "sofa", "kind": "sofa"},
    "velvet": {"name": "ベルベットソファ", "price": 1200, "rarity": "SR", "category": "luxury", "kind": "sofa"},
    "table": {"name": "テーブル", "price": 200, "rarity": "N", "category": "table", "kind": "table"},
    # リスダム格納庫・模型家具
    "gunpla_shelf": {"name": "リスダム模型展示棚", "price": 950, "rarity": "SR", "category": "storage", "kind": "shelf"},
    "cockpit_chair": {"name": "コクピットチェア", "price": 1200, "rarity": "SR", "category": "sofa", "kind": "sofa"},
    "mini_ms_diorama": {"name": "ミニリスダムジオラマ", "price": 1500, "rarity": "SR", "category": "decor", "kind": "decor"},
    "haro_lamp": {"name": "どんぐりロボランプ", "price": 680, "rarity": "R", "category": "light", "kind": "lamp"},
    "desk": {"name": "机", "price": 220, "rarity": "N", "category": "table", "kind": "table"},
    "dining": {"name": "ダイニングテーブル", "price": 400, "rarity": "R", "category": "table", "kind": "table"},
    "marbletable": {"name": "大理石テーブル", "price": 1400, "rarity": "SR", "category": "luxury", "kind": "table"},
    "stool": {"name": "スツール", "price": 160, "rarity": "N", "category": "table", "kind": "stool"},
    "shelf": {"name": "棚", "price": 250, "rarity": "R", "category": "storage", "kind": "shelf"},
    "bookshelf": {"name": "本棚", "price": 380, "rarity": "R", "category": "storage", "kind": "shelf"},
    "wardrobe": {"name": "クローゼット", "price": 280, "rarity": "N", "category": "storage", "kind": "shelf"},
    "goldcabinet": {"name": "金のキャビネット", "price": 1500, "rarity": "SR", "category": "luxury", "kind": "shelf"},
    "plant": {"name": "観葉植物", "price": 100, "rarity": "N", "category": "decor", "kind": "plant"},
    "vase": {"name": "花瓶", "price": 110, "rarity": "N", "category": "decor", "kind": "plant"},
    "cushion": {"name": "クッション", "price": 80, "rarity": "N", "category": "decor", "kind": "cushion"},
    "clock": {"name": "時計", "price": 140, "rarity": "N", "category": "decor", "kind": "clock"},
    "painting": {"name": "絵画", "price": 320, "rarity": "R", "category": "decor", "kind": "painting"},
    "mirror": {"name": "鏡", "price": 280, "rarity": "R", "category": "decor", "kind": "mirror"},
    "rug": {"name": "ラグ", "price": 150, "rarity": "N", "category": "decor", "kind": "rug"},
    "candle": {"name": "キャンドル", "price": 90, "rarity": "N", "category": "light", "kind": "candle"},
    "lamp": {"name": "ランプ", "price": 120, "rarity": "N", "category": "light", "kind": "lamp"},
    "floorlamp": {"name": "フロアランプ", "price": 340, "rarity": "R", "category": "light", "kind": "lamp"},
    "chandelier": {"name": "シャンデリア", "price": 1600, "rarity": "SR", "category": "luxury", "kind": "chandelier"},
    "pc": {"name": "ゲーミングPC", "price": 800, "rarity": "SR", "category": "tech", "kind": "screen"},
    "tv": {"name": "大きなテレビ", "price": 700, "rarity": "SR", "category": "tech", "kind": "screen"},
    "speaker": {"name": "スピーカー", "price": 180, "rarity": "N", "category": "tech", "kind": "speaker"},
    "tank": {"name": "水槽", "price": 600, "rarity": "R", "category": "decor", "kind": "tank"},
    "fireplace": {"name": "暖炉", "price": 550, "rarity": "R", "category": "decor", "kind": "fireplace"},
    "piano": {"name": "グランドピアノ", "price": 1800, "rarity": "SR", "category": "luxury", "kind": "piano"},
    "petbed": {"name": "ペットベッド", "price": 130, "rarity": "N", "category": "pet", "kind": "cushion"},
    "moonbed": {"name": "月明かりのベッド", "price": 0, "rarity": "SSR", "category": "luxury", "kind": "bed"},
    "starlamp": {"name": "星のランプ", "price": 0, "rarity": "SSR", "category": "light", "kind": "lamp"},
    "nighttree": {"name": "夜桜", "price": 0, "rarity": "SSR", "category": "decor", "kind": "plant"},
    "crystal": {"name": "クリスタルの木", "price": 0, "rarity": "SSR", "category": "luxury", "kind": "plant"},
}

LAYOUTS = {
    "relax": {
        "name": "くつろぎ",
        "places": [
            {"prefer": ["velvet", "loveseat", "sofa"], "slot": "中央"},
            {"prefer": ["table", "dining", "marbletable"], "slot": "中央奥"},
            {"prefer": ["lamp", "floorlamp", "starlamp"], "slot": "右壁"},
            {"prefer": ["rug"], "slot": "左手前"},
            {"prefer": ["plant", "vase", "nighttree"], "slot": "左奥"},
        ],
    },
    "bedroom": {
        "name": "寝室",
        "places": [
            {"prefer": ["canopy", "moonbed", "bed"], "slot": "中央奥"},
            {"prefer": ["lamp", "candle", "starlamp"], "slot": "右壁"},
            {"prefer": ["wardrobe", "shelf"], "slot": "左壁"},
            {"prefer": ["rug"], "slot": "中央"},
            {"prefer": ["cushion", "petbed"], "slot": "右手前"},
        ],
    },
    "study": {
        "name": "書斎",
        "places": [
            {"prefer": ["desk", "table"], "slot": "中央"},
            {"prefer": ["pc"], "slot": "中央奥"},
            {"prefer": ["bookshelf", "shelf"], "slot": "左壁"},
            {"prefer": ["floorlamp", "lamp"], "slot": "右壁"},
            {"prefer": ["clock", "painting"], "slot": "窓辺"},
        ],
    },
    "cafe": {
        "name": "カフェ",
        "places": [
            {"prefer": ["dining", "table", "marbletable"], "slot": "中央"},
            {"prefer": ["stool", "loveseat", "sofa"], "slot": "左手前"},
            {"prefer": ["stool", "cushion"], "slot": "右手前"},
            {"prefer": ["vase", "plant"], "slot": "窓辺"},
            {"prefer": ["speaker", "candle"], "slot": "右壁"},
        ],
    },
    "lounge": {
        "name": "高級ラウンジ",
        "places": [
            {"prefer": ["velvet", "loveseat", "sofa"], "slot": "中央"},
            {"prefer": ["marbletable", "dining", "table"], "slot": "中央奥"},
            {"prefer": ["piano"], "slot": "左中"},
            {"prefer": ["chandelier", "floorlamp", "lamp"], "slot": "窓辺"},
            {"prefer": ["goldcabinet", "fireplace", "bookshelf"], "slot": "右壁"},
            {"prefer": ["crystal", "nighttree", "plant"], "slot": "左奥"},
        ],
    },
}

LEVEL_SLOTS = {
    1: 4,
    2: 6,
    3: 8,
    5: 10,
    10: 12,
}

LEVEL_XP = {
    2: 30,
    3: 80,
    5: 200,
    10: 500,
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT 'natural',
    wallpaper TEXT NOT NULL DEFAULT 'cream',
    floor TEXT NOT NULL DEFAULT 'wood',
    visibility TEXT NOT NULL DEFAULT 'public',
    coins INTEGER NOT NULL DEFAULT 0,
    room_xp INTEGER NOT NULL DEFAULT 0,
    pet_placed INTEGER NOT NULL DEFAULT 0,
    vc_seconds REAL NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS inventory (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    qty INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, item_id)
);
CREATE TABLE IF NOT EXISTS placements (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    slot TEXT NOT NULL,
    item_id TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id, slot)
);
CREATE TABLE IF NOT EXISTS pair_rooms (
    guild_id INTEGER NOT NULL,
    user_a INTEGER NOT NULL,
    user_b INTEGER NOT NULL,
    name TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT 'pink',
    PRIMARY KEY (guild_id, user_a, user_b)
);
CREATE TABLE IF NOT EXISTS pair_placements (
    guild_id INTEGER NOT NULL,
    user_a INTEGER NOT NULL,
    user_b INTEGER NOT NULL,
    slot TEXT NOT NULL,
    item_id TEXT NOT NULL,
    owner_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_a, user_b, slot)
);
CREATE TABLE IF NOT EXISTS likes (
    guild_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    visitor_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, owner_id, visitor_id)
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    visitor_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    visitor_id INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (
    guild_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    guest_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, owner_id, guest_id)
);
CREATE TABLE IF NOT EXISTS panels (
    guild_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS site_panels (
    guild_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS homepage_logins (
    ticket TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    created_at REAL NOT NULL,
    user_id INTEGER,
    confirmed_at REAL
);
"""


def room_level(xp: int) -> int:
    level = 1
    for need_level, need_xp in sorted(LEVEL_XP.items()):
        if xp >= need_xp:
            level = need_level
    return level


def slot_limit(level: int) -> int:
    limit = 3
    for need_level, slots in sorted(LEVEL_SLOTS.items()):
        if level >= need_level:
            limit = slots
    return limit


def shop_items() -> dict[str, dict[str, str | int]]:
    return {item_id: info for item_id, info in ITEMS.items() if int(info["price"]) > 0}


def look_unlocked(level: int, luxury: bool) -> bool:
    if luxury:
        return level >= 5
    return level >= 3


def can_use_wallpaper(level: int, wallpaper: str) -> tuple[bool, str]:
    info = WALLPAPERS.get(wallpaper)
    if info is None:
        return False, "その壁紙はありません。"
    if wallpaper == "cream":
        return True, ""
    if not look_unlocked(level, bool(info["luxury"])):
        if info["luxury"]:
            return False, "高級な壁紙は部屋レベル5から使えます。"
        return False, "壁紙の変更は部屋レベル3から使えます。"
    return True, ""


def can_use_floor(level: int, floor: str) -> tuple[bool, str]:
    info = FLOORS.get(floor)
    if info is None:
        return False, "その床はありません。"
    if floor == "wood":
        return True, ""
    if not look_unlocked(level, bool(info["luxury"])):
        if info["luxury"]:
            return False, "高級な床は部屋レベル5から使えます。"
        return False, "床の変更は部屋レベル3から使えます。"
    return True, ""


def items_by_rarity(rarity: str) -> list[str]:
    return [item_id for item_id, info in ITEMS.items() if str(info["rarity"]) == rarity]


def pair_key(user_a: int, user_b: int) -> tuple[int, int]:
    return (user_a, user_b) if user_a < user_b else (user_b, user_a)


@dataclass
class Room:
    guild_id: int
    user_id: int
    name: str
    theme: str
    visibility: str
    coins: int
    room_xp: int
    pet_placed: bool
    vc_seconds: float
    wallpaper: str = "cream"
    floor: str = "wood"

    @property
    def level(self) -> int:
        return room_level(self.room_xp)


class RoomStore:
    def __init__(self, path: Path = ROOM_DB) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(_SCHEMA)
        self._migrate()
        self._conn.commit()

    def _migrate(self) -> None:
        placement_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(placements)")}
        if "x" not in placement_cols:
            self._conn.execute("ALTER TABLE placements ADD COLUMN x REAL")
            self._conn.execute("ALTER TABLE placements ADD COLUMN y REAL")
        pair_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(pair_placements)")}
        if "x" not in pair_cols:
            self._conn.execute("ALTER TABLE pair_placements ADD COLUMN x REAL")
            self._conn.execute("ALTER TABLE pair_placements ADD COLUMN y REAL")
        for slot, (x, y) in SLOT_XY.items():
            self._conn.execute(
                "UPDATE placements SET x = COALESCE(x, ?), y = COALESCE(y, ?) WHERE slot = ?",
                (x, y, slot),
            )
            self._conn.execute(
                "UPDATE pair_placements SET x = COALESCE(x, ?), y = COALESCE(y, ?) WHERE slot = ?",
                (x, y, slot),
            )
        room_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(rooms)")}
        if "wallpaper" not in room_cols:
            self._conn.execute("ALTER TABLE rooms ADD COLUMN wallpaper TEXT NOT NULL DEFAULT 'cream'")
        if "floor" not in room_cols:
            self._conn.execute("ALTER TABLE rooms ADD COLUMN floor TEXT NOT NULL DEFAULT 'wood'")
        for theme, (wallpaper, floor) in THEME_LOOKS.items():
            self._conn.execute(
                """
                UPDATE rooms SET wallpaper = ?, floor = ?
                WHERE theme = ? AND wallpaper = 'cream' AND floor = 'wood' AND theme != 'natural'
                """,
                (wallpaper, floor, theme),
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _row_to_room(self, row: sqlite3.Row | tuple) -> Room:
        return Room(
            guild_id=int(row[0]),
            user_id=int(row[1]),
            name=str(row[2]),
            theme=str(row[3]),
            visibility=str(row[4]),
            coins=int(row[5]),
            room_xp=int(row[6]),
            pet_placed=bool(row[7]),
            vc_seconds=float(row[8]),
            wallpaper=str(row[9]) if len(row) > 9 and row[9] else "cream",
            floor=str(row[10]) if len(row) > 10 and row[10] else "wood",
        )

    def ensure_room(self, guild_id: int, user_id: int, default_name: str) -> Room:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT guild_id, user_id, name, theme, visibility, coins, room_xp, pet_placed, vc_seconds, wallpaper, floor
                FROM rooms WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            ).fetchone()
            if row is not None:
                return self._row_to_room(row)
            name = (default_name or "マイルーム")[:NAME_MAX]
            now = time.time()
            self._conn.execute(
                """
                INSERT INTO rooms (
                    guild_id, user_id, name, theme, visibility, coins, room_xp, pet_placed, vc_seconds, updated_at
                ) VALUES (?, ?, ?, 'natural', 'public', 0, 0, 0, 0, ?)
                """,
                (guild_id, user_id, name, now),
            )
            self._conn.commit()
            return Room(guild_id, user_id, name, "natural", "public", 0, 0, False, 0.0)

    def get_room(self, guild_id: int, user_id: int) -> Room | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT guild_id, user_id, name, theme, visibility, coins, room_xp, pet_placed, vc_seconds, wallpaper, floor
                FROM rooms WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_room(row)

    def update_room(self, guild_id: int, user_id: int, **fields: object) -> Room | None:
        allowed = {"name", "theme", "visibility", "pet_placed", "wallpaper", "floor"}
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return self.get_room(guild_id, user_id)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        values = list(updates.values()) + [time.time(), guild_id, user_id]
        with self._lock:
            self._conn.execute(
                f"UPDATE rooms SET {assignments}, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                values,
            )
            self._conn.commit()
        return self.get_room(guild_id, user_id)

    def add_vc_rewards(self, guild_id: int, user_id: int, seconds: float, default_name: str) -> Room:
        room = self.ensure_room(guild_id, user_id, default_name)
        if seconds <= 0:
            return room
        with self._lock:
            row = self._conn.execute(
                "SELECT coins, room_xp, vc_seconds FROM rooms WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is None:
                return room
            total = float(row[2]) + seconds
            minutes = int(total // 60)
            leftover = total - minutes * 60
            coins = int(row[0]) + minutes * COINS_PER_MINUTE
            room_xp = int(row[1]) + minutes * ROOM_XP_PER_MINUTE
            self._conn.execute(
                """
                UPDATE rooms SET coins = ?, room_xp = ?, vc_seconds = ?, updated_at = ?
                WHERE guild_id = ? AND user_id = ?
                """,
                (coins, room_xp, leftover, time.time(), guild_id, user_id),
            )
            self._conn.commit()
        updated = self.get_room(guild_id, user_id)
        return updated if updated is not None else room

    def add_coins(self, guild_id: int, user_id: int, amount: int, default_name: str = "マイルーム") -> int:
        """マイクラ・ミニゲーム等の他機能からマイルームの所持コインを直接加算する。"""
        gain = max(0, int(amount))
        room = self.ensure_room(guild_id, user_id, default_name)
        if gain <= 0:
            return room.coins
        with self._lock:
            row = self._conn.execute(
                "SELECT coins FROM rooms WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            new_coins = (int(row[0]) if row else room.coins) + gain
            self._conn.execute(
                "UPDATE rooms SET coins = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (new_coins, time.time(), guild_id, user_id),
            )
            self._conn.commit()
        return new_coins

    def deduct_coins(
        self, guild_id: int, user_id: int, amount: int, default_name: str = "マイルーム"
    ) -> tuple[bool, int]:
        """マイルームの所持コインを消費する。残高不足時は (False, 現在残高) を返す。"""
        cost = max(0, int(amount))
        room = self.ensure_room(guild_id, user_id, default_name)
        if cost <= 0:
            return True, room.coins
        with self._lock:
            row = self._conn.execute(
                "SELECT coins FROM rooms WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            cur = int(row[0]) if row else 0
            if cur < cost:
                return False, cur
            new_coins = cur - cost
            self._conn.execute(
                "UPDATE rooms SET coins = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (new_coins, time.time(), guild_id, user_id),
            )
            self._conn.commit()
        return True, new_coins

    def inventory(self, guild_id: int, user_id: int) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT item_id, qty FROM inventory WHERE guild_id = ? AND user_id = ? AND qty > 0",
                (guild_id, user_id),
            ).fetchall()
        return {str(item_id): int(qty) for item_id, qty in rows}

    def placements(self, guild_id: int, user_id: int) -> dict[str, str]:
        return {item["slot"]: item["item_id"] for item in self.placed_items(guild_id, user_id)}

    def placed_items(self, guild_id: int, user_id: int) -> list[dict[str, str | float]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT slot, item_id, x, y FROM placements WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchall()
        items: list[dict[str, str | float]] = []
        for slot, item_id, x, y in rows:
            default = SLOT_XY.get(str(slot), (50.0, 68.0))
            items.append(
                {
                    "slot": str(slot),
                    "item_id": str(item_id),
                    "x": float(x) if x is not None else default[0],
                    "y": float(y) if y is not None else default[1],
                }
            )
        return items

    def buy(self, guild_id: int, user_id: int, item_id: str) -> tuple[bool, str]:
        item = ITEMS.get(item_id)
        if item is None:
            return False, "その家具はありません。"
        price = int(item["price"])
        if price <= 0:
            return False, "その家具はショップでは買えません。ガチャで手に入ります。"
        with self._lock:
            row = self._conn.execute(
                "SELECT coins FROM rooms WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is None:
                return False, "先にマイルームを開いてください。"
            coins = int(row[0])
            if coins < price:
                return False, f"コインが足りません。必要 {price}、所持 {coins} です。"
            self._conn.execute(
                "UPDATE rooms SET coins = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (coins - price, time.time(), guild_id, user_id),
            )
            self._conn.execute(
                """
                INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                """,
                (guild_id, user_id, item_id),
            )
            self._conn.commit()
        return True, f"{item['name']} を買いました。"

    def spend_coins(self, guild_id: int, user_id: int, amount: int) -> tuple[bool, str]:
        amount = int(amount)
        if amount <= 0:
            return False, "金額が正しくありません。"
        with self._lock:
            row = self._conn.execute(
                "SELECT coins FROM rooms WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is None:
                return False, "先にマイルームを開いてください。"
            coins = int(row[0])
            if coins < amount:
                return False, f"コインが足りません。必要 {amount}、所持 {coins} です。"
            self._conn.execute(
                "UPDATE rooms SET coins = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (coins - amount, time.time(), guild_id, user_id),
            )
            self._conn.commit()
        return True, ""

    def refund_coins(self, guild_id: int, user_id: int, amount: int) -> None:
        amount = int(amount)
        if amount <= 0:
            return
        with self._lock:
            self._conn.execute(
                "UPDATE rooms SET coins = coins + ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (amount, time.time(), guild_id, user_id),
            )
            self._conn.commit()

    def gift_item(self, guild_id: int, from_id: int, to_id: int, item_id: str) -> tuple[bool, str]:
        if from_id == to_id:
            return False, "自分にはプレゼントできません。"
        item = ITEMS.get(item_id)
        if item is None:
            return False, "その家具はありません。"
        if self.get_room(guild_id, from_id) is None:
            return False, "先にマイルームを開いてください。"
        self.ensure_room(guild_id, to_id, "マイルーム")
        with self._lock:
            row = self._conn.execute(
                "SELECT qty FROM inventory WHERE guild_id = ? AND user_id = ? AND item_id = ?",
                (guild_id, from_id, item_id),
            ).fetchone()
            qty = int(row[0]) if row is not None else 0
            if qty <= 0:
                return False, "その家具を持っていません。置いている家具は先にしまってください。"
            self._conn.execute(
                "UPDATE inventory SET qty = qty - 1 WHERE guild_id = ? AND user_id = ? AND item_id = ?",
                (guild_id, from_id, item_id),
            )
            self._conn.execute(
                """
                INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                """,
                (guild_id, to_id, item_id),
            )
            self._conn.commit()
        return True, f"{item['name']} をプレゼントしました。"

    def _roll_gacha_item(self) -> str:
        pick = random.randint(1, 100)
        total = 0
        rarity = "N"
        for name, weight in GACHA_RATES:
            total += weight
            if pick <= total:
                rarity = name
                break
        pool = items_by_rarity(rarity) or items_by_rarity("N")
        return random.choice(pool)

    def gacha(self, guild_id: int, user_id: int, count: int = 1) -> tuple[bool, str, list[str]]:
        if count not in (1, 10):
            return False, "ガチャは1回か10回です。", []
        cost = GACHA_COST if count == 1 else GACHA_COST_10
        with self._lock:
            row = self._conn.execute(
                "SELECT coins FROM rooms WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is None:
                return False, "先にマイルームを開いてください。", []
            coins = int(row[0])
            if coins < cost:
                return False, f"コインが足りません。必要 {cost}、所持 {coins} です。", []
            won = [self._roll_gacha_item() for _ in range(count)]
            self._conn.execute(
                "UPDATE rooms SET coins = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (coins - cost, time.time(), guild_id, user_id),
            )
            for item_id in won:
                self._conn.execute(
                    """
                    INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                    ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                    """,
                    (guild_id, user_id, item_id),
                )
            self._conn.commit()
        names = "、".join(f"{ITEMS[item_id]['name']}({ITEMS[item_id]['rarity']})" for item_id in won)
        return True, f"ガチャの結果: {names}", won

    def place(self, guild_id: int, user_id: int, slot: str, item_id: str) -> tuple[bool, str]:
        if item_id not in ITEMS:
            return False, "その家具は使えません。"
        if slot not in SLOTS and not str(slot).startswith("free-"):
            return False, "その置き場所か家具は使えません。"
        room = self.get_room(guild_id, user_id)
        if room is None:
            return False, "先にマイルームを開いてください。"
        placed = self.placements(guild_id, user_id)
        if slot not in placed and len(placed) >= slot_limit(room.level):
            return False, f"いま置ける家具は {slot_limit(room.level)} 個までです。部屋レベルが上がると増えます。"
        bag = self.inventory(guild_id, user_id)
        current = placed.get(slot)
        if current != item_id and bag.get(item_id, 0) <= 0:
            return False, "その家具を持っていません。"
        with self._lock:
            if current and current != item_id:
                self._conn.execute(
                    """
                    INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                    ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                    """,
                    (guild_id, user_id, current),
                )
            if current != item_id:
                self._conn.execute(
                    "UPDATE inventory SET qty = qty - 1 WHERE guild_id = ? AND user_id = ? AND item_id = ?",
                    (guild_id, user_id, item_id),
                )
            x, y = SLOT_XY.get(slot, (50.0, 68.0))
            self._conn.execute(
                """
                INSERT INTO placements (guild_id, user_id, slot, item_id, x, y) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id, slot) DO UPDATE SET item_id = excluded.item_id, x = excluded.x, y = excluded.y
                """,
                (guild_id, user_id, slot, item_id, x, y),
            )
            self._conn.commit()
        return True, f"{slot} に {ITEMS[item_id]['name']} を置きました。"

    def unplace(self, guild_id: int, user_id: int, slot: str) -> tuple[bool, str]:
        placed = self.placements(guild_id, user_id)
        item_id = placed.get(slot)
        if not item_id:
            return False, "その場所には家具がありません。"
        with self._lock:
            self._conn.execute(
                "DELETE FROM placements WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, slot),
            )
            self._conn.execute(
                """
                INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                """,
                (guild_id, user_id, item_id),
            )
            self._conn.commit()
        return True, f"{ITEMS[item_id]['name']} をしまいました。"

    def ensure_pair_room(self, guild_id: int, user_a: int, user_b: int) -> tuple[str, str]:
        left, right = pair_key(user_a, user_b)
        with self._lock:
            row = self._conn.execute(
                "SELECT name, theme FROM pair_rooms WHERE guild_id = ? AND user_a = ? AND user_b = ?",
                (guild_id, left, right),
            ).fetchone()
            if row is not None:
                return str(row[0]), str(row[1])
            name = "ペアルーム"
            self._conn.execute(
                "INSERT INTO pair_rooms (guild_id, user_a, user_b, name, theme) VALUES (?, ?, ?, ?, 'pink')",
                (guild_id, left, right, name),
            )
            self._conn.commit()
            return name, "pink"

    def pair_placements(self, guild_id: int, user_a: int, user_b: int) -> dict[str, str]:
        return {item["slot"]: item["item_id"] for item in self.pair_placed_items(guild_id, user_a, user_b)}

    def pair_placed_items(self, guild_id: int, user_a: int, user_b: int) -> list[dict[str, str | float | int]]:
        left, right = pair_key(user_a, user_b)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT slot, item_id, owner_id, x, y FROM pair_placements
                WHERE guild_id = ? AND user_a = ? AND user_b = ?
                """,
                (guild_id, left, right),
            ).fetchall()
        items: list[dict[str, str | float | int]] = []
        for slot, item_id, owner_id, x, y in rows:
            default = SLOT_XY.get(str(slot), (50.0, 68.0))
            items.append(
                {
                    "slot": str(slot),
                    "item_id": str(item_id),
                    "owner_id": int(owner_id),
                    "x": float(x) if x is not None else default[0],
                    "y": float(y) if y is not None else default[1],
                }
            )
        return items

    def place_pair(
        self,
        guild_id: int,
        user_id: int,
        partner_id: int,
        slot: str,
        item_id: str,
    ) -> tuple[bool, str]:
        if item_id not in ITEMS:
            return False, "その家具は使えません。"
        if slot not in SLOTS and not str(slot).startswith("free-"):
            return False, "その置き場所か家具は使えません。"
        bag = self.inventory(guild_id, user_id)
        left, right = pair_key(user_id, partner_id)
        placed = self.pair_placements(guild_id, user_id, partner_id)
        current = placed.get(slot)
        if current != item_id and bag.get(item_id, 0) <= 0:
            return False, "その家具を持っていません。"
        with self._lock:
            if current and current != item_id:
                owner = self._conn.execute(
                    """
                    SELECT owner_id FROM pair_placements
                    WHERE guild_id = ? AND user_a = ? AND user_b = ? AND slot = ?
                    """,
                    (guild_id, left, right, slot),
                ).fetchone()
                owner_id = int(owner[0]) if owner else user_id
                self._conn.execute(
                    """
                    INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                    ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                    """,
                    (guild_id, owner_id, current),
                )
            if current != item_id:
                self._conn.execute(
                    "UPDATE inventory SET qty = qty - 1 WHERE guild_id = ? AND user_id = ? AND item_id = ?",
                    (guild_id, user_id, item_id),
                )
            x, y = SLOT_XY.get(slot, (50.0, 68.0))
            self._conn.execute(
                """
                INSERT INTO pair_placements (guild_id, user_a, user_b, slot, item_id, owner_id, x, y)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_a, user_b, slot)
                DO UPDATE SET item_id = excluded.item_id, owner_id = excluded.owner_id, x = excluded.x, y = excluded.y
                """,
                (guild_id, left, right, slot, item_id, user_id, x, y),
            )
            self._conn.commit()
        return True, f"ペアルームの {slot} に {ITEMS[item_id]['name']} を置きました。"

    def clear_pair_room(self, guild_id: int, user_a: int, user_b: int) -> None:
        left, right = pair_key(user_a, user_b)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT item_id, owner_id FROM pair_placements
                WHERE guild_id = ? AND user_a = ? AND user_b = ?
                """,
                (guild_id, left, right),
            ).fetchall()
            for item_id, owner_id in rows:
                self._conn.execute(
                    """
                    INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                    ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                    """,
                    (guild_id, int(owner_id), str(item_id)),
                )
            self._conn.execute(
                "DELETE FROM pair_placements WHERE guild_id = ? AND user_a = ? AND user_b = ?",
                (guild_id, left, right),
            )
            self._conn.execute(
                "DELETE FROM pair_rooms WHERE guild_id = ? AND user_a = ? AND user_b = ?",
                (guild_id, left, right),
            )
            self._conn.commit()

    def add_room_xp(self, guild_id: int, user_id: int, amount: int) -> Room | None:
        if amount <= 0:
            return self.get_room(guild_id, user_id)
        with self._lock:
            self._conn.execute(
                "UPDATE rooms SET room_xp = room_xp + ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (amount, time.time(), guild_id, user_id),
            )
            self._conn.commit()
        return self.get_room(guild_id, user_id)

    def like_count(self, guild_id: int, owner_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM likes WHERE guild_id = ? AND owner_id = ?",
                (guild_id, owner_id),
            ).fetchone()
        return int(row[0]) if row else 0

    def add_like(self, guild_id: int, owner_id: int, visitor_id: int) -> tuple[bool, str]:
        if owner_id == visitor_id:
            return False, "自分の部屋にはいいねできません。"
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO likes (guild_id, owner_id, visitor_id) VALUES (?, ?, ?)",
                    (guild_id, owner_id, visitor_id),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                return False, "この部屋にはもういいねしています。"
        return True, "いいねしました。"

    def add_comment(self, guild_id: int, owner_id: int, visitor_id: int, body: str) -> None:
        text = body.strip()[:80]
        if not text:
            return
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO comments (guild_id, owner_id, visitor_id, body, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (guild_id, owner_id, visitor_id, text, time.time()),
            )
            self._conn.commit()

    def recent_comments(self, guild_id: int, owner_id: int, limit: int = 5) -> list[tuple[int, str]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT visitor_id, body FROM comments
                WHERE guild_id = ? AND owner_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (guild_id, owner_id, limit),
            ).fetchall()
        return [(int(visitor_id), str(body)) for visitor_id, body in rows]

    def add_visit(self, guild_id: int, owner_id: int, visitor_id: int) -> None:
        if owner_id == visitor_id:
            return
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO visits (guild_id, owner_id, visitor_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (guild_id, owner_id, visitor_id, time.time()),
            )
            self._conn.commit()
        self.add_room_xp(guild_id, owner_id, 1)

    def recent_visits(self, guild_id: int, owner_id: int, limit: int = 8) -> list[tuple[int, float]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT visitor_id, created_at FROM visits
                WHERE guild_id = ? AND owner_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (guild_id, owner_id, limit),
            ).fetchall()
        return [(int(visitor_id), float(created_at)) for visitor_id, created_at in rows]

    def visit_count(self, guild_id: int, owner_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM visits WHERE guild_id = ? AND owner_id = ?",
                (guild_id, owner_id),
            ).fetchone()
        return int(row[0]) if row else 0

    def add_invite(self, guild_id: int, owner_id: int, guest_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO invites (guild_id, owner_id, guest_id) VALUES (?, ?, ?)",
                (guild_id, owner_id, guest_id),
            )
            self._conn.commit()

    def is_invited(self, guild_id: int, owner_id: int, guest_id: int) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM invites WHERE guild_id = ? AND owner_id = ? AND guest_id = ?",
                (guild_id, owner_id, guest_id),
            ).fetchone()
        return row is not None

    def save_panel(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO panels (guild_id, channel_id, message_id) VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, message_id = excluded.message_id
                """,
                (guild_id, channel_id, message_id),
            )
            self._conn.commit()

    def get_panel(self, guild_id: int) -> tuple[int, int] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT channel_id, message_id FROM panels WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
        if row is None:
            return None
        return int(row[0]), int(row[1])

    def save_site_panel(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO site_panels (guild_id, channel_id, message_id) VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, message_id = excluded.message_id
                """,
                (guild_id, channel_id, message_id),
            )
            self._conn.commit()

    def get_site_panel(self, guild_id: int) -> tuple[int, int] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT channel_id, message_id FROM site_panels WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
        if row is None:
            return None
        return int(row[0]), int(row[1])

    def create_homepage_login(self) -> tuple[str, str]:
        import secrets
        import time

        ticket = secrets.token_urlsafe(18)
        now = time.time()
        with self._lock:
            self._conn.execute("DELETE FROM homepage_logins WHERE created_at < ?", (now - 600,))
            for _ in range(20):
                code = f"{secrets.randbelow(1000000):06d}"
                exists = self._conn.execute(
                    "SELECT 1 FROM homepage_logins WHERE code = ? AND user_id IS NULL",
                    (code,),
                ).fetchone()
                if exists is None:
                    self._conn.execute(
                        "INSERT INTO homepage_logins (ticket, code, created_at) VALUES (?, ?, ?)",
                        (ticket, code, now),
                    )
                    self._conn.commit()
                    return ticket, code
        raise RuntimeError("ログイン番号を作れませんでした。")

    def confirm_homepage_login(self, code: str, user_id: int) -> bool:
        import time

        cleaned = "".join(ch for ch in code if ch.isdigit())
        if len(cleaned) != 6:
            return False
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT ticket FROM homepage_logins
                WHERE code = ? AND user_id IS NULL AND created_at >= ?
                """,
                (cleaned, now - 600),
            ).fetchone()
            if row is None:
                return False
            self._conn.execute(
                "UPDATE homepage_logins SET user_id = ?, confirmed_at = ? WHERE ticket = ?",
                (user_id, now, row[0]),
            )
            self._conn.commit()
        return True

    def homepage_login_user(self, ticket: str) -> int | None:
        import time

        with self._lock:
            row = self._conn.execute(
                """
                SELECT user_id FROM homepage_logins
                WHERE ticket = ? AND user_id IS NOT NULL AND created_at >= ?
                """,
                (ticket, time.time() - 600),
            ).fetchone()
            if row is None:
                return None
            self._conn.execute("DELETE FROM homepage_logins WHERE ticket = ?", (ticket,))
            self._conn.commit()
        return int(row[0])

    def _next_free_slot(self, used: set[str]) -> str:
        index = 1
        while f"free-{index}" in used:
            index += 1
        return f"free-{index}"

    def place_free(
        self,
        guild_id: int,
        user_id: int,
        item_id: str,
        x: float,
        y: float,
    ) -> tuple[bool, str, str | None]:
        if item_id not in ITEMS:
            return False, "その家具はありません。", None
        room = self.get_room(guild_id, user_id)
        if room is None:
            return False, "先にマイルームを開いてください。", None
        placed = self.placed_items(guild_id, user_id)
        if len(placed) >= slot_limit(room.level):
            return False, f"いま置ける家具は {slot_limit(room.level)} 個までです。", None
        bag = self.inventory(guild_id, user_id)
        if bag.get(item_id, 0) <= 0:
            return False, "その家具を持っていません。", None
        slot = self._next_free_slot({str(item["slot"]) for item in placed})
        px = min(92.0, max(8.0, float(x)))
        py = min(90.0, max(28.0, float(y)))
        with self._lock:
            self._conn.execute(
                "UPDATE inventory SET qty = qty - 1 WHERE guild_id = ? AND user_id = ? AND item_id = ?",
                (guild_id, user_id, item_id),
            )
            self._conn.execute(
                """
                INSERT INTO placements (guild_id, user_id, slot, item_id, x, y)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (guild_id, user_id, slot, item_id, px, py),
            )
            self._conn.commit()
        return True, f"{ITEMS[item_id]['name']} を置きました。", slot

    def move_placed(self, guild_id: int, user_id: int, slot: str, x: float, y: float) -> tuple[bool, str]:
        px = min(92.0, max(8.0, float(x)))
        py = min(90.0, max(28.0, float(y)))
        with self._lock:
            cur = self._conn.execute(
                "UPDATE placements SET x = ?, y = ? WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (px, py, guild_id, user_id, slot),
            )
            self._conn.commit()
            if cur.rowcount <= 0:
                return False, "その家具は置かれていません。"
        return True, "家具の位置を保存しました。"

    def save_layout(
        self,
        guild_id: int,
        user_id: int,
        layout: list[dict[str, object]],
    ) -> tuple[bool, str]:
        room = self.get_room(guild_id, user_id)
        if room is None:
            return False, "先にマイルームを開いてください。"
        if len(layout) > slot_limit(room.level):
            return False, f"いま置ける家具は {slot_limit(room.level)} 個までです。"
        owned = self.inventory(guild_id, user_id)
        for item in self.placed_items(guild_id, user_id):
            item_id = str(item["item_id"])
            owned[item_id] = owned.get(item_id, 0) + 1
        needed: dict[str, int] = {}
        cleaned: list[tuple[str, str, float, float]] = []
        used_slots: set[str] = set()
        for index, raw in enumerate(layout, start=1):
            item_id = str(raw.get("item_id", ""))
            if item_id not in ITEMS:
                return False, "置けない家具があります。"
            needed[item_id] = needed.get(item_id, 0) + 1
            slot = str(raw.get("slot") or f"free-{index}")
            if slot in used_slots:
                slot = self._next_free_slot(used_slots)
            used_slots.add(slot)
            x = min(92.0, max(8.0, float(raw.get("x", 50))))
            y = min(90.0, max(28.0, float(raw.get("y", 68))))
            cleaned.append((slot, item_id, x, y))
        for item_id, count in needed.items():
            if owned.get(item_id, 0) < count:
                return False, "持っていない家具は置けません。"
        with self._lock:
            self._conn.execute(
                "DELETE FROM placements WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            )
            for item_id, qty in owned.items():
                left = qty - needed.get(item_id, 0)
                self._conn.execute(
                    """
                    INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, ?)
                    ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = excluded.qty
                    """,
                    (guild_id, user_id, item_id, max(0, left)),
                )
            for slot, item_id, x, y in cleaned:
                self._conn.execute(
                    """
                    INSERT INTO placements (guild_id, user_id, slot, item_id, x, y)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (guild_id, user_id, slot, item_id, x, y),
                )
            self._conn.commit()
        return True, "部屋の模様替えを保存しました。"

    def pair_place_free(
        self,
        guild_id: int,
        user_id: int,
        partner_id: int,
        item_id: str,
        x: float,
        y: float,
    ) -> tuple[bool, str, str | None]:
        if item_id not in ITEMS:
            return False, "その家具はありません。", None
        bag = self.inventory(guild_id, user_id)
        if bag.get(item_id, 0) <= 0:
            return False, "その家具を持っていません。", None
        placed = self.pair_placed_items(guild_id, user_id, partner_id)
        if len(placed) >= 12:
            return False, "ペアルームに置ける家具はいっぱいです。", None
        slot = self._next_free_slot({str(item["slot"]) for item in placed})
        left, right = pair_key(user_id, partner_id)
        px = min(92.0, max(8.0, float(x)))
        py = min(90.0, max(28.0, float(y)))
        with self._lock:
            self._conn.execute(
                "UPDATE inventory SET qty = qty - 1 WHERE guild_id = ? AND user_id = ? AND item_id = ?",
                (guild_id, user_id, item_id),
            )
            self._conn.execute(
                """
                INSERT INTO pair_placements (guild_id, user_a, user_b, slot, item_id, owner_id, x, y)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (guild_id, left, right, slot, item_id, user_id, px, py),
            )
            self._conn.commit()
        return True, f"{ITEMS[item_id]['name']} をペアルームに置きました。", slot

    def pair_move_placed(
        self,
        guild_id: int,
        user_a: int,
        user_b: int,
        slot: str,
        x: float,
        y: float,
    ) -> tuple[bool, str]:
        left, right = pair_key(user_a, user_b)
        px = min(92.0, max(8.0, float(x)))
        py = min(90.0, max(28.0, float(y)))
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE pair_placements SET x = ?, y = ?
                WHERE guild_id = ? AND user_a = ? AND user_b = ? AND slot = ?
                """,
                (px, py, guild_id, left, right, slot),
            )
            self._conn.commit()
            if cur.rowcount <= 0:
                return False, "その家具は置かれていません。"
        return True, "家具の位置を保存しました。"

    def pair_unplace(self, guild_id: int, user_id: int, partner_id: int, slot: str) -> tuple[bool, str]:
        left, right = pair_key(user_id, partner_id)
        with self._lock:
            row = self._conn.execute(
                """
                SELECT item_id, owner_id FROM pair_placements
                WHERE guild_id = ? AND user_a = ? AND user_b = ? AND slot = ?
                """,
                (guild_id, left, right, slot),
            ).fetchone()
            if row is None:
                return False, "その場所には家具がありません。"
            item_id, owner_id = str(row[0]), int(row[1])
            self._conn.execute(
                """
                DELETE FROM pair_placements
                WHERE guild_id = ? AND user_a = ? AND user_b = ? AND slot = ?
                """,
                (guild_id, left, right, slot),
            )
            self._conn.execute(
                """
                INSERT INTO inventory (guild_id, user_id, item_id, qty) VALUES (?, ?, ?, 1)
                ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = qty + 1
                """,
                (guild_id, owner_id, item_id),
            )
            self._conn.commit()
        return True, f"{ITEMS[item_id]['name']} をしまいました。"

    def list_rooms(self, guild_id: int) -> list[Room]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT guild_id, user_id, name, theme, visibility, coins, room_xp, pet_placed, vc_seconds, wallpaper, floor
                FROM rooms WHERE guild_id = ? ORDER BY room_xp DESC, name
                """,
                (guild_id,),
            ).fetchall()
        return [self._row_to_room(row) for row in rows]

    def apply_layout(self, guild_id: int, user_id: int, layout_id: str) -> tuple[bool, str]:
        layout = LAYOUTS.get(layout_id)
        if layout is None:
            return False, "そのレイアウトはありません。"
        room = self.get_room(guild_id, user_id)
        if room is None:
            return False, "先にマイルームを開いてください。"
        owned = self.inventory(guild_id, user_id)
        for item in self.placed_items(guild_id, user_id):
            item_id = str(item["item_id"])
            owned[item_id] = owned.get(item_id, 0) + 1
        chosen: list[dict[str, object]] = []
        for place in layout["places"]:
            pick = next((item_id for item_id in place["prefer"] if owned.get(item_id, 0) > 0), None)
            if pick is None:
                continue
            owned[pick] -= 1
            slot = str(place["slot"])
            x, y = SLOT_XY.get(slot, (50.0, 68.0))
            chosen.append({"slot": slot, "item_id": pick, "x": x, "y": y})
            if len(chosen) >= slot_limit(room.level):
                break
        if not chosen:
            return False, "このレイアウトに使える家具を持っていません。"
        return self.save_layout(guild_id, user_id, chosen)
