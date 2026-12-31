"""年末年始（感謝カード・年賀状・お年玉・寄せ書きボード・年越しカウントダウン）ロジック＆画像生成。"""

from __future__ import annotations

import io
import math
import random
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw

from utils.fonts import FONT_JP, FONT_JP_BOLD, FONT_SERIF, load_font
from utils.pets import DATA_DIR

JST = timezone(timedelta(hours=9))
NEWYEAR_DB = DATA_DIR / "newyear_event.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS newyear_otoshidama (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    year INTEGER NOT NULL,
    fortune TEXT NOT NULL,
    coins INTEGER NOT NULL,
    claimed_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id, year)
);
CREATE TABLE IF NOT EXISTS newyear_countdowns (
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    target_year INTEGER NOT NULL,
    posted INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    PRIMARY KEY (guild_id, channel_id, target_year)
);
CREATE TABLE IF NOT EXISTS newyear_board_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    thanks TEXT NOT NULL,
    resolution TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""

FORTUNES: list[tuple[str, int, str, int]] = [
    ("🌟 超大吉", 3000, "星々の祝福が降り注ぐ最高の1年！願いが次々と叶います！", 10),
    ("🎍 大吉", 2200, "運気絶好調！素敵な出会いと楽しい思い出がいっぱいの一年に！", 25),
    ("✨ 中吉", 1600, "穏やかで充実した1年。チャレンジしたことが実を結びます！", 35),
    ("🌸 小吉", 1200, "小さな幸せが毎日積み重なるあたたかい1年になります！", 20),
    ("🍀 吉", 1000, "マイペースに進めば大丈夫！仲間との絆がさらに深まります！", 10),
]


def current_event_year(now: datetime | None = None) -> int:
    """12月は翌年（新年）、1月は当年を返す。"""
    dt = now or datetime.now(JST)
    return dt.year + 1 if dt.month == 12 else dt.year


def next_new_year_jst(now: datetime | None = None) -> datetime:
    dt = now or datetime.now(JST)
    target_year = dt.year + 1
    return datetime(target_year, 1, 1, 0, 0, 0, tzinfo=JST)


def roll_fortune() -> tuple[str, int, str]:
    weights = [f[3] for f in FORTUNES]
    chosen = random.choices(FORTUNES, weights=weights, k=1)[0]
    return chosen[0], chosen[1], chosen[2]


def _clean_text(text: str) -> str:
    """Pillow 描画で豆腐(□)になりやすい絵文字・異体字セレクタを除去する。"""
    cleaned = "".join(
        ch for ch in text
        if ord(ch) < 0x10000 and not (0x2600 <= ord(ch) <= 0x27BF) and ord(ch) not in (0xFE0E, 0xFE0F, 0x200D)
    )
    return cleaned.strip() or " "


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int, max_lines: int = 5) -> list[str]:
    lines: list[str] = []
    for para in text.splitlines():
        para = para.strip()
        if not para:
            if lines and len(lines) < max_lines:
                lines.append("")
            continue
        cur = ""
        for ch in para:
            cand = cur + ch
            if draw.textlength(cand, font=font) <= max_width:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = ch
                if len(lines) >= max_lines:
                    break
        if cur and len(lines) < max_lines:
            lines.append(cur)
        if len(lines) >= max_lines:
            break
    return lines[:max_lines]


def _draw_starburst(draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int, color: tuple[int, int, int, int]) -> None:
    for deg in range(0, 360, 30):
        rad = math.radians(deg)
        r_in = radius * 0.25
        x0 = cx + int(math.cos(rad) * r_in)
        y0 = cy + int(math.sin(rad) * r_in)
        x1 = cx + int(math.cos(rad) * radius)
        y1 = cy + int(math.sin(rad) * radius)
        draw.line([(x0, y0), (x1, y1)], fill=color, width=2)


