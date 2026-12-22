"""ペットのドット絵。レベルが上がるたびに少しずつ大きく表示する。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "pets"
SPRITE_SIZE = 160
MAX_LEVEL = 50
BABY_PX = 80
ADULT_PX = 288

BACKGROUNDS = {
    "dog": ((255, 236, 214, 255), (232, 196, 150, 255)),
    "cat": ((255, 232, 214, 255), (232, 176, 140, 255)),
    "fox": ((255, 228, 196, 255), (214, 140, 86, 255)),
    "owl": ((214, 224, 236, 255), (120, 140, 168, 255)),
}

SPECIES_KEYS = ("dog", "cat", "fox", "owl")


def sprite_path(species: str) -> Path:
    key = species if species in SPECIES_KEYS else "dog"
    return ASSET_DIR / f"{key}.png"


def sprite_image(species: str) -> Image.Image:
    path = sprite_path(species)
    if not path.exists():
        raise FileNotFoundError(f"pet sprite missing: {path}")
    image = Image.open(path).convert("RGBA")
    if image.size != (SPRITE_SIZE, SPRITE_SIZE):
        image = image.resize((SPRITE_SIZE, SPRITE_SIZE), Image.Resampling.NEAREST)
    return image


def ensure_sprite_files() -> None:
    missing = [key for key in SPECIES_KEYS if not (ASSET_DIR / f"{key}.png").exists()]
    if missing:
        raise FileNotFoundError(f"pet sprites missing: {', '.join(missing)}")


def _card_background(species: str, width: int, height: int) -> Image.Image:
    top, bottom = BACKGROUNDS.get(species, BACKGROUNDS["dog"])
    image = Image.new("RGBA", (width, height), top)
    pixels = image.load()
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(4))
        for x in range(width):
            pixels[x, y] = color
    return image


def display_size(level: int) -> int:
    level = max(1, min(MAX_LEVEL, int(level)))
    return BABY_PX + (ADULT_PX - BABY_PX) * (level - 1) // (MAX_LEVEL - 1)


def render_pet_image(species: str, level: int) -> bytes:
    ensure_sprite_files()
    key = species if species in SPECIES_KEYS else "dog"
    size = display_size(level)
    sprite = sprite_image(key)
    grown = sprite.resize((size, size), Image.Resampling.NEAREST)
    pad = 16
    width = grown.width + pad * 2
    height = grown.height + pad * 2
    canvas = _card_background(key, width, height)
    foot_y = pad + grown.height - max(6, size // 24)
    for y in range(foot_y, min(height - 4, foot_y + max(4, size // 40))):
        for x in range(pad + grown.width // 6, pad + grown.width - grown.width // 6):
            r, g, b, a = canvas.getpixel((x, y))
            canvas.putpixel((x, y), (max(0, r - 28), max(0, g - 24), max(0, b - 18), a))
    canvas.paste(grown, (pad, pad), grown)
    output = io.BytesIO()
    canvas.save(output, format="PNG", compress_level=3)
    return output.getvalue()
