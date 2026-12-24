"""クリスマス限定イベント（サンタガチャ＆プレゼント開封・聖夜の氷龍レイド＋ドット絵シーン生成）。"""

from __future__ import annotations

import datetime
import io
import random
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
XMAS_DB = DATA_DIR / "christmas_event.db"
FONT_BOLD = Path(r"C:\Windows\Fonts\YuGothB.ttc")
JST = datetime.timezone(datetime.timedelta(hours=9))

BOSS_NAME = "聖夜の氷龍 ホーリー・スノードラゴン"
BOSS_MAX_HP = 5000
GACHA_COST = 100


@dataclass(frozen=True)
class XmasDrop:
    rarity: str  # SSR / SR / R / N
    title: str
    emoji: str
    coins: int
    food: int
    pet_xp: int
    mc_ore: str | None
    mc_qty: int
    accessory_key: str | None
    weight: int


XMAS_PRIZES: tuple[XmasDrop, ...] = (
    XmasDrop("SSR", "クリスマス限定『サンタ帽』＆豪華ギフト", "🎅", 300, 4, 5, "diamond", 2, "santa_hat", 8),
    XmasDrop("SSR", "クリスマス限定『トナカイカチューシャ』＆豪華ギフト", "🦌", 300, 4, 5, "diamond", 2, "reindeer_antlers", 8),
    XmasDrop("SR", "サンタの黄金プレゼント袋", "🎁", 280, 3, 4, "ancient_debris", 2, None, 16),
    XmasDrop("SR", "聖夜の星屑ケーキセット", "🎂", 200, 5, 5, "diamond", 1, None, 18),
    XmasDrop("R", "トナカイ便のキラキラ詰め合わせ", "🎄", 150, 3, 2, "gold", 3, None, 25),
    XmasDrop("N", "あったかホットココア＆クッキー", "☕", 110, 2, 1, "iron", 3, None, 25),
)


def roll_xmas_present() -> XmasDrop:
    return random.choices(XMAS_PRIZES, weights=[p.weight for p in XMAS_PRIZES], k=1)[0]


_SCHEMA = """
CREATE TABLE IF NOT EXISTS xmas_daily_gifts (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    last_date TEXT NOT NULL,
    total_opened INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS xmas_raids (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    boss_hp INTEGER NOT NULL,
    max_hp INTEGER NOT NULL,
    defeated INTEGER NOT NULL DEFAULT 0,
    started_at REAL NOT NULL,
    last_log TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS xmas_raid_dmg (
    raid_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    total_dmg INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (raid_id, user_id)
);
CREATE TABLE IF NOT EXISTS xmas_trees (
    guild_id INTEGER PRIMARY KEY,
    ornaments INTEGER NOT NULL DEFAULT 0,
    snow_power INTEGER NOT NULL DEFAULT 1,
    last_log TEXT NOT NULL DEFAULT 'みんなでオーナメントを飾ってツリーを育てよう！'
);
CREATE TABLE IF NOT EXISTS xmas_tree_users (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    ornaments INTEGER NOT NULL DEFAULT 0,
    claimed_gift INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS xmas_snow_channels (
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    original_name TEXT NOT NULL,
    PRIMARY KEY (guild_id, channel_id)
);
CREATE TABLE IF NOT EXISTS xmas_snow_messages (
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, channel_id, message_id)
);
"""


@dataclass(frozen=True)
class TreeState:
    guild_id: int
    ornaments: int
    snow_power: int
    last_log: str

    @property
    def level(self) -> int:
        if self.ornaments >= 50:
            return 5
        if self.ornaments >= 30:
            return 4
        if self.ornaments >= 15:
            return 3
        if self.ornaments >= 5:
            return 2
        return 1

    @property
    def stage_name(self) -> str:
        return {
            1: "ささやかなモミの木",
            2: "きらめく街のツリー",
            3: "聖夜のイルミネーションツリー",
            4: "星空のグランツリー",
            5: "伝説のホーリー・クリスマスツリー",
        }[self.level]


@dataclass(frozen=True)
class RaidState:
    raid_id: int
    guild_id: int
    boss_hp: int
    max_hp: int
    defeated: bool
    started_at: float
    last_log: str


