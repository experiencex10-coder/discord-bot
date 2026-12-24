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


def render_xmas_tree_gif(tree: TreeState) -> bytes:
    """雪が降り電飾がきらめくサーバークリスマスツリーのアニメーションGIF（640x460）を生成する。"""
    W, H = 640, 460
    frames: list[Image.Image] = []
    lv = tree.level

    # 固定の雪粒シード（フレームごとに下に移動＆左右にゆらぐ）
    flake_count = min(140, 42 + tree.snow_power * 11)
    rng = random.Random(20261224 + tree.guild_id % 997)
    flakes = [
        (rng.randint(0, W - 4), rng.randint(0, H - 4), rng.choice((2, 3, 4)), rng.randint(18, 38), rng.randint(-6, 6))
        for _ in range(flake_count)
    ]

    # ツリー上のオーナメント候補座標
    orn_spots = [
        (320, 165), (295, 195), (345, 195), (275, 232), (320, 226), (365, 232),
        (258, 268), (298, 265), (342, 265), (382, 268), (242, 304), (282, 302),
        (320, 298), (358, 302), (398, 304), (268, 206), (372, 206), (250, 286),
        (390, 286), (320, 184),
    ]
    orn_colors = [
        (242, 54, 72), (255, 214, 72), (82, 216, 255), (255, 118, 198), (120, 246, 152),
    ]
    visible_orns = min(len(orn_spots), max(2, tree.ornaments + 2))

    for fidx in range(8):
        img = Image.new("RGBA", (W, H), (12, 18, 44, 255))
        d = ImageDraw.Draw(img)

        # 夜空グラデーション
        for y in range(340):
            t = y / 340
            c = (int(10 + 18 * t), int(16 + 34 * t), int(46 + 58 * t), 255)
            d.line((0, y, W, y), fill=c)

        # 半透明オーロラ（Lv3以上で輝く）
        if lv >= 3:
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            shift = (fidx - 4) * 6
            od.ellipse((80 + shift, 24, 560 + shift, 145), fill=(68, 224, 196, 42))
            od.ellipse((150 - shift, 44, 490 - shift, 160), fill=(186, 118, 255, 36))
            img.alpha_composite(ov)
            d = ImageDraw.Draw(img)

        # 満月
        d.ellipse((520, 62, 578, 120), fill=(255, 248, 204, 255))

        # 雪原の丘
        d.ellipse((-80, 310, 420, 450), fill=(214, 232, 252, 255))
        d.ellipse((240, 305, 740, 450), fill=(228, 242, 255, 255))
        d.rectangle((0, 355, W, H), fill=(228, 242, 255, 255))

        # ツリーの幹
        d.rectangle((302, 310, 338, 356), fill=(108, 64, 34, 255), outline=(64, 36, 18, 255), width=2)

        # クリスマスツリー本体（4段）
        tiers = (
            (112, 322, 248),
            (92, 274, 204),
            (72, 228, 162),
            (50, 184, 122),
        )
        for idx, (tw, y_bot, y_top) in enumerate(tiers):
            green = (22, 108 + idx * 14, 58 + idx * 6, 255)
            d.polygon([(320, y_top), (320 - tw, y_bot), (320 + tw, y_bot)], fill=green, outline=(14, 72, 38, 255))
            # 枝先の積雪ハイライト
            d.line([(320 - tw + 6, y_bot - 2), (320 + tw - 6, y_bot - 2)], fill=(224, 242, 255, 210), width=4)

        # 頂上の星（点滅アニメーション）
        star_r = 14 if fidx % 2 == 0 else 17
        star_col = (255, 234, 96, 255) if fidx % 2 == 0 else (255, 252, 186, 255)
        if lv >= 4:
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(ov).ellipse((320 - 30, 114 - 30, 320 + 30, 114 + 30), fill=(255, 232, 108, 72))
            img.alpha_composite(ov)
            d = ImageDraw.Draw(img)
        d.polygon(
            [(320, 114 - star_r), (320 + star_r // 2, 114), (320, 114 + star_r), (320 - star_r // 2, 114)],
            fill=star_col,
        )
        d.polygon(
            [(320 - star_r, 114), (320, 114 - star_r // 2), (320 + star_r, 114), (320, 114 + star_r // 2)],
            fill=star_col,
        )

        # オーナメント＆点滅イルミネーション
        for i in range(visible_orns):
            ox, oy = orn_spots[i]
            col = orn_colors[(i + (fidx // 2 if lv >= 3 else 0)) % len(orn_colors)]
            r = 6 if (i + fidx) % 2 == 0 else 5
            d.ellipse((ox - r, oy - r, ox + r, oy + r), fill=(*col, 255), outline=(255, 255, 255, 220))

        # ツリー下のプレゼント箱（Lvに応じて増加）
        gifts = [
            (242, 332, 36, 28, (224, 48, 66), (255, 224, 88)),
            (366, 330, 38, 30, (62, 166, 238), (255, 255, 255)),
            (200, 338, 30, 24, (74, 198, 112), (242, 54, 72)),
            (412, 336, 32, 26, (246, 178, 56), (224, 48, 66)),
        ]
        for gx, gy, gw, gh, box_c, rib_c in gifts[: min(4, lv)]:
            d.rectangle((gx, gy, gx + gw, gy + gh), fill=(*box_c, 255), outline=(42, 26, 26, 255), width=2)
            d.rectangle((gx + gw // 2 - 3, gy, gx + gw // 2 + 3, gy + gh), fill=(*rib_c, 255))
            d.rectangle((gx, gy + gh // 2 - 3, gx + gw, gy + gh // 2 + 3), fill=(*rib_c, 255))

        # 舞い降りる雪
        for fx, fy, fsz, fspd, fdrift in flakes:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % 380
            d.rectangle((nx, ny, nx + fsz, ny + fsz), fill=(246, 252, 255, 235))

        # 上部HUDバー
        d.rounded_rectangle((16, 12, W - 16, 54), radius=8, fill=(14, 20, 42, 226), outline=(248, 214, 126, 255), width=2)
        d.text((32, 33), _clean_text(f"Lv.{lv} {tree.stage_name}"), font=_font(17), fill=(255, 244, 198, 255), anchor="lm")
        d.text((W - 32, 33), f"オーナメント: {tree.ornaments}個 | 雪Lv.{tree.snow_power}", font=_font(15), fill=(178, 236, 255, 255), anchor="rm")

        # 下部メッセージバー
        d.rounded_rectangle((16, 396, W - 16, 446), radius=8, fill=(14, 20, 42, 232), outline=(176, 228, 255, 255), width=2)
        d.text((32, 421), _clean_text(tree.last_log)[:40], font=_font(16), fill=(255, 255, 255, 255), anchor="lm")

        frames.append(img.convert("RGB").convert("P", palette=Image.Palette.ADAPTIVE, colors=128))

    out = io.BytesIO()
    frames[0].save(
        out,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=150,
        loop=0,
        optimize=True,
    )
    return out.getvalue()


def render_snowfall_banner_gif(guild_name: str) -> bytes:
    """サーバー全体に雪が降る幻想的なアニメーションGIF（640x240）を生成する。"""
    W, H = 640, 240
    frames: list[Image.Image] = []
    rng = random.Random(hash(guild_name) & 0xFFFF)
    flakes = [
        (rng.randint(0, W - 4), rng.randint(0, H - 4), rng.choice((2, 3, 4, 5)), rng.randint(16, 34), rng.randint(-8, 8))
        for _ in range(110)
    ]
    clean_g = _clean_text(guild_name)[:20] or "サーバー"

    for fidx in range(8):
        img = Image.new("RGBA", (W, H), (14, 24, 58, 255))
        d = ImageDraw.Draw(img)
        for y in range(H):
            t = y / H
            c = (int(12 + 26 * t), int(22 + 44 * t), int(56 + 68 * t), 255)
            d.line((0, y, W, y), fill=c)
        d.rectangle((0, 198, W, H), fill=(228, 242, 255, 255))
        for fx, fy, fsz, fspd, fdrift in flakes:
            nx = (fx + fidx * fdrift) % W
            ny = (fy + fidx * fspd) % H
            d.rectangle((nx, ny, nx + fsz, ny + fsz), fill=(246, 252, 255, 240))
        d.rounded_rectangle((46, 62, W - 46, 168), radius=12, fill=(12, 18, 42, 208), outline=(182, 232, 255, 255), width=2)
        d.text((W // 2, 98), f"{clean_g} に聖夜の雪が降っています", font=_font(22), fill=(255, 246, 206, 255), anchor="mm")
        d.text((W // 2, 136), "Merry Christmas!  /xmas tree でツリーを飾ろう", font=_font(16), fill=(182, 238, 255, 255), anchor="mm")
        frames.append(img.convert("RGB").convert("P", palette=Image.Palette.ADAPTIVE, colors=128))

    out = io.BytesIO()
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:], duration=140, loop=0, optimize=True)
    return out.getvalue()
