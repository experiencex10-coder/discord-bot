"""ペットのドット絵。進化図の3段階で姿が変わる。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from utils.pets import FORM_NAMES, evolution_stage

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "pets"
SPRITE_SIZE = 256
STAGE_PX = {1: 150, 2: 190, 3: 250}

SPECIES_KEYS = ("dog", "cat", "fox", "owl")
CHART_ORDER = ("dog", "cat", "owl", "fox")
SPECIES_LABELS = {
    "dog": "犬",
    "cat": "猫",
    "fox": "キツネ",
    "owl": "フクロウ",
}
SPECIES_SUB = {
    "dog": "ドッグ",
    "cat": "キャット",
    "fox": "フォックス",
    "owl": "オウル",
}
FONT_JP_BOLD = Path(r"C:\Windows\Fonts\YuGothB.ttc")
FONT_JP = Path(r"C:\Windows\Fonts\YuGothM.ttc")


def sprite_path(species: str, level: int = 1) -> Path:
    key = species if species in SPECIES_KEYS else "dog"
    stage = evolution_stage(level)
    path = ASSET_DIR / f"{key}_lv{stage}.png"
    if path.exists():
        return path
    return ASSET_DIR / f"{key}.png"


def sprite_image(species: str, level: int = 1) -> Image.Image:
    path = sprite_path(species, level)
    if not path.exists():
        raise FileNotFoundError(f"pet sprite missing: {path}")
    image = Image.open(path).convert("RGBA")
    if image.size != (SPRITE_SIZE, SPRITE_SIZE):
        image = image.resize((SPRITE_SIZE, SPRITE_SIZE), Image.Resampling.NEAREST)
    return image


def ensure_sprite_files() -> None:
    missing = [
        f"{key}_lv{level}.png"
        for key in SPECIES_KEYS
        for level in (1, 2, 3)
        if not (ASSET_DIR / f"{key}_lv{level}.png").exists()
    ]
    if missing:
        raise FileNotFoundError(f"pet sprites missing: {', '.join(missing)}")


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(path), size=size, index=0)
    except OSError:
        try:
            return ImageFont.truetype(str(path), size=size)
        except OSError:
            return ImageFont.load_default()


def _fit_sprite(species: str, level: int, box: int) -> Image.Image:
    sprite = sprite_image(species, level)
    sprite.thumbnail((box, box), Image.Resampling.NEAREST)
    canvas = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    canvas.paste(sprite, ((box - sprite.width) // 2, box - sprite.height), sprite)
    return canvas


def _night_background(width: int, height: int, *, moon: bool = True) -> Image.Image:
    image = Image.new("RGBA", (width, height), (10, 22, 58, 255))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(1, height - 1)
        color = (
            int(8 + 18 * t),
            int(18 + 28 * t),
            int(52 + 20 * t),
            255,
        )
        draw.line((0, y, width, y), fill=color)
    if moon:
        draw.ellipse((width - 118, 18, width - 38, 98), fill=(236, 232, 196, 255))
        draw.ellipse((width - 96, 28, width - 48, 78), fill=(18, 32, 72, 255))
    stars = (
        (40, 28), (90, 54), (150, 22), (210, 46), (280, 18),
        (360, 40), (430, 24), (510, 50), (590, 20), (670, 44),
        (740, 26), (80, 120), (760, 140), (30, 240), (780, 260),
        (50, 400), (770, 430), (40, 560), (760, 580),
        (18, 18), (width - 24, height - 22), (22, height - 28),
    )
    for x, y in stars:
        if 0 <= x < width - 2 and 0 <= y < height - 2:
            draw.ellipse((x, y, x + 2, y + 2), fill=(255, 244, 196, 220))
    return image


def render_species_board() -> bytes:
    """選択パネル用。最初の姿だけを並べる。"""
    ensure_sprite_files()
    width, height = 980, 420
    canvas = _night_background(width, height)
    draw = ImageDraw.Draw(canvas)
    title_font = _font(FONT_JP_BOLD, 34)
    sub_font = _font(FONT_JP, 18)
    label_font = _font(FONT_JP_BOLD, 18)
    name_font = _font(FONT_JP_BOLD, 22)
    draw.text((width // 2, 22), "りすたーと。", font=title_font, fill=(186, 230, 170, 255), anchor="mt")
    draw.text((width // 2, 62), "ペットを選ぶ", font=sub_font, fill=(232, 214, 150, 255), anchor="mt")

    grass_y = 300
    draw.rectangle((16, grass_y, width - 16, height - 18), fill=(28, 78, 46, 255))
    for gx in range(24, width - 24, 18):
        draw.polygon(
            ((gx, grass_y + 12), (gx + 6, grass_y - 8), (gx + 12, grass_y + 12)),
            fill=(46, 120, 62, 255),
        )

    box = 168
    gap = 28
    total = box * 4 + gap * 3
    start_x = (width - total) // 2
    for index, key in enumerate(CHART_ORDER):
        x = start_x + index * (box + gap)
        sprite = _fit_sprite(key, 1, box)
        canvas.paste(sprite, (x, grass_y - box + 8), sprite)
        form = FORM_NAMES[key][0]
        draw.text((x + box // 2, 328), SPECIES_LABELS[key], font=name_font, fill=(255, 236, 196, 255), anchor="mm")
        tag = f"Lv.1 {form}"
        tw = int(draw.textlength(tag, font=label_font)) + 18
        tx = x + box // 2
        draw.rounded_rectangle(
            (tx - tw // 2, 348, tx + tw // 2, 376),
            radius=8,
            fill=(18, 28, 48, 230),
            outline=(212, 176, 86, 255),
        )
        draw.text((tx, 362), tag, font=label_font, fill=(255, 236, 196, 255), anchor="mm")

    output = io.BytesIO()
    canvas.save(output, format="PNG", compress_level=3)
    return output.getvalue()


def render_pet_image(species: str, level: int) -> bytes:
    ensure_sprite_files()
    key = species if species in SPECIES_KEYS else "dog"
    pet_level = max(1, int(level))
    stage = evolution_stage(pet_level)
    size = STAGE_PX[stage]
    sprite = _fit_sprite(key, pet_level, size)
    pad = 18
    width = size + pad * 2
    height = size + pad * 2 + 28
    canvas = _night_background(width, height, moon=False)
    canvas.paste(sprite, (pad, pad), sprite)
    draw = ImageDraw.Draw(canvas)
    form = FORM_NAMES[key][stage - 1]
    font = _font(FONT_JP_BOLD, 18)
    draw.text((width // 2, height - 16), f"Lv.{pet_level} {form}", font=font, fill=(255, 236, 196, 255), anchor="mm")
    output = io.BytesIO()
    canvas.save(output, format="PNG", compress_level=3)
    return output.getvalue()
