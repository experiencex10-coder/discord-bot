"""年賀状カード（旧クリスマスカード）に、送り主のアイコンと To / From・メッセージを載せる。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from utils.fonts import FONT_JP, FONT_JP_BOLD, load_font

CARD_PATH = Path(__file__).resolve().parent.parent / "assets" / "newyear_card.webp"

# 1280x720 年賀状テンプレートの実測座標
AVATAR_CENTER = (711, 157)
AVATAR_RADIUS = 44
NAME_BOX = (776, 158, 1020, 196)
TO_BOX = (696, 286, 1148, 322)
FROM_BOX = (960, 526, 1154, 562)
MESSAGE_RULES = (395, 443, 492)
MESSAGE_BANDS = (
    (352, 392),
    (400, 440),
    (448, 489),
)
MESSAGE_LEFT = 704
MESSAGE_RIGHT = 1138
MESSAGE_FONT_SIZE = 23

CREAM = (255, 244, 220, 255)
GOLD = (243, 212, 138, 255)
WHITE = (248, 252, 250, 255)

_CARD_BG: Image.Image | None = None


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return load_font(path, size)


def _card_bg() -> Image.Image:
    global _CARD_BG
    if _CARD_BG is None:
        _CARD_BG = Image.open(CARD_PATH).convert("RGBA")
    return _CARD_BG.copy()


def _lerp_pixel(
    start: tuple[int, int, int, int],
    end: tuple[int, int, int, int],
    t: float,
) -> tuple[int, int, int, int]:
    return tuple(int(start[i] + (end[i] - start[i]) * t) for i in range(4))


def _erase_rect_vertical(image: Image.Image, box: tuple[int, int, int, int]) -> None:
    """矩形内を上下端の背景色で滑らかに補間して元テキストを消去する。"""
    pixels = image.load()
    w, h = image.size
    x0, y0, x1, y1 = max(0, box[0]), max(1, box[1]), min(w - 1, box[2]), min(h - 2, box[3])
    top_y = y0 - 1
    bot_y = y1 + 1
    span = max(1, bot_y - top_y)
    for y in range(y0, y1 + 1):
        t = (y - top_y) / span
        for x in range(x0, x1 + 1):
            pixels[x, y] = _lerp_pixel(pixels[x, top_y], pixels[x, bot_y], t)


def _erase_rect_horizontal(image: Image.Image, box: tuple[int, int, int, int]) -> None:
    """矩形内を左右端の背景色で滑らかに補間して元テキストを消去する。"""
    pixels = image.load()
    w, h = image.size
    x0, y0, x1, y1 = max(1, box[0]), max(0, box[1]), min(w - 2, box[2]), min(h - 1, box[3])
    left_x = x0 - 1
    right_x = x1 + 1
    span = max(1, right_x - left_x)
    for y in range(y0, y1 + 1):
        lp = pixels[left_x, y]
        rp = pixels[right_x, y]
        for x in range(x0, x1 + 1):
            pixels[x, y] = _lerp_pixel(lp, rp, (x - left_x) / span)


def _clean_text(text: str) -> str:
    cleaned = "".join(
        ch for ch in text
        if ord(ch) < 0x10000 and not (0x2600 <= ord(ch) <= 0x27BF) and ord(ch) not in (0xFE0E, 0xFE0F, 0x200D)
    )
    return cleaned.strip() or " "


def message_lines(message: str) -> list[str] | None:
    image = Image.new("RGB", (8, 8))
    draw = ImageDraw.Draw(image)
    font = _font(FONT_JP, MESSAGE_FONT_SIZE)
    max_width = MESSAGE_RIGHT - MESSAGE_LEFT
    lines = _wrap_text(draw, _clean_text(message), font, max_width, 4)
    if len(lines) > len(MESSAGE_RULES):
        return None
    if any(draw.textlength(line, font=font) > max_width for line in lines):
        return None
    return lines


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    path: Path,
    max_width: int,
    start: int,
    minimum: int,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for size in range(start, minimum - 1, -1):
        font = _font(path, size)
        if draw.textlength(text, font=font) <= max_width:
            return font
    return _font(path, minimum)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        current = ""
        for char in paragraph:
            trial = current + char
            if current and draw.textlength(trial, font=font) > max_width:
                lines.append(current)
                current = char
                if len(lines) >= max_lines:
                    return lines
            else:
                current = trial
        lines.append(current)
        if len(lines) >= max_lines:
            return lines[:max_lines]
    return lines[:max_lines]


def _paste_avatar(image: Image.Image, avatar_bytes: bytes | None) -> None:
    if not avatar_bytes:
        return
    try:
        avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
    except OSError:
        return
    size = AVATAR_RADIUS * 2
    avatar = avatar.resize((size, size), Image.Resampling.LANCZOS)
    scale = 4
    mask = Image.new("L", (size * scale, size * scale), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * scale - 1, size * scale - 1), fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    x = AVATAR_CENTER[0] - AVATAR_RADIUS
    y = AVATAR_CENTER[1] - AVATAR_RADIUS
    image.paste(avatar, (x, y), mask)


def render_christmas_card(
    *,
    sender_name: str,
    recipient_name: str,
    message: str,
    avatar_bytes: bytes | None,
) -> bytes:
    """年賀状カード画像を生成する（互換性のため関数名を維持）。"""
    image = _card_bg()
    _paste_avatar(image, avatar_bytes)

    # 元テンプレートの文字部分を背景補間で綺麗に消去
    _erase_rect_vertical(image, NAME_BOX)
    _erase_rect_vertical(image, (TO_BOX[0], TO_BOX[1], 985, TO_BOX[3]))
    for y0, y1 in MESSAGE_BANDS:
        _erase_rect_vertical(image, (MESSAGE_LEFT - 6, y0, MESSAGE_RIGHT + 8, y1))
    _erase_rect_horizontal(image, FROM_BOX)

    draw = ImageDraw.Draw(image)
    sender = _clean_text(sender_name)[:20]
    recipient = _clean_text(recipient_name)[:22]

    # 上部 FROM / 送り主名
    name_font = _fit_font(draw, sender, FONT_JP_BOLD, NAME_BOX[2] - NAME_BOX[0], 28, 16)
    draw.text((NAME_BOX[0] + 4, (NAME_BOX[1] + NAME_BOX[3]) // 2), sender, font=name_font, fill=WHITE, anchor="lm")

    # To: 宛先
    to_label = "To: "
    to_font = _fit_font(
        draw,
        to_label + recipient,
        FONT_JP_BOLD,
        TO_BOX[2] - TO_BOX[0] - 16,
        24,
        15,
    )
    label_w = draw.textlength(to_label, font=to_font)
    to_y = (TO_BOX[1] + TO_BOX[3]) // 2
    draw.text((TO_BOX[0] + 8, to_y), to_label, font=to_font, fill=GOLD, anchor="lm")
    draw.text((TO_BOX[0] + 8 + label_w, to_y), recipient, font=to_font, fill=WHITE, anchor="lm")

    # 本文（最大3行・罫線の少し上に配置）
    message_font = _font(FONT_JP, MESSAGE_FONT_SIZE)
    lines = message_lines(message) or []
    for line, rule_y in zip(lines, MESSAGE_RULES):
        draw.text((MESSAGE_LEFT, rule_y - 9), line, font=message_font, fill=WHITE, anchor="lb")

    # 右下 From: 送り主名
    from_label = "From: "
    from_font = _fit_font(
        draw,
        from_label + sender,
        FONT_JP_BOLD,
        FROM_BOX[2] - FROM_BOX[0] - 4,
        22,
        14,
    )
    fl_w = draw.textlength(from_label, font=from_font)
    fn_w = draw.textlength(sender, font=from_font)
    from_x = FROM_BOX[2] - 6 - fl_w - fn_w
    from_y = (FROM_BOX[1] + FROM_BOX[3]) // 2
    draw.text((from_x, from_y), from_label, font=from_font, fill=GOLD, anchor="lm")
    draw.text((from_x + fl_w, from_y), sender, font=from_font, fill=WHITE, anchor="lm")

    output = io.BytesIO()
    image.convert("RGB").save(output, format="PNG", compress_level=3)
    return output.getvalue()
