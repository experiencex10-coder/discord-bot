"""クリスマスカードに、送り主のアイコンと To / From を載せる。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CARD_PATH = Path(__file__).resolve().parent.parent / "assets" / "christmas_card.webp"
FONT_JP_BOLD = Path(r"C:\Windows\Fonts\YuGothB.ttc")
FONT_JP = Path(r"C:\Windows\Fonts\YuGothM.ttc")

AVATAR_CENTER = (727, 133)
AVATAR_RADIUS = 40
NAME_BOX = (786, 124, 970, 160)
TO_BOX = (476, 300, 936, 330)
MESSAGE_BOX = (476, 332, 936, 428)
FROM_BOX = (700, 422, 946, 468)
MESSAGE_RULES = (361, 391, 421)
MESSAGE_LEFT = 504
MESSAGE_RIGHT = 900
MESSAGE_FONT_SIZE = 17

CREAM = (255, 244, 220, 255)
GOLD = (243, 212, 138, 255)
WHITE = (248, 252, 250, 255)

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
_CARD_BG: Image.Image | None = None


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (str(path), size)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        if path.suffix.lower() == ".ttc":
            font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.truetype(
                str(path), size=size, index=0
            )
        else:
            font = ImageFont.truetype(str(path), size=size)
    except OSError:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _card_bg() -> Image.Image:
    global _CARD_BG
    if _CARD_BG is None:
        _CARD_BG = Image.open(CARD_PATH).convert("RGBA")
    return _CARD_BG.copy()


def _row_fill(image: Image.Image, y: int, sample_x: int) -> tuple[int, int, int, int]:
    pixels = image.load()
    width, height = image.size
    samples: list[tuple[int, int, int, int]] = []
    for x in range(max(0, sample_x - 10), min(width, sample_x + 11)):
        if 0 <= y < height:
            pixel = pixels[x, y]
            if pixel[0] + pixel[1] + pixel[2] < 280:
                samples.append(pixel)
    if not samples:
        return (24, 48, 56, 255)
    samples.sort(key=lambda p: p[0] + p[1] + p[2])
    return samples[len(samples) // 2]


def _cover_box(image: Image.Image, box: tuple[int, int, int, int], sample_x: int) -> None:
    draw = ImageDraw.Draw(image)
    x0, y0, x1, y1 = box
    for y in range(y0, y1):
        draw.line((x0, y, x1, y), fill=_row_fill(image, y, sample_x))


def _erase_message_text(image: Image.Image) -> None:
    pixels = image.load()
    width, height = image.size
    bands = ((336, 358), (365, 388), (394, 418))
    for y0, y1 in bands:
        for y in range(y0, y1):
            if y in MESSAGE_RULES:
                continue
            fill = _row_fill(image, y, 880)
            for x in range(476, min(width, 910)):
                if y >= height:
                    continue
                r, g, b, _a = pixels[x, y]
                if r + g + b >= 360:
                    pixels[x, y] = fill


def message_lines(message: str) -> list[str] | None:
    image = Image.new("RGB", (8, 8))
    draw = ImageDraw.Draw(image)
    font = _font(FONT_JP, MESSAGE_FONT_SIZE)
    max_width = MESSAGE_RIGHT - MESSAGE_LEFT
    lines = _wrap_text(draw, message, font, max_width, 4)
    if len(lines) > len(MESSAGE_RULES):
        return None
    if any(draw.textlength(line, font=font) > max_width for line in lines):
        return None
    return lines


def _cover_name(image: Image.Image, box: tuple[int, int, int, int]) -> None:
    pixels = image.load()
    x0, y0, x1, y1 = box
    width, height = image.size
    for y in range(max(0, y0), min(height, y1)):
        fill = _row_fill(image, y, 960)
        for x in range(max(0, x0), min(width, x1)):
            r, g, b, _a = pixels[x, y]
            if r + g + b >= 280:
                pixels[x, y] = fill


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
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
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
    image = _card_bg()
    _paste_avatar(image, avatar_bytes)
    _cover_name(image, NAME_BOX)
    _cover_box(image, TO_BOX, 880)
    _erase_message_text(image)
    _cover_box(image, FROM_BOX, 880)

    draw = ImageDraw.Draw(image)
    name_font = _fit_font(draw, sender_name, FONT_JP_BOLD, NAME_BOX[2] - NAME_BOX[0], 28, 16)
    draw.text((NAME_BOX[0], 132), sender_name, font=name_font, fill=WHITE)

    to_text = f"To: {recipient_name}"
    to_font = _fit_font(draw, to_text, FONT_JP_BOLD, TO_BOX[2] - TO_BOX[0], 22, 14)
    draw.text((TO_BOX[0] + 28, TO_BOX[1] + 4), to_text, font=to_font, fill=CREAM)

    message_font = _font(FONT_JP, MESSAGE_FONT_SIZE)
    lines = message_lines(message) or []
    for line, rule_y in zip(lines, MESSAGE_RULES):
        bbox = draw.textbbox((0, 0), line, font=message_font)
        text_h = bbox[3] - bbox[1]
        y = rule_y - 5 - text_h - bbox[1]
        draw.text((MESSAGE_LEFT, y), line, font=message_font, fill=WHITE)

    from_text = f"From: {sender_name}"
    from_font = _fit_font(draw, from_text, FONT_JP_BOLD, FROM_BOX[2] - FROM_BOX[0], 20, 13)
    from_width = draw.textlength(from_text, font=from_font)
    draw.text((FROM_BOX[2] - from_width - 8, FROM_BOX[1] + 10), from_text, font=from_font, fill=GOLD)

    output = io.BytesIO()
    image.convert("RGB").save(output, format="PNG", compress_level=3)
    return output.getvalue()