class ChristmasEventStore:
    def __init__(self, path: Path = XMAS_DB) -> None:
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

    def claim_daily_gift(self, guild_id: int, user_id: int) -> tuple[bool, int]:
        today = datetime.datetime.now(JST).date().isoformat()
        with self._lock:
            row = self._conn.execute(
                "SELECT last_date, total_opened FROM xmas_daily_gifts WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is not None and str(row[0]) == today:
                return False, int(row[1])
            total = (int(row[1]) + 1) if row else 1
            self._conn.execute(
                """
                INSERT INTO xmas_daily_gifts (guild_id, user_id, last_date, total_opened)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    last_date = excluded.last_date,
                    total_opened = excluded.total_opened
                """,
                (guild_id, user_id, today, total),
            )
            self._conn.commit()
        return True, total

    def get_or_create_raid(self, guild_id: int) -> tuple[RaidState, bool]:
        """進行中のレイドがあれば返し、なければ新しく召喚して (state, created_new) を返す。"""
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, guild_id, boss_hp, max_hp, defeated, started_at, last_log
                FROM xmas_raids WHERE guild_id = ? AND defeated = 0
                ORDER BY id DESC LIMIT 1
                """,
                (guild_id,),
            ).fetchone()
            if row is not None:
                return RaidState(int(row[0]), int(row[1]), int(row[2]), int(row[3]), bool(row[4]), float(row[5]), str(row[6])), False
            now = time.time()
            cur = self._conn.execute(
                """
                INSERT INTO xmas_raids (guild_id, boss_hp, max_hp, defeated, started_at, last_log)
                VALUES (?, ?, ?, 0, ?, ?)
                """,
                (guild_id, BOSS_MAX_HP, BOSS_MAX_HP, now, "聖夜の空にホーリー・スノードラゴンが降臨した！"),
            )
            self._conn.commit()
            rid = int(cur.lastrowid)
        return RaidState(rid, guild_id, BOSS_MAX_HP, BOSS_MAX_HP, False, now, "聖夜の空にホーリー・スノードラゴンが降臨した！"), True

    def get_raid(self, raid_id: int) -> RaidState | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, guild_id, boss_hp, max_hp, defeated, started_at, last_log FROM xmas_raids WHERE id = ?",
                (raid_id,),
            ).fetchone()
        if row is None:
            return None
        return RaidState(int(row[0]), int(row[1]), int(row[2]), int(row[3]), bool(row[4]), float(row[5]), str(row[6]))

    def apply_damage(self, raid_id: int, user_id: int, user_name: str, dmg: int, log_text: str) -> tuple[RaidState | None, bool]:
        """ダメージを適用し、(更新後RaidState, この一撃で討伐したか) を返す。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT id, guild_id, boss_hp, max_hp, defeated, started_at FROM xmas_raids WHERE id = ?",
                (raid_id,),
            ).fetchone()
            if row is None or bool(row[4]):
                return None, False
            new_hp = max(0, int(row[2]) - max(1, int(dmg)))
            defeated = 1 if new_hp <= 0 else 0
            self._conn.execute(
                "UPDATE xmas_raids SET boss_hp = ?, defeated = ?, last_log = ? WHERE id = ?",
                (new_hp, defeated, log_text, raid_id),
            )
            self._conn.execute(
                """
                INSERT INTO xmas_raid_dmg (raid_id, user_id, user_name, total_dmg, hits)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(raid_id, user_id) DO UPDATE SET
                    user_name = excluded.user_name,
                    total_dmg = xmas_raid_dmg.total_dmg + excluded.total_dmg,
                    hits = xmas_raid_dmg.hits + 1
                """,
                (raid_id, user_id, user_name[:20], max(1, int(dmg))),
            )
            self._conn.commit()
        return RaidState(int(row[0]), int(row[1]), new_hp, int(row[3]), bool(defeated), float(row[5]), log_text), bool(defeated)

    def get_ranking(self, raid_id: int, limit: int = 10) -> list[tuple[int, str, int, int]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT user_id, user_name, total_dmg, hits FROM xmas_raid_dmg WHERE raid_id = ? ORDER BY total_dmg DESC LIMIT ?",
                (raid_id, limit),
            ).fetchall()
        return [(int(u), str(n), int(d), int(h)) for u, n, d, h in rows]

    # --- サーバークリスマスツリー＆雪演出 ---
    def get_tree(self, guild_id: int) -> TreeState:
        with self._lock:
            row = self._conn.execute(
                "SELECT ornaments, snow_power, last_log FROM xmas_trees WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
            if row is None:
                default_log = "みんなでオーナメントを飾ってツリーを育てよう！"
                self._conn.execute(
                    "INSERT OR IGNORE INTO xmas_trees (guild_id, ornaments, snow_power, last_log) VALUES (?, 0, 1, ?)",
                    (guild_id, default_log),
                )
                self._conn.commit()
                return TreeState(guild_id, 0, 1, default_log)
        return TreeState(guild_id, int(row[0]), int(row[1]), str(row[2]))

    def decorate_tree(self, guild_id: int, user_id: int, user_name: str, *, snow_only: bool = False) -> TreeState:
        self.get_tree(guild_id)
        with self._lock:
            if snow_only:
                log = f"{user_name[:16]} がサーバーに聖夜の雪を降らせた！"
                self._conn.execute(
                    "UPDATE xmas_trees SET snow_power = MIN(10, snow_power + 1), last_log = ? WHERE guild_id = ?",
                    (log, guild_id),
                )
            else:
                log = f"{user_name[:16]} がツリーにオーナメントを飾った！"
                self._conn.execute(
                    "UPDATE xmas_trees SET ornaments = ornaments + 1, last_log = ? WHERE guild_id = ?",
                    (log, guild_id),
                )
                self._conn.execute(
                    """
                    INSERT INTO xmas_tree_users (guild_id, user_id, ornaments, claimed_gift)
                    VALUES (?, ?, 1, 0)
                    ON CONFLICT(guild_id, user_id) DO UPDATE SET ornaments = xmas_tree_users.ornaments + 1
                    """,
                    (guild_id, user_id),
                )
            self._conn.commit()
        return self.get_tree(guild_id)

    def claim_tree_gift(self, guild_id: int, user_id: int) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT claimed_gift FROM xmas_tree_users WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is not None and int(row[0]) > 0:
                return False
            self._conn.execute(
                """
                INSERT INTO xmas_tree_users (guild_id, user_id, ornaments, claimed_gift)
                VALUES (?, ?, 0, 1)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET claimed_gift = 1
                """,
                (guild_id, user_id),
            )
            self._conn.commit()
        return True

    def save_snow_channel(self, guild_id: int, channel_id: int, original_name: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO xmas_snow_channels (guild_id, channel_id, original_name) VALUES (?, ?, ?)",
                (guild_id, channel_id, original_name),
            )
            self._conn.commit()

    def pop_snow_channels(self, guild_id: int) -> list[tuple[int, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT channel_id, original_name FROM xmas_snow_channels WHERE guild_id = ?",
                (guild_id,),
            ).fetchall()
            self._conn.execute("DELETE FROM xmas_snow_channels WHERE guild_id = ?", (guild_id,))
            self._conn.commit()
        return [(int(cid), str(name)) for cid, name in rows]

    def add_snow_message(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO xmas_snow_messages (guild_id, channel_id, message_id) VALUES (?, ?, ?)",
                (guild_id, channel_id, message_id),
            )
            self._conn.commit()

    def remove_snow_message(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM xmas_snow_messages WHERE guild_id = ? AND channel_id = ? AND message_id = ?",
                (guild_id, channel_id, message_id),
            )
            self._conn.commit()

    def pop_snow_messages(self, guild_id: int, channel_id: int | None = None) -> list[tuple[int, int]]:
        with self._lock:
            if channel_id is not None:
                rows = self._conn.execute(
                    "SELECT channel_id, message_id FROM xmas_snow_messages WHERE guild_id = ? AND channel_id = ?",
                    (guild_id, channel_id),
                ).fetchall()
                self._conn.execute(
                    "DELETE FROM xmas_snow_messages WHERE guild_id = ? AND channel_id = ?",
                    (guild_id, channel_id),
                )
            else:
                rows = self._conn.execute(
                    "SELECT channel_id, message_id FROM xmas_snow_messages WHERE guild_id = ?",
                    (guild_id,),
                ).fetchall()
                self._conn.execute("DELETE FROM xmas_snow_messages WHERE guild_id = ?", (guild_id,))
            self._conn.commit()
        return [(int(c), int(m)) for c, m in rows]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(FONT_BOLD), size=size)
    except OSError:
        return ImageFont.load_default()


def _clean_text(text: str) -> str:
    cleaned = "".join(
        ch for ch in text
        if ord(ch) < 0x10000 and not (0x2600 <= ord(ch) <= 0x27BF) and ord(ch) not in (0xFE0E, 0xFE0F, 0x200D)
    )
    return " ".join(cleaned.split())


def _draw_snow_dragon(img: Image.Image, cx: int, cy: int, defeated: bool) -> None:
    """16-bitドット絵風の聖夜の氷龍ホーリー・スノードラゴンを描画する。"""
    pattern = [
        "...........GGGGGG...........",
        "..........GYYYYYYG..........",
        "......OOOO.OOOOOO.OOOO......",
        "....OOBBBBOCCCCCCOBBBBOO....",
        "...OBBBHHBOCEWWCEOBHHBBBO...",
        "..OBBHHBBBOCCCCCCOBBBHHBBO..",
        ".OBBHHBBOOOCCWWCCOOOBBHHBBO.",
        "OBBHHBBO.OCCWWWWCCO.OBBHHBBO",
        "OBBBBBBO.OCWWWWWWCO.OBBBBBBO",
        ".OOBBBOO.OCCWWWWCCO.OOBBBOO.",
        "...OOO...OCCCCCCCCO...OOO...",
        "........OOBBCCCCBBOO........",
        ".......OBBBOCCCCOBBBO.......",
        ".......OOBO.OCCO.OBOO.......",
        "........OO..O..O..OO........",
    ]
    pal = {
        "O": (22, 34, 68, 255),
        "B": (88, 174, 242, 255) if not defeated else (120, 130, 150, 220),
        "H": (182, 236, 255, 255) if not defeated else (170, 176, 190, 220),
        "C": (132, 212, 255, 255) if not defeated else (142, 148, 164, 220),
        "W": (244, 252, 255, 255),
        "E": (255, 86, 118, 255) if not defeated else (80, 86, 98, 255),
        "G": (212, 152, 32, 255),
        "Y": (255, 224, 92, 255),
    }
    g = Image.new("RGBA", (len(pattern[0]), len(pattern)), (0, 0, 0, 0))
    px = g.load()
    for ry, row in enumerate(pattern):
        for rx, ch in enumerate(row):
            if ch in pal:
                px[rx, ry] = pal[ch]
    scale = 9
    up = g.resize((g.width * scale, g.height * scale), Image.Resampling.NEAREST)
    img.alpha_composite(up, (cx - up.width // 2, cy - up.height // 2))


def render_xmas_raid_scene(raid: RaidState, ranking: list[tuple[int, str, int, int]]) -> bytes:
    """聖夜の氷龍レイド戦の900x460ドット絵バトルシーンPNGを生成する。"""
    W, H = 900, 460
    img = Image.new("RGBA", (W, H), (14, 22, 52, 255))
    d = ImageDraw.Draw(img)
    rng = random.Random(raid.raid_id * 31 + raid.boss_hp)

    # 夜空グラデーション
    for y in range(320):
        t = y / 320
        c = (int(12 + 24 * t), int(20 + 42 * t), int(56 + 68 * t), 255)
        d.line((0, y, W, y), fill=c)

    # オーロラ帯（半透明レイヤーで自然に合成）
    aurora = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ad = ImageDraw.Draw(aurora)
    ad.ellipse((120, 20, 780, 155), fill=(64, 216, 198, 52))
    ad.ellipse((240, 42, 680, 175), fill=(154, 112, 248, 46))
    img.alpha_composite(aurora)
    d = ImageDraw.Draw(img)

    # 雪原
    d.rectangle((0, 315, W, H), fill=(224, 240, 255, 255))
    d.rectangle((0, 315, W, 326), fill=(186, 216, 246, 255))

    # 左右にクリスマスツリー
    for tx in (95, 805):
        d.rectangle((tx - 12, 285, tx + 12, 325), fill=(104, 62, 34, 255))
        for tier, (tw, ty) in enumerate(((56, 290), (44, 248), (30, 212))):
            d.polygon([(tx, ty - 48), (tx - tw, ty), (tx + tw, ty)], fill=(28, 118 + tier * 14, 68, 255))
        # ツリー星＆オーナメント
        d.ellipse((tx - 8, 156, tx + 8, 172), fill=(255, 228, 92, 255))
        for ox, oy, col in ((-22, 272, (238, 56, 74)), (18, 268, (255, 214, 78)), (-12, 232, (88, 212, 255)), (14, 226, (255, 118, 186))):
            d.ellipse((tx + ox - 5, oy - 5, tx + ox + 5, oy + 5), fill=(*col, 255))

    # 降る雪＆星
    for _ in range(95):
        sx, sy = rng.randint(0, W - 4), rng.randint(0, 330)
        sz = rng.choice((2, 3, 4))
        d.rectangle((sx, sy, sx + sz, sy + sz), fill=(242, 250, 255, 220))

    # ボス背後の氷結魔法陣オーラ
    if not raid.defeated:
        d.ellipse((W // 2 - 140, 95, W // 2 + 140, 305), outline=(146, 236, 255, 160), width=4)
    _draw_snow_dragon(img, W // 2, 205, raid.defeated)
    d = ImageDraw.Draw(img)

    # 上部ボスHPバー
    d.rounded_rectangle((24, 16, W - 24, 82), radius=10, fill=(14, 20, 42, 228), outline=(176, 228, 255, 255), width=2)
    title = f"聖夜の氷龍 ホーリー・スノードラゴン {'【討伐完了！】' if raid.defeated else ''}"
    d.text((44, 35), _clean_text(title), font=_font(20), fill=(255, 244, 198, 255), anchor="lm")
    hp_ratio = max(0.0, min(1.0, raid.boss_hp / max(1, raid.max_hp)))
    bar_x0, bar_y0, bar_x1, bar_y1 = 44, 52, W - 210, 72
    d.rounded_rectangle((bar_x0, bar_y0, bar_x1, bar_y1), radius=6, fill=(44, 52, 78, 255))
    if hp_ratio > 0:
        fill_col = (84, 226, 242, 255) if hp_ratio > 0.35 else (255, 102, 118, 255)
        d.rounded_rectangle((bar_x0, bar_y0, int(bar_x0 + (bar_x1 - bar_x0) * hp_ratio), bar_y1), radius=6, fill=fill_col)
    d.text((W - 40, 62), f"HP {raid.boss_hp} / {raid.max_hp}", font=_font(16), fill=(224, 246, 255, 255), anchor="rm")

    # 下部バトルログ＆トップ貢献者
    d.rounded_rectangle((24, 344, W - 24, 444), radius=10, fill=(14, 20, 42, 235), outline=(248, 212, 128, 255), width=2)
    d.text((44, 372), _clean_text(raid.last_log)[:52], font=_font(18), fill=(255, 255, 255, 255), anchor="lm")
    top3 = "  |  ".join(f"{idx}位 { _clean_text(name)[:10] } ({dmg}dmg)" for idx, (_u, name, dmg, _h) in enumerate(ranking[:3], 1))
    d.text((44, 412), f"貢献TOP: {top3}" if top3 else "みんなで協力して聖夜の氷龍を討伐しよう！", font=_font(16), fill=(182, 236, 255, 255), anchor="lm")

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", compress_level=1)
    return out.getvalue()


def _draw_sparkle(d: ImageDraw.ImageDraw, x: int, y: int, r: int, col: tuple[int, int, int, int]) -> None:
    d.line((x - r, y, x + r, y), fill=col, width=1)
    d.line((x, y - r, x, y + r), fill=col, width=1)
    if r >= 4:
        d.rectangle((x - 1, y - 1, x + 1, y + 1), fill=(255, 255, 255, 255))


def _draw_sleigh(d: ImageDraw.ImageDraw, x: int, y: int) -> None:
    """月夜を駆けるサンタとトナカイのシルエット。"""
    c = (16, 22, 46, 220)
    # そり本体
    d.line((x - 14, y + 8, x + 12, y + 8), fill=c, width=2)
    d.polygon([(x - 12, y + 6), (x - 8, y - 2), (x + 8, y - 2), (x + 10, y + 6)], fill=c)
    d.ellipse((x - 4, y - 9, x + 4, y - 1), fill=c)  # サンタ
    # 手綱
    d.line((x + 10, y + 1, x + 52, y - 2), fill=(240, 224, 172, 160), width=1)
    # トナカイ2頭
    for rx in (x + 28, x + 48):
        d.ellipse((rx - 6, y - 3, rx + 6, y + 4), fill=c)
        d.ellipse((rx + 4, y - 8, rx + 10, y - 2), fill=c)
        d.line((rx + 7, y - 8, rx + 10, y - 13), fill=c, width=1)
        d.line((rx - 3, y + 3, rx - 5, y + 9), fill=c, width=1)
        d.line((rx + 3, y + 3, rx + 5, y + 9), fill=c, width=1)
    # 先頭トナカイの赤い鼻
    d.ellipse((x + 57, y - 6, x + 60, y - 3), fill=(255, 72, 86, 255))


def render_xmas_tree_gif(tree: TreeState) -> bytes:
    """オーロラ・電飾グロー・多層雪がきらめくリッチなクリスマスツリーGIF（720x520・12フレーム）を生成する。"""
    W, H = 720, 520
    frames: list[Image.Image] = []
    lv = tree.level

    # 3層パララックス雪粒
    base_flakes = min(150, 55 + tree.snow_power * 10)
    rng = random.Random(20261224 + tree.guild_id % 997)
    flakes_far = [(rng.randint(0, W - 4), rng.randint(0, 440), 2, rng.randint(10, 18), rng.randint(-4, 4)) for _ in range(base_flakes // 2)]
    flakes_mid = [(rng.randint(0, W - 6), rng.randint(0, 440), 3, rng.randint(18, 28), rng.randint(-7, 7)) for _ in range(base_flakes // 3)]
    flakes_bokeh = [(rng.randint(0, W - 12), rng.randint(0, 440), rng.choice((6, 8, 10)), rng.randint(24, 38), rng.randint(-10, 10)) for _ in range(18 + tree.snow_power)]
    stars = [(rng.randint(18, W - 18), rng.randint(60, 250), rng.choice((2, 3, 4)), i) for i, _ in enumerate(range(42))]

    orn_spots = [
        (360, 178), (332, 212), (388, 212), (308, 248), (360, 244), (412, 248),
        (288, 286), (336, 284), (384, 284), (432, 286), (268, 326), (314, 324),
        (360, 320), (406, 324), (452, 326), (252, 364), (298, 362), (344, 360),
        (392, 362), (438, 362), (470, 364), (324, 194), (396, 194), (300, 304), (420, 304),
    ]
    orn_colors = [
        (246, 58, 78), (255, 216, 76), (86, 224, 255), (255, 128, 206), (126, 248, 162),
    ]
    visible_orns = min(len(orn_spots), max(6, tree.ornaments + 4))

    # 静的背景ベース（夜空＋遠景の森＋雪原＋光反射）を事前作成して高速化
    bg = Image.new("RGBA", (W, H), (8, 14, 36, 255))
    bd = ImageDraw.Draw(bg)
    for y in range(400):
        t = y / 400
        c = (int(6 + 18 * t), int(12 + 34 * t), int(36 + 64 * t), 255)
        bd.line((0, y, W, y), fill=c)

    # 遠景の雪化粧モミの木シルエット
    for tx, th in ((46, 110), (96, 86), (144, 102), (576, 98), (628, 84), (674, 114)):
        for step in range(3):
            tw = 28 - step * 6
            yb = 374 - step * (th // 4)
            yt = yb - (th // 3 + 10)
            bd.polygon([(tx, yt), (tx - tw, yb), (tx + tw, yb)], fill=(14, 46, 54, 255))
            bd.line([(tx - tw + 4, yb - 2), (tx + tw - 4, yb - 2)], fill=(196, 228, 255, 160), width=2)

    # 雪原の丘（2重レイヤーで奥行き）
    bd.ellipse((-90, 344, 460, 500), fill=(200, 224, 248, 255))
    bd.ellipse((270, 338, 810, 500), fill=(224, 240, 255, 255))
    bd.rectangle((0, 405, W, H), fill=(224, 240, 255, 255))

    # ツリー足元の温かい黄金グロー反射
    ground_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ground_glow).ellipse((200, 362, 520, 444), fill=(255, 220, 128, 90))
    ground_glow = ground_glow.filter(ImageFilter.GaussianBlur(18))
    bg.alpha_composite(ground_glow)

    # 満月グロー
    moon_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    md = ImageDraw.Draw(moon_glow)
    md.ellipse((556, 62, 668, 174), fill=(255, 244, 186, 110))
    moon_glow = moon_glow.filter(ImageFilter.GaussianBlur(16))
    bg.alpha_composite(moon_glow)
    ImageDraw.Draw(bg).ellipse((582, 88, 642, 148), fill=(255, 250, 218, 255))

    for fidx in range(12):
        img = bg.copy()

        # ゆらめくソフトオーロラ
        aur = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ad = ImageDraw.Draw(aur)
        sh = int((fidx - 6) * 9)
        ad.ellipse((40 + sh, 28, 560 + sh, 162), fill=(58, 232, 198, 58 if lv >= 2 else 36))
        ad.ellipse((150 - sh, 52, 620 - sh, 188), fill=(176, 112, 255, 52 if lv >= 3 else 30))
        aur = aur.filter(ImageFilter.GaussianBlur(22))
        img.alpha_composite(aur)

        d = ImageDraw.Draw(img)

        # きらめく十字星
        for sx, sy, sr, sidx in stars:
            if (sidx + fidx) % 4 != 0:
                _draw_sparkle(d, sx, sy, sr if (sidx + fidx) % 2 == 0 else max(1, sr - 1), (255, 250, 216, 235))

        # 月夜を駆けるサンタのそり（Lv2以上で出現）
        if lv >= 2:
            _draw_sleigh(d, 80 + fidx * 46, 116 + (fidx % 3) * 2)

        # 遠景の細雪
        for fx, fy, fsz, fspd, fdrift in flakes_far:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % 445
            d.rectangle((nx, ny, nx + fsz, ny + fsz), fill=(224, 240, 255, 185))

        # ツリーの幹
        d.rectangle((340, 356, 380, 412), fill=(102, 58, 28, 255), outline=(58, 30, 14, 255), width=2)

        # 5段の立体クリスマスツリー
        tiers = (
            (136, 378, 294),
            (116, 330, 250),
            (96, 284, 208),
            (74, 238, 168),
            (50, 194, 130),
        )
        for idx, (tw, y_bot, y_top) in enumerate(tiers):
            dark_g = (14, 78 + idx * 10, 44 + idx * 5, 255)
            mid_g = (24, 114 + idx * 12, 62 + idx * 6, 255)
            d.polygon([(360, y_top), (360 - tw, y_bot), (360 + tw, y_bot)], fill=dark_g)
            d.polygon([(360, y_top + 4), (360 - tw + 10, y_bot - 2), (360 + tw - 10, y_bot - 2)], fill=mid_g)
            # 枝先のふんわり積雪
            d.line([(360 - tw + 6, y_bot - 2), (360 + tw - 6, y_bot - 2)], fill=(230, 246, 255, 225), width=4)

        # 黄金のガーランド装飾（Lv2以上）
        if lv >= 2:
            for gy, gw in ((220, 48), (266, 72), (312, 96), (356, 118)):
                pts = []
                for step in range(9):
                    t = step / 8
                    gx = int(360 - gw + gw * 2 * t)
                    sag = int(12 * (1 - (2 * t - 1) ** 2))
                    pts.append((gx, gy + sag))
                d.line(pts, fill=(255, 218, 96, 230), width=3)

        # 電飾・頂上星の温かいグロー層
        glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        # 頂上星の放射グロー
        star_pulse = 28 if fidx % 2 == 0 else 36
        gd.ellipse((360 - star_pulse, 122 - star_pulse, 360 + star_pulse, 122 + star_pulse), fill=(255, 234, 112, 175))
        for i in range(visible_orns):
            ox, oy = orn_spots[i]
            col = orn_colors[(i + (fidx // 2 if lv >= 3 else 0)) % len(orn_colors)]
            if (i + fidx) % 2 == 0:
                gd.ellipse((ox - 13, oy - 13, ox + 13, oy + 13), fill=(*col, 150))
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(7))
        img.alpha_composite(glow_layer)
        d = ImageDraw.Draw(img)

        # 頂上のベツレヘムの星
        sr = 16 if fidx % 2 == 0 else 20
        scol = (255, 238, 108, 255) if fidx % 2 == 0 else (255, 253, 206, 255)
        d.polygon([(360, 122 - sr), (360 + sr // 3, 122), (360, 122 + sr), (360 - sr // 3, 122)], fill=scol)
        d.polygon([(360 - sr, 122), (360, 122 - sr // 3), (360 + sr, 122), (360, 122 + sr // 3)], fill=scol)

        # 光沢オーナメント玉
        for i in range(visible_orns):
            ox, oy = orn_spots[i]
            col = orn_colors[(i + (fidx // 2 if lv >= 3 else 0)) % len(orn_colors)]
            r = 7 if (i + fidx) % 2 == 0 else 6
            d.ellipse((ox - r, oy - r, ox + r, oy + r), fill=(*col, 255), outline=(255, 255, 255, 210))
            d.ellipse((ox - r + 2, oy - r + 2, ox - r + 5, oy - r + 5), fill=(255, 255, 255, 235))

        # 豪華プレゼント箱（ツリー下）
        gifts = [
            (272, 384, 42, 32, (226, 46, 68), (255, 226, 92)),
            (404, 380, 44, 36, (58, 162, 238), (255, 255, 255)),
            (226, 392, 34, 26, (68, 198, 114), (242, 54, 72)),
            (454, 390, 36, 28, (248, 176, 54), (226, 46, 68)),
            (320, 394, 32, 24, (176, 96, 236), (255, 232, 118)),
        ]
        for gx, gy, gw, gh, box_c, rib_c in gifts[: min(5, lv + 1)]:
            d.rounded_rectangle((gx, gy, gx + gw, gy + gh), radius=3, fill=(*box_c, 255), outline=(42, 24, 24, 255), width=2)
            d.rectangle((gx + gw // 2 - 3, gy, gx + gw // 2 + 3, gy + gh), fill=(*rib_c, 255))
            d.rectangle((gx, gy + gh // 2 - 3, gx + gw, gy + gh // 2 + 3), fill=(*rib_c, 255))
            d.ellipse((gx + gw // 2 - 7, gy - 5, gx + gw // 2 + 1, gy + 2), fill=(*rib_c, 255))
            d.ellipse((gx + gw // 2 - 1, gy - 5, gx + gw // 2 + 7, gy + 2), fill=(*rib_c, 255))

        # 中景雪＆近景ふんわりボケ雪
        for fx, fy, fsz, fspd, fdrift in flakes_mid:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % 450
            _draw_sparkle(d, nx, ny, fsz, (248, 253, 255, 240))

        bokeh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bkd = ImageDraw.Draw(bokeh)
        for fx, fy, fsz, fspd, fdrift in flakes_bokeh:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % 460
            bkd.ellipse((nx, ny, nx + fsz, ny + fsz), fill=(255, 255, 255, 175))
        bokeh = bokeh.filter(ImageFilter.GaussianBlur(2))
        img.alpha_composite(bokeh)

        # フロストガラス風 上下HUDバー
        hud = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hud)
        hd.rounded_rectangle((18, 14, W - 18, 58), radius=10, fill=(10, 18, 42, 212), outline=(252, 220, 128, 245), width=2)
        hd.rounded_rectangle((18, 452, W - 18, 504), radius=10, fill=(10, 18, 42, 220), outline=(176, 232, 255, 245), width=2)
        img.alpha_composite(hud)
        d = ImageDraw.Draw(img)
        d.text((36, 36), _clean_text(f"Lv.{lv} {tree.stage_name}"), font=_font(18), fill=(255, 246, 202, 255), anchor="lm")
        d.text((W - 36, 36), f"オーナメント: {tree.ornaments}個 | 雪Lv.{tree.snow_power}", font=_font(16), fill=(182, 238, 255, 255), anchor="rm")
        d.text((36, 478), _clean_text(tree.last_log)[:44], font=_font(17), fill=(255, 255, 255, 255), anchor="lm")

        frames.append(img.convert("RGB").convert("P", palette=Image.Palette.ADAPTIVE, colors=192))

    out = io.BytesIO()
    frames[0].save(
        out,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=120,
        loop=0,
        optimize=True,
    )
    return out.getvalue()


def render_snowfall_banner_gif(guild_name: str) -> bytes:
    """オーロラ・月夜サンタ・温かい雪村・3層ボケ雪が舞うリッチな雪景色GIF（760x320・12フレーム）を生成する。"""
    W, H = 760, 320
    frames: list[Image.Image] = []
    rng = random.Random(hash(guild_name) & 0xFFFF)

    flakes_far = [(rng.randint(0, W - 4), rng.randint(0, H - 4), 2, rng.randint(10, 18), rng.randint(-4, 4)) for _ in range(70)]
    flakes_mid = [(rng.randint(0, W - 6), rng.randint(0, H - 6), 3, rng.randint(18, 28), rng.randint(-7, 7)) for _ in range(42)]
    flakes_bokeh = [(rng.randint(0, W - 12), rng.randint(0, H - 12), rng.choice((6, 8, 11)), rng.randint(24, 38), rng.randint(-10, 10)) for _ in range(28)]
    stars = [(rng.randint(16, W - 16), rng.randint(12, 165), rng.choice((2, 3, 4)), i) for i, _ in enumerate(range(38))]
    clean_g = _clean_text(guild_name)[:20] or "サーバー"

    # 静的ベース（冬空＋満月グロー＋森＋雪村コテージの温かい窓灯り）
    bg = Image.new("RGBA", (W, H), (8, 14, 38, 255))
    bd = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / H
        c = (int(6 + 20 * t), int(12 + 36 * t), int(38 + 68 * t), 255)
        bd.line((0, y, W, y), fill=c)

    # 満月と柔らかい光輪
    moon_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(moon_glow).ellipse((618, 12, 722, 116), fill=(255, 244, 184, 120))
    moon_glow = moon_glow.filter(ImageFilter.GaussianBlur(16))
    bg.alpha_composite(moon_glow)
    ImageDraw.Draw(bg).ellipse((642, 34, 698, 90), fill=(255, 250, 218, 255))

    # 左右の森シルエット
    for tx, th in ((42, 108), (88, 84), (132, 96), (628, 92), (674, 82), (718, 112)):
        for step in range(3):
            tw = 26 - step * 6
            yb = 264 - step * (th // 4)
            yt = yb - (th // 3 + 10)
            bd.polygon([(tx, yt), (tx - tw, yb), (tx + tw, yb)], fill=(14, 52, 58, 255))
            bd.line([(tx - tw + 4, yb - 2), (tx + tw - 4, yb - 2)], fill=(208, 236, 255, 180), width=2)

    # 雪原の丘
    bd.ellipse((-70, 242, 450, 365), fill=(202, 226, 250, 255))
    bd.ellipse((300, 236, 830, 365), fill=(228, 243, 255, 255))
    bd.rectangle((0, 272, W, H), fill=(228, 243, 255, 255))

    # 雪村の小さな家＆温かい窓の光
    win_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wgd = ImageDraw.Draw(win_glow)
    for hx, hy in ((164, 242), (558, 238)):
        bd.rectangle((hx, hy, hx + 34, hy + 26), fill=(36, 44, 72, 255))
        bd.polygon([(hx - 5, hy), (hx + 17, hy - 18), (hx + 39, hy)], fill=(226, 242, 255, 255))
        bd.rectangle((hx + 7, hy + 8, hx + 15, hy + 16), fill=(255, 220, 108, 255))
        bd.rectangle((hx + 20, hy + 8, hx + 28, hy + 16), fill=(255, 220, 108, 255))
        wgd.ellipse((hx - 6, hy - 4, hx + 40, hy + 34), fill=(255, 206, 88, 120))
    win_glow = win_glow.filter(ImageFilter.GaussianBlur(10))
    bg.alpha_composite(win_glow)

    for fidx in range(12):
        img = bg.copy()

        # ゆらめくソフトオーロラカーテン
        aur = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ad = ImageDraw.Draw(aur)
        sh = (fidx - 6) * 10
        ad.ellipse((40 + sh, -28, 620 + sh, 138), fill=(58, 234, 202, 62))
        ad.ellipse((150 - sh, 6, 650 - sh, 166), fill=(176, 114, 255, 54))
        aur = aur.filter(ImageFilter.GaussianBlur(22))
        img.alpha_composite(aur)

        d = ImageDraw.Draw(img)

        # きらめく十字星＆流れ星
        for sx, sy, sr, sidx in stars:
            if (sidx + fidx) % 4 != 0:
                _draw_sparkle(d, sx, sy, sr if (sidx + fidx) % 2 == 0 else max(1, sr - 1), (255, 250, 218, 240))
        if 2 <= fidx <= 6:
            stx = 120 + (fidx - 2) * 58
            sty = 28 + (fidx - 2) * 14
            d.line((stx - 32, sty - 8, stx, sty), fill=(255, 252, 224, 220), width=2)
            _draw_sparkle(d, stx, sty, 4, (255, 255, 255, 255))

        # 月夜を駆けるサンタとトナカイ
        _draw_sleigh(d, 70 + fidx * 54, 62 + (fidx % 3) * 2)

        # 遠景の細雪
        for fx, fy, fsz, fspd, fdrift in flakes_far:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % H
            d.rectangle((nx, ny, nx + fsz, ny + fsz), fill=(224, 242, 255, 190))

        # 中央フロストガラス・メッセージプレート（二重枠＋ドロップシャドウ文字）
        plate = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(plate)
        pd.rounded_rectangle((84, 88, W - 84, 222), radius=16, fill=(8, 16, 40, 202), outline=(252, 222, 134, 235), width=2)
        pd.rounded_rectangle((90, 94, W - 90, 216), radius=12, outline=(172, 230, 255, 165), width=1)
        img.alpha_composite(plate)
        d = ImageDraw.Draw(img)

        # プレート四隅の星飾り
        for cx, cy in ((104, 108), (W - 104, 108), (104, 202), (W - 104, 202)):
            _draw_sparkle(d, cx, cy, 4 if fidx % 2 == 0 else 3, (255, 232, 128, 255))

        t1 = f"{clean_g} に聖夜の雪が降っています"
        t2 = "Merry Christmas!  /xmas tree でツリーを飾ろう"
        d.text((W // 2 + 2, 136 + 2), t1, font=_font(24), fill=(4, 8, 24, 200), anchor="mm")
        d.text((W // 2, 136), t1, font=_font(24), fill=(255, 248, 210, 255), anchor="mm")
        d.text((W // 2 + 1, 180 + 1), t2, font=_font(17), fill=(4, 8, 24, 200), anchor="mm")
        d.text((W // 2, 180), t2, font=_font(17), fill=(182, 240, 255, 255), anchor="mm")

        # 中景キラキラ雪結晶
        for fx, fy, fsz, fspd, fdrift in flakes_mid:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % H
            _draw_sparkle(d, nx, ny, fsz, (248, 253, 255, 242))

        # 近景のふんわりボケ雪玉（立体感）
        bokeh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bkd = ImageDraw.Draw(bokeh)
        for fx, fy, fsz, fspd, fdrift in flakes_bokeh:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % H
            bkd.ellipse((nx, ny, nx + fsz, ny + fsz), fill=(255, 255, 255, 180))
        bokeh = bokeh.filter(ImageFilter.GaussianBlur(2))
        img.alpha_composite(bokeh)

        frames.append(img.convert("RGB").convert("P", palette=Image.Palette.ADAPTIVE, colors=192))

    out = io.BytesIO()
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:], duration=110, loop=0, optimize=True)
    return out.getvalue()