def render_newyear_card(
    sender_name: str,
    receiver_name: str,
    message: str,
    *,
    style: str = "thanks",
    guild_name: str = "りすたーと。",
    year: int | None = None,
) -> bytes:
    """和風×星空デザインの感謝カード・年賀状 PNG を生成する。"""
    w, h = 1000, 620
    ev_year = year or current_event_year()
    is_nengajo = style == "nengajo"

    # 背景グラデーション（年賀状は深紅×金、感謝カードは夜空藍×金）
    img = Image.new("RGBA", (w, h))
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        if is_nengajo:
            r = int(78 + (138 - 78) * t)
            g = int(16 + (34 - 16) * t)
            b = int(28 + (42 - 28) * t)
        else:
            r = int(14 + (38 - 14) * t)
            g = int(22 + (46 - 22) * t)
            b = int(56 + (86 - 56) * t)
        for x in range(w):
            px[x, y] = (r, g, b, 255)

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # 初日の出・満月グロー
    sun_color = (255, 200, 96, 55) if is_nengajo else (255, 232, 150, 48)
    od.ellipse((w - 280, -80, w + 80, 280), fill=sun_color)
    od.ellipse((w - 210, -20, w + 10, 200), fill=(255, 224, 130, 80))

    # 花火＆星屑装飾
    rng = random.Random(hash((sender_name, receiver_name, style)) & 0xFFFFFFFF)
    for _ in range(55):
        sx = rng.randint(30, w - 30)
        sy = rng.randint(30, h - 30)
        sr = rng.choice([1, 2, 2, 3])
        alpha = rng.randint(90, 210)
        od.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 240, 190, alpha))

    _draw_starburst(od, 120, 110, 42, (255, 215, 110, 135))
    _draw_starburst(od, 880, 505, 36, (255, 180, 130, 125))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    gold = (246, 212, 126, 255)
    cream = (255, 248, 234, 255)
    soft_gold = (232, 196, 120, 230)

    # 二重の金枠
    draw.rounded_rectangle((22, 22, w - 23, h - 23), radius=22, outline=gold, width=4)
    draw.rounded_rectangle((34, 34, w - 35, h - 35), radius=16, outline=(246, 212, 126, 140), width=2)

    # タイトル
    title_font = load_font(FONT_SERIF, 44)
    sub_font = load_font(FONT_JP_BOLD, 20)
    to_font = load_font(FONT_JP_BOLD, 28)
    body_font = load_font(FONT_JP, 26)
    foot_font = load_font(FONT_JP_BOLD, 22)

    if is_nengajo:
        title = f"謹賀新年 {ev_year}"
        subtitle = "あけましておめでとうございます・今年もよろしくお願いします"
    else:
        title = "今年もありがとうございました"
        subtitle = f"来年もよろしくお願いします — {ev_year}年へ"

    draw.text((w // 2 + 2, 74), title, font=title_font, fill=(0, 0, 0, 150), anchor="mm")
    draw.text((w // 2, 72), title, font=title_font, fill=gold, anchor="mm")
    draw.text((w // 2, 118), subtitle, font=sub_font, fill=soft_gold, anchor="mm")

    # メッセージ枠
    card_box = (72, 156, w - 72, h - 108)
    panel = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    pd.rounded_rectangle(card_box, radius=18, fill=(10, 14, 28, 165), outline=(246, 212, 126, 175), width=2)
    img = Image.alpha_composite(img, panel)
    draw = ImageDraw.Draw(img)

    recv = _clean_text(receiver_name)[:24]
    send = _clean_text(sender_name)[:24]
    msg = _clean_text(message)[:220]
    gname = _clean_text(guild_name)[:24]

    draw.text((104, 184), f"To. {recv} さんへ", font=to_font, fill=gold, anchor="lt")
    lines = _wrap_text(draw, msg, body_font, max_width=w - 210, max_lines=6)
    y = 236
    for ln in lines:
        draw.text((108, y), ln, font=body_font, fill=cream, anchor="lt")
        y += 40

    draw.text((w - 104, h - 126), f"From. {send}", font=foot_font, fill=gold, anchor="rb")
    draw.text((w // 2, h - 64), f"{gname}  HAPPY NEW YEAR {ev_year}", font=sub_font, fill=soft_gold, anchor="mm")

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", compress_level=3)
    return out.getvalue()


def render_happy_newyear_banner(year: int, *, guild_name: str = "りすたーと。") -> bytes:
    """0:00 年越しお祝い用の『謹賀新年』バナーPNGを生成する。"""
    return render_newyear_card(
        sender_name=f"{guild_name} 一同",
        receiver_name="サーバーのみなさま",
        message=f"昨年はたくさんの思い出をありがとうございました！\n{year}年も『{guild_name}』で楽しく過ごしましょう！\n本年もどうぞよろしくお願いいたします。",
        style="nengajo",
        guild_name=guild_name,
        year=year,
    )


class NewYearStore:
    def __init__(self, path: Path = NEWYEAR_DB) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def claim_otoshidama(self, guild_id: int, user_id: int, year: int) -> tuple[bool, str, int, str]:
        """(初回受け取り成功か, 運勢, コイン数, メッセージ)"""
        with self._lock:
            row = self._conn.execute(
                "SELECT fortune, coins FROM newyear_otoshidama WHERE guild_id = ? AND user_id = ? AND year = ?",
                (guild_id, user_id, year),
            ).fetchone()
            if row is not None:
                return False, str(row[0]), int(row[1]), ""
            fortune, coins, msg = roll_fortune()
            self._conn.execute(
                """
                INSERT INTO newyear_otoshidama (guild_id, user_id, year, fortune, coins, claimed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (guild_id, user_id, year, fortune, coins, time.time()),
            )
            self._conn.commit()
        return True, fortune, coins, msg

    def register_countdown(self, guild_id: int, channel_id: int, target_year: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO newyear_countdowns (guild_id, channel_id, target_year, posted, created_at)
                VALUES (?, ?, ?, 0, ?)
                ON CONFLICT(guild_id, channel_id, target_year) DO UPDATE SET posted = 0
                """,
                (guild_id, channel_id, target_year, time.time()),
            )
            self._conn.commit()

    def due_countdowns(self, current_year: int) -> list[tuple[int, int, int]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT guild_id, channel_id, target_year FROM newyear_countdowns WHERE posted = 0 AND target_year <= ?",
                (current_year,),
            ).fetchall()
        return [(int(r[0]), int(r[1]), int(r[2])) for r in rows]

    def mark_countdown_posted(self, guild_id: int, channel_id: int, target_year: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE newyear_countdowns SET posted = 1 WHERE guild_id = ? AND channel_id = ? AND target_year = ?",
                (guild_id, channel_id, target_year),
            )
            self._conn.commit()

    def add_board_post(self, guild_id: int, user_id: int, thanks: str, resolution: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO newyear_board_posts (guild_id, user_id, thanks, resolution, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (guild_id, user_id, thanks, resolution, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)
