"""参考画像の雰囲気に合わせたランクカードを描画する。"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    if TYPE_CHECKING:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont

from utils.ranks import (
    MAX_LEVEL,
    letter_rank,
    level_from_xp,
    progress_in_level,
    total_level,
)

logger = logging.getLogger(__name__)

CARD_W = 1280
CARD_H = 720
BG_PATH = Path(__file__).resolve().parent.parent / "assets" / "rank_card_bg.webp"

GOLD = (243, 212, 138, 255)
YELLOW_GREEN = (186, 230, 72, 255)
GOLD_SOFT = (214, 184, 112, 255)
WHITE = (246, 252, 248, 255)
MUTED = (190, 216, 206, 255)
PANEL = (6, 30, 38, 236)
PANEL_LINE = (168, 214, 190, 210)

# 文字ランクごとの基準色。同じランク内でもレベルが上がるほど次の色へ少し寄る。
_RANK_COLORS: dict[str, tuple[int, int, int]] = {
    "F": (168, 176, 186),
    "E": (196, 132, 78),
    "D": (64, 196, 118),
    "C": (46, 196, 214),
    "B": (78, 146, 255),
    "A": (176, 112, 255),
    "S": (243, 196, 72),
    "SS": (255, 138, 64),
    "SSS": (255, 86, 120),
    "EX": (255, 232, 150),
}
_RANK_START = {
    "F": 0,
    "E": 1,
    "D": 10,
    "C": 20,
    "B": 30,
    "A": 45,
    "S": 60,
    "SS": 75,
    "SSS": 90,
    "EX": 100,
}
_RANK_NEXT = {
    "F": "E",
    "E": "D",
    "D": "C",
    "C": "B",
    "B": "A",
    "A": "S",
    "S": "SS",
    "SS": "SSS",
    "SSS": "EX",
    "EX": "EX",
}


_RANK_TITLES = {
    "F": "見習いの旅人",
    "E": "駆け出しの冒険者",
    "D": "森を往く冒険者",
    "C": "風を読む冒険者",
    "B": "境界を越える者",
    "A": "星を追う冒険者",
    "S": "暁の先導者",
    "SS": "伝説の冒険者",
    "SSS": "境界の守護者",
    "EX": "至高の冒険者",
}


def rank_title(level: int) -> str:
    """総合ランクに応じた、名前の下の二つ名。"""
    return _RANK_TITLES[letter_rank(level)]


def level_color(level: int) -> tuple[int, int, int]:
    """レベルが上がるほど色が変わる。ランクが上がると色の系統も変わる。"""
    rank = letter_rank(level)
    base = _RANK_COLORS[rank]
    nxt_rank = _RANK_NEXT[rank]
    if nxt_rank == rank:
        return base
    start = _RANK_START[rank]
    end = _RANK_START[nxt_rank]
    span = max(1, end - start)
    t = 0.4 * max(0.0, min(1.0, (level - start) / span))
    nxt = _RANK_COLORS[nxt_rank]
    return tuple(int(base[i] * (1 - t) + nxt[i] * t) for i in range(3))


def _rgba(color: tuple[int, int, int], alpha: int = 255) -> tuple[int, int, int, int]:
    return (color[0], color[1], color[2], alpha)


def _lighten(color: tuple[int, int, int], amount: float = 0.35) -> tuple[int, int, int]:
    return tuple(int(c + (255 - c) * amount) for c in color)

FONT_SERIF = Path(r"C:\Windows\Fonts\yumindb.ttf")
FONT_JP_BOLD = Path(r"C:\Windows\Fonts\YuGothB.ttc")
FONT_JP = Path(r"C:\Windows\Fonts\YuGothM.ttc")
FONT_LATIN = Path(r"C:\Windows\Fonts\timesbd.ttf")


@dataclass(frozen=True)
class RankCardSpec:
    username: str
    guild_name: str
    avatar: bytes | None
    chat_xp: int
    vc_xp: int
    message_count: int
    vc_minutes: int


_FONT_CACHE: dict[tuple[str, int, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
_PREPARED_BG: Image.Image | None = None


def _font(path: Path, size: int, index: int = 0) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (str(path), size, index)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        if path.suffix.lower() == ".ttc":
            font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.truetype(
                str(path), size=size, index=index
            )
        else:
            font = ImageFont.truetype(str(path), size=size)
    except OSError:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    path: Path,
    max_width: int,
    start: int,
    minimum: int = 14,
    index: int = 0,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = start
    while size > minimum:
        font = _font(path, size, index)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 2
    return _font(path, minimum, index)


def _shadow_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int, int],
    anchor: str = "lt",
) -> None:
    x, y = xy
    draw.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, 150), anchor=anchor)
    draw.text((x, y), text, font=font, fill=fill, anchor=anchor)


def _fallback_bg() -> Image.Image:
    strip = Image.new("RGB", (1, CARD_H))
    for y in range(CARD_H):
        t = y / max(1, CARD_H - 1)
        strip.putpixel((0, y), (int(10 + 18 * t), int(36 + 22 * (1 - t)), int(44 + 8 * t)))
    bg = strip.resize((CARD_W, CARD_H)).convert("RGBA")
    glow = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    draw.ellipse((-180, 40, 620, 680), fill=(40, 110, 90, 90))
    draw.ellipse((780, -120, 1400, 280), fill=(70, 120, 160, 70))
    return Image.alpha_composite(bg, glow)


def _load_background() -> Image.Image:
    if not BG_PATH.exists():
        return _fallback_bg()
    try:
        with Image.open(BG_PATH) as raw:
            raw.draft("RGB", (CARD_W, CARD_H))
            image = raw.convert("RGBA")
        scale = max(CARD_W / image.width, CARD_H / image.height)
        resized = image.resize(
            (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
            Image.Resampling.LANCZOS,
        )
        left = (resized.width - CARD_W) // 2
        top = (resized.height - CARD_H) // 2
        return resized.crop((left, top, left + CARD_W, top + CARD_H))
    except OSError:
        logger.exception("ランクカードの背景を読み込めませんでした")
        return _fallback_bg()


def _veil(base: Image.Image) -> None:
    """右側と下側の元テキストを隠し、新しい表示を載せられるようにする。"""
    mask = Image.new("L", (CARD_W, 1), 0)
    for x in range(CARD_W):
        if x < 430:
            alpha = 0
        elif x < 560:
            alpha = int(242 * (x - 430) / 130)
        else:
            alpha = 242
        mask.putpixel((x, 0), alpha)
    veil = Image.new("RGBA", (CARD_W, CARD_H), (4, 20, 28, 255))
    veil.putalpha(mask.resize((CARD_W, CARD_H)))
    base.alpha_composite(veil)

    bottom = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(bottom)
    draw.rectangle((0, 628, CARD_W, CARD_H), fill=(3, 16, 22, 230))
    base.alpha_composite(bottom)

    # 左下の元の TOTAL RANK を隠す
    cover = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    ImageDraw.Draw(cover).rounded_rectangle((16, 528, 372, 712), radius=22, fill=(3, 14, 20, 255))
    base.alpha_composite(cover)


def _panel(
    base: Image.Image,
    box: tuple[int, int, int, int],
    accent: tuple[int, int, int],
) -> None:
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle(box, radius=26, fill=PANEL, outline=_rgba(accent, 220), width=2)
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(
        (x0 + 3, y0 + 3, x1 - 3, y1 - 3),
        radius=23,
        outline=_rgba(accent, 90),
        width=1,
    )
    base.alpha_composite(layer)


def _bar(
    base: Image.Image,
    box: tuple[int, int, int, int],
    ratio: float,
    start: tuple[int, int, int],
    end: tuple[int, int, int],
) -> None:
    x0, y0, x1, y1 = box
    height = y1 - y0
    width = x1 - x0
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle(box, radius=height // 2, fill=(255, 255, 255, 36))
    ratio = max(0.0, min(1.0, ratio))
    fill_w = int(width * ratio)
    if fill_w > 0:
        fill_w = max(height, fill_w)
        fill_w = min(width, fill_w)
        gradient = Image.new("RGBA", (fill_w, height))
        pixels = gradient.load()
        for x in range(fill_w):
            t = x / max(1, fill_w - 1)
            color = tuple(int(start[i] * (1 - t) + end[i] * t) for i in range(3)) + (255,)
            for y in range(height):
                pixels[x, y] = color
        mask = Image.new("L", (fill_w, height), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, fill_w - 1, height - 1), radius=height // 2, fill=255
        )
        layer.paste(gradient, (x0, y0), mask)
        glow = layer.filter(ImageFilter.GaussianBlur(4))
        base.alpha_composite(glow)
    base.alpha_composite(layer)


def _avatar(
    base: Image.Image,
    avatar: bytes | None,
    username: str,
    center: tuple[int, int],
    accent: tuple[int, int, int],
) -> None:
    size = 108
    cx, cy = center
    x = cx - size // 2
    y = cy - size // 2
    ring = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(ring)
    draw.ellipse((x - 6, y - 6, x + size + 5, y + size + 5), outline=_rgba(accent), width=4)
    draw.ellipse((x - 10, y - 10, x + size + 9, y + size + 9), outline=_rgba(accent, 140), width=2)
    base.alpha_composite(ring)

    face = Image.new("RGBA", (size, size), (18, 48, 56, 255))
    if avatar:
        try:
            with Image.open(io.BytesIO(avatar)) as raw:
                face = raw.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        except OSError:
            face = Image.new("RGBA", (size, size), (18, 48, 56, 255))
    if not avatar:
        draw_face = ImageDraw.Draw(face)
        initial = (username.strip()[:1] or "?").upper()
        font = _font(FONT_JP_BOLD, 48)
        draw_face.text((size // 2, size // 2), initial, font=font, fill=_rgba(accent), anchor="mm")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    face.putalpha(mask)
    base.alpha_composite(face, (x, y))


def _icon_headphone(
    draw: ImageDraw.ImageDraw, x: int, y: int, accent: tuple[int, int, int, int]
) -> None:
    draw.arc((x, y, x + 28, y + 28), 200, 340, fill=accent, width=3)
    draw.rounded_rectangle((x - 2, y + 12, x + 8, y + 26), radius=3, fill=accent)
    draw.rounded_rectangle((x + 20, y + 12, x + 30, y + 26), radius=3, fill=accent)


def _icon_chat(
    draw: ImageDraw.ImageDraw, x: int, y: int, accent: tuple[int, int, int, int]
) -> None:
    draw.rounded_rectangle((x, y, x + 30, y + 22), radius=6, outline=accent, width=3)
    draw.polygon([(x + 8, y + 20), (x + 14, y + 20), (x + 6, y + 30)], fill=accent)


def _icon_clock(draw: ImageDraw.ImageDraw, x: int, y: int) -> None:
    draw.ellipse((x, y, x + 18, y + 18), outline=MUTED, width=2)
    draw.line((x + 9, y + 4, x + 9, y + 10), fill=MUTED, width=2)
    draw.line((x + 9, y + 10, x + 14, y + 12), fill=MUTED, width=2)


def _format_vc_time(minutes: int) -> str:
    minutes = max(0, int(minutes))
    if minutes < 60:
        return f"{minutes}分"
    hours, rest = divmod(minutes, 60)
    if rest == 0:
        return f"{hours}時間"
    return f"{hours}時間{rest}分"


def _rank_panel(
    base: Image.Image,
    box: tuple[int, int, int, int],
    *,
    kind: str,
    xp: int,
    stat_label: str,
    stat_value: str,
) -> None:
    x0, y0, x1, y1 = box
    level = level_from_xp(xp)
    rank = letter_rank(level)
    accent = level_color(level)
    accent_rgba = _rgba(accent)
    _panel(base, box, accent)
    draw = ImageDraw.Draw(base)
    _into, need = progress_in_level(xp)[1:]
    ratio = 1.0 if need <= 0 else _into / need

    if kind == "vc":
        _icon_headphone(draw, x0 + 22, y0 + 22, accent_rgba)
        title = "VC RANK"
    else:
        _icon_chat(draw, x0 + 22, y0 + 20, accent_rgba)
        title = "TEXT RANK"

    title_font = _font(FONT_LATIN, 16)
    draw.text((x0 + 62, y0 + 18), title, font=title_font, fill=MUTED)

    rank_font = _font(FONT_LATIN, 46)
    _shadow_text(draw, (x0 + 58, y0 + 40), f"{rank} RANK", rank_font, accent_rgba)

    level_font = _font(FONT_LATIN, 28)
    _shadow_text(draw, (x0 + 340, y0 + 58), f"Lv. {level}", level_font, WHITE, anchor="lm")

    _icon_clock(draw, x1 - 168, y0 + 28)
    label_font = _font(FONT_JP, 16)
    value_font = _font(FONT_JP_BOLD, 22)
    draw.text((x1 - 144, y0 + 26), stat_label, font=label_font, fill=MUTED)
    draw.text((x1 - 28, y0 + 52), stat_value, font=value_font, fill=WHITE, anchor="ra")

    _bar(
        base,
        (x0 + 24, y1 - 42, x1 - 168, y1 - 24),
        ratio,
        accent,
        _lighten(accent),
    )
    xp_font = _font(FONT_LATIN, 16)
    if need <= 0:
        xp_text = "MAX"
    else:
        xp_text = f"{_into:,} / {need:,}"
    draw.text((x1 - 24, y1 - 33), xp_text, font=xp_font, fill=WHITE, anchor="rm")


def _prepared_background() -> Image.Image:
    """背景の読み込みと下地処理は一度だけ行い、描画のたびに複製する。"""
    global _PREPARED_BG
    if _PREPARED_BG is None:
        prepared = _load_background()
        _veil(prepared)
        _PREPARED_BG = prepared
    return _PREPARED_BG.copy()


def render_rank_card(spec: RankCardSpec) -> bytes:
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow (PIL) がインストールされていません。")
    base = _prepared_background()
    draw = ImageDraw.Draw(base)

    guild = (spec.guild_name or "SERVER").replace("\n", " ").strip() or "SERVER"
    username = (spec.username or "USERNAME").replace("\n", " ").strip() or "USERNAME"

    chat_level = level_from_xp(spec.chat_xp)
    vc_level = level_from_xp(spec.vc_xp)
    overall = total_level(chat_level, vc_level)
    overall_color = level_color(overall)
    overall_rgba = _rgba(overall_color)

    title_font = _fit_font(draw, guild, FONT_SERIF, 700, 52, 28)
    _shadow_text(draw, (900, 46), guild, title_font, GOLD, anchor="ma")
    sub_font = _font(FONT_LATIN, 15)
    draw.text((900, 108), "BEYOND THE BOUNDARY", font=sub_font, fill=_rgba(overall_color, 220), anchor="ma")

    _avatar(base, spec.avatar, username, (590, 196), overall_color)
    name_font = _fit_font(draw, username, FONT_JP_BOLD, 500, 36, 20)
    _shadow_text(draw, (668, 176), username, name_font, WHITE)
    role = rank_title(overall)
    role_font = _fit_font(draw, role, FONT_JP, 500, 18, 14)
    draw.text((668, 220), role, font=role_font, fill=overall_rgba)

    _rank_panel(
        base,
        (500, 268, 1236, 424),
        kind="vc",
        xp=spec.vc_xp,
        stat_label="通話時間",
        stat_value=_format_vc_time(spec.vc_minutes),
    )
    _rank_panel(
        base,
        (500, 444, 1236, 600),
        kind="text",
        xp=spec.chat_xp,
        stat_label="メッセージ数",
        stat_value=f"{spec.message_count:,}",
    )

    overall_rank = letter_rank(overall)
    total_font = _font(FONT_LATIN, 20)
    draw.text((194, 568), "TOTAL RANK", font=total_font, fill=MUTED, anchor="ma")
    total_size = 52 if len(overall_rank) <= 2 else 40
    _shadow_text(
        draw,
        (194, 612),
        f"{overall_rank} RANK",
        _font(FONT_LATIN, total_size),
        overall_rgba,
        anchor="ma",
    )

    footer_font = _fit_font(draw, guild, FONT_SERIF, 280, 22, 14)
    draw.text((640, 676), guild, font=footer_font, fill=GOLD, anchor="mm")
    tag_font = _font(FONT_LATIN, 13)
    draw.text(
        (1248, 690),
        "CONNECT YOUR WORLD. CREATE YOUR OWN STORY.",
        font=tag_font,
        fill=_rgba(overall_color, 220),
        anchor="rs",
    )

    # 枠
    frame = ImageDraw.Draw(base)
    frame.rounded_rectangle(
        (8, 8, CARD_W - 9, CARD_H - 9),
        radius=18,
        outline=GOLD,
        width=2,
    )

    out = io.BytesIO()
    base.convert("RGB").save(out, format="PNG", compress_level=3)
    return out.getvalue()


if __name__ == "__main__":
    preview = render_rank_card(
        RankCardSpec(
            username="USERNAME",
            guild_name="りすたーと。",
            avatar=None,
            chat_xp=18000,
            vc_xp=12000,
            message_count=12840,
            vc_minutes=86 * 60,
        )
    )
    dest = Path(__file__).resolve().parent.parent / "data" / "rank_card_preview.png"
    dest.write_bytes(preview)
    print(dest)
