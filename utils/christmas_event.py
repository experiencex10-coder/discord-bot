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

from PIL import Image, ImageDraw, ImageFont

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
"""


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
