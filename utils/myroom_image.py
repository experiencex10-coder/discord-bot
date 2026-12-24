"""マイルームの見た目を描く。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from utils.myroom import FLOORS, ITEMS, SLOT_XY, SLOTS, THEME_LOOKS, WALLPAPERS
from utils.pet_image import dressed_sprite

FONT_JP_BOLD = Path(r"C:\Windows\Fonts\YuGothB.ttc")
FONT_JP = Path(r"C:\Windows\Fonts\YuGothM.ttc")

WALL_COLORS = {
    "cream": {"wall": (232, 214, 186), "wall_side": (214, 190, 158), "trim": (120, 86, 58), "sky": (168, 206, 214)},
    "stripe": {"wall": (236, 220, 198), "wall_side": (214, 196, 170), "trim": (132, 98, 70), "sky": (176, 210, 220)},
    "floral": {"wall": (248, 214, 226), "wall_side": (232, 186, 206), "trim": (176, 96, 128), "sky": (255, 214, 230)},
    "nightsky": {"wall": (54, 62, 92), "wall_side": (40, 46, 72), "trim": (212, 184, 120), "sky": (28, 34, 62)},
    "woodpanel": {"wall": (214, 176, 132), "wall_side": (188, 148, 106), "trim": (92, 60, 38), "sky": (186, 214, 196)},
    "mint": {"wall": (198, 230, 214), "wall_side": (168, 206, 188), "trim": (72, 120, 104), "sky": (176, 220, 214)},
    "sakura": {"wall": (250, 220, 228), "wall_side": (236, 190, 204), "trim": (168, 92, 118), "sky": (255, 228, 236)},
    "damask": {"wall": (92, 48, 72), "wall_side": (72, 36, 56), "trim": (220, 186, 120), "sky": (48, 28, 52)},
}

FLOOR_COLORS = {
    "wood": {"floor": (196, 154, 108), "floor_line": (176, 132, 88)},
    "lightwood": {"floor": (220, 186, 140), "floor_line": (196, 158, 112)},
    "carpet": {"floor": (214, 150, 168), "floor_line": (190, 124, 146)},
    "tatami": {"floor": (186, 196, 120), "floor_line": (150, 160, 88)},
    "nighttile": {"floor": (62, 70, 98), "floor_line": (48, 54, 80)},
    "marble": {"floor": (226, 226, 232), "floor_line": (188, 190, 200)},
    "parquet": {"floor": (168, 112, 70), "floor_line": (132, 84, 50)},
}

SLOT_POS = {
    "左奥": (168, 248),
    "中央奥": (320, 236),
    "右奥": (472, 248),
    "窓辺": (320, 210),
    "左中": (200, 300),
    "右中": (440, 300),
    "左手前": (150, 360),
    "中央": (320, 330),
    "右手前": (490, 360),
    "左壁": (118, 300),
    "右壁": (522, 300),
    "入口": (320, 400),
}

KIND_COLORS = {
    "bed": (120, 168, 214),
    "sofa": (214, 120, 120),
    "table": (168, 120, 72),
    "stool": (176, 128, 84),
    "shelf": (140, 100, 68),
    "plant": (72, 150, 88),
    "cushion": (214, 140, 160),
    "clock": (210, 180, 110),
    "painting": (120, 150, 190),
    "mirror": (190, 210, 220),
    "rug": (196, 96, 120),
    "candle": (236, 196, 120),
    "lamp": (232, 196, 96),
    "chandelier": (230, 206, 130),
    "screen": (70, 78, 96),
    "speaker": (80, 84, 96),
    "tank": (80, 170, 196),
    "fireplace": (168, 88, 64),
    "piano": (36, 36, 42),
}

ITEM_TINT = {
    "canopy": (186, 150, 210),
    "loveseat": (232, 150, 168),
    "velvet": (128, 48, 78),
    "desk": (150, 108, 70),
    "dining": (156, 108, 68),
    "marbletable": (210, 210, 218),
    "bookshelf": (132, 92, 60),
    "wardrobe": (168, 124, 86),
    "goldcabinet": (196, 156, 72),
    "vase": (220, 140, 160),
    "floorlamp": (220, 176, 88),
    "pc": (70, 78, 96),
    "tv": (48, 52, 64),
    "moonbed": (120, 140, 210),
    "starlamp": (240, 220, 120),
    "nighttree": (232, 150, 180),
    "crystal": (150, 210, 230),
    "petbed": (186, 150, 120),
}


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def _kind(item_id: str) -> str:
    return str(ITEMS.get(item_id, {}).get("kind", "decor"))


def _color(item_id: str) -> tuple[int, int, int]:
    if item_id in ITEM_TINT:
        return ITEM_TINT[item_id]
    return KIND_COLORS.get(_kind(item_id), (160, 160, 160))


def _draw_item(draw: ImageDraw.ImageDraw, item_id: str, x: int, y: int) -> None:
    color = _color(item_id)
    kind = _kind(item_id)
    if kind == "bed":
        draw.rounded_rectangle((x - 46, y - 18, x + 46, y + 22), radius=8, fill=color)
        draw.rounded_rectangle((x - 40, y - 28, x - 8, y - 8), radius=6, fill=(236, 236, 244))
        if item_id in {"canopy", "moonbed"}:
            draw.polygon([(x - 48, y - 18), (x, y - 48), (x + 48, y - 18)], outline=(240, 230, 210))
            draw.line((x - 48, y - 18, x - 48, y + 18), fill=(220, 200, 170), width=3)
            draw.line((x + 48, y - 18, x + 48, y + 18), fill=(220, 200, 170), width=3)
        if item_id == "moonbed":
            draw.ellipse((x + 18, y - 30, x + 34, y - 14), fill=(244, 247, 255))
    elif kind == "sofa":
        back = tuple(max(0, c - 28) for c in color)
        draw.rounded_rectangle((x - 42, y - 16, x + 42, y + 20), radius=10, fill=color)
        draw.rounded_rectangle((x - 42, y - 28, x + 42, y - 8), radius=8, fill=back)
    elif kind == "table":
        draw.ellipse((x - 34, y - 10, x + 34, y + 16), fill=color)
        draw.rectangle((x - 4, y + 10, x + 4, y + 28), fill=(120, 84, 50))
        if item_id == "pc":
            pass
    elif kind == "stool":
        draw.ellipse((x - 16, y - 8, x + 16, y + 8), fill=color)
        draw.rectangle((x - 3, y + 6, x + 3, y + 24), fill=(120, 84, 50))
    elif kind == "shelf":
        draw.rectangle((x - 28, y - 30, x + 28, y + 24), fill=color)
        draw.line((x - 28, y - 10, x + 28, y - 10), fill=(90, 64, 42), width=3)
        draw.line((x - 28, y + 8, x + 28, y + 8), fill=(90, 64, 42), width=3)
        if item_id == "goldcabinet":
            draw.rectangle((x - 28, y - 30, x + 28, y + 24), outline=(236, 206, 120), width=3)
    elif kind == "plant":
        pot = (150, 96, 64) if item_id != "crystal" else (180, 210, 220)
        draw.rectangle((x - 10, y + 6, x + 10, y + 26), fill=pot)
        draw.ellipse((x - 22, y - 22, x + 22, y + 12), fill=color)
        if item_id == "crystal":
            draw.polygon([(x, y - 34), (x + 12, y - 8), (x - 12, y - 8)], fill=(210, 240, 250))
        if item_id == "vase":
            draw.ellipse((x - 8, y - 28, x + 8, y - 12), fill=(232, 120, 150))
    elif kind == "cushion":
        draw.ellipse((x - 22, y - 12, x + 22, y + 16), fill=color)
    elif kind == "clock":
        draw.ellipse((x - 16, y - 16, x + 16, y + 16), fill=color, outline=(90, 70, 40), width=3)
        draw.line((x, y, x, y - 10), fill=(60, 50, 40), width=2)
        draw.line((x, y, x + 8, y + 4), fill=(60, 50, 40), width=2)
    elif kind == "painting":
        draw.rectangle((x - 24, y - 28, x + 24, y + 8), fill=(90, 64, 42))
        draw.rectangle((x - 18, y - 22, x + 18, y + 2), fill=color)
    elif kind == "mirror":
        draw.ellipse((x - 16, y - 28, x + 16, y + 12), fill=color, outline=(180, 150, 90), width=3)
    elif kind == "rug":
        draw.ellipse((x - 48, y - 16, x + 48, y + 22), fill=color)
    elif kind == "candle":
        draw.rectangle((x - 6, y - 4, x + 6, y + 20), fill=(236, 220, 180))
        draw.ellipse((x - 5, y - 16, x + 5, y - 4), fill=color)
    elif kind == "lamp":
        draw.polygon([(x - 16, y - 8), (x + 16, y - 8), (x + 10, y - 28), (x - 10, y - 28)], fill=color)
        pole = 34 if item_id == "floorlamp" else 22
        draw.rectangle((x - 3, y - 8, x + 3, y + pole), fill=(120, 96, 64))
        if item_id == "starlamp":
            draw.ellipse((x - 6, y - 36, x + 6, y - 24), fill=(255, 244, 180))
    elif kind == "chandelier":
        draw.line((x, y - 40, x, y - 18), fill=(220, 190, 110), width=3)
        draw.ellipse((x - 22, y - 22, x + 22, y - 6), outline=color, width=3)
        for dx in (-16, 0, 16):
            draw.ellipse((x + dx - 4, y - 10, x + dx + 4, y - 2), fill=(255, 236, 170))
    elif kind == "screen":
        draw.rounded_rectangle((x - 32, y - 28, x + 32, y + 10), radius=4, fill=color)
        glow = (90, 210, 180) if item_id == "pc" else (80, 140, 210)
        draw.rectangle((x - 24, y - 22, x + 24, y + 4), fill=glow)
        draw.rectangle((x - 8, y + 10, x + 8, y + 20), fill=(90, 90, 100))
    elif kind == "speaker":
        draw.rounded_rectangle((x - 14, y - 24, x + 14, y + 22), radius=4, fill=color)
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=(40, 42, 50))
    elif kind == "tank":
        draw.rounded_rectangle((x - 30, y - 24, x + 30, y + 22), radius=6, fill=color)
        draw.ellipse((x - 10, y - 6, x + 8, y + 10), fill=(240, 180, 80))
    elif kind == "fireplace":
        draw.rectangle((x - 30, y - 24, x + 30, y + 24), fill=(120, 78, 58))
        draw.rectangle((x - 18, y - 8, x + 18, y + 20), fill=(40, 28, 24))
        draw.polygon([(x - 8, y + 16), (x, y - 4), (x + 8, y + 16)], fill=(240, 140, 60))
    elif kind == "piano":
        draw.polygon([(x - 40, y - 8), (x + 36, y - 18), (x + 40, y + 10), (x - 36, y + 18)], fill=color)
        draw.rectangle((x - 28, y + 2, x + 24, y + 10), fill=(236, 236, 240))
        draw.rectangle((x - 30, y + 16, x - 24, y + 28), fill=(30, 30, 34))
        draw.rectangle((x + 22, y + 12, x + 28, y + 26), fill=(30, 30, 34))
    else:
        draw.rounded_rectangle((x - 24, y - 18, x + 24, y + 18), radius=6, fill=color)


def _resolve_look(theme: str, wallpaper: str | None, floor: str | None) -> tuple[str, str]:
    look = THEME_LOOKS.get(theme, THEME_LOOKS["natural"])
    wall = wallpaper if wallpaper in WALLPAPERS else look[0]
    fl = floor if floor in FLOORS else look[1]
    return wall, fl


def render_room_image(
    *,
    title: str,
    theme: str,
    placements: dict[str, str] | list[dict],
    pet_species: str | None = None,
    pet_level: int = 1,
    pet_accessories: tuple[str, ...] | list[str] | None = None,
    pair_pet_species: str | None = None,
    pair_pet_level: int = 1,
    pair_pet_accessories: tuple[str, ...] | list[str] | None = None,
    wallpaper: str | None = None,
    floor: str | None = None,
) -> bytes:
    wall_key, floor_key = _resolve_look(theme, wallpaper, floor)
    wall = WALL_COLORS[wall_key]
    fl = FLOOR_COLORS[floor_key]
    image = Image.new("RGB", (640, 480), wall["sky"])
    draw = ImageDraw.Draw(image)

    draw.polygon([(40, 90), (320, 40), (600, 90), (600, 250), (320, 300), (40, 250)], fill=wall["wall"])
    draw.polygon([(40, 90), (40, 250), (320, 300), (320, 140)], fill=wall["wall_side"])
    if wall_key == "stripe":
        for i in range(8):
            x = 70 + i * 64
            draw.line((x, 100, x - 20, 250), fill=wall["wall_side"], width=8)
    elif wall_key == "floral":
        for px, py in ((120, 150), (200, 180), (430, 150), (510, 180), (280, 130)):
            draw.ellipse((px, py, px + 10, py + 10), fill=(232, 140, 170))
    elif wall_key == "nightsky":
        for px, py in ((90, 120), (150, 160), (470, 118), (530, 168), (250, 110), (390, 124)):
            draw.ellipse((px, py, px + 3, py + 3), fill=(244, 247, 255))
    elif wall_key == "sakura":
        for px, py in ((110, 148), (190, 176), (450, 150), (520, 182)):
            draw.ellipse((px, py, px + 8, py + 8), fill=(236, 150, 176))
    elif wall_key == "damask":
        for px, py in ((130, 150), (210, 180), (430, 150), (510, 180)):
            draw.polygon([(px, py + 8), (px + 8, py), (px + 16, py + 8), (px + 8, py + 16)], fill=(220, 186, 120))
    elif wall_key == "woodpanel":
        for i in range(5):
            y = 120 + i * 28
            draw.line((60, y, 580, y + 6), fill=wall["wall_side"], width=2)

    draw.polygon([(40, 250), (320, 300), (600, 250), (600, 430), (320, 470), (40, 430)], fill=fl["floor"])
    if floor_key == "tatami":
        for i in range(4):
            y = 280 + i * 36
            draw.rectangle((70, y, 300, y + 28), outline=fl["floor_line"], width=2)
            draw.rectangle((340, y, 570, y + 28), outline=fl["floor_line"], width=2)
    elif floor_key == "marble":
        draw.line((80, 300, 280, 430), fill=fl["floor_line"], width=2)
        draw.line((360, 290, 540, 440), fill=fl["floor_line"], width=2)
        draw.line((200, 270, 420, 450), fill=(210, 210, 218), width=2)
    elif floor_key == "parquet":
        for i in range(7):
            y = 268 + i * 24
            draw.line((60, y, 580, y + 8), fill=fl["floor_line"], width=2)
            draw.line((80 + i * 20, 270, 140 + i * 20, 450), fill=fl["floor_line"], width=1)
    elif floor_key == "carpet":
        draw.ellipse((140, 300, 500, 430), fill=(196, 120, 148))
    else:
        for i in range(6):
            y = 270 + i * 28
            draw.line((60, y, 580, y + 8), fill=fl["floor_line"], width=2)

    draw.rectangle((250, 70, 390, 170), outline=wall["trim"], width=6)
    draw.rectangle((258, 78, 382, 162), fill=wall["sky"])
    draw.line((320, 78, 320, 162), fill=wall["trim"], width=3)
    draw.line((258, 120, 382, 120), fill=wall["trim"], width=3)

    font_title = _font(FONT_JP_BOLD, 28)
    font_small = _font(FONT_JP, 16)
    draw.rounded_rectangle((18, 14, 622, 52), radius=10, fill=(255, 255, 255))
    draw.text((32, 20), title[:18], font=font_title, fill=(70, 50, 40))
    look_name = f"{WALLPAPERS[wall_key]['name']} / {FLOORS[floor_key]['name']}"
    draw.text((400, 24), look_name, font=font_small, fill=(110, 80, 70))

    drawn: list[tuple[str, int, int]] = []
    if isinstance(placements, dict):
        for slot in list(SLOTS) + [key for key in placements if key not in SLOTS]:
            item_id = placements.get(slot)
            if not item_id:
                continue
            if slot in SLOT_POS:
                x, y = SLOT_POS[slot]
            else:
                px, py = SLOT_XY.get(slot, (50.0, 68.0))
                x, y = int(px / 100 * 640), int(py / 100 * 480)
            drawn.append((item_id, x, y))
    else:
        for item in placements:
            item_id = str(item.get("item_id", ""))
            x = int(float(item.get("x", 50)) / 100 * 640)
            y = int(float(item.get("y", 68)) / 100 * 480)
            drawn.append((item_id, x, y))
    for item_id, x, y in drawn:
        _draw_item(draw, item_id, x, y)
        label = str(ITEMS.get(item_id, {}).get("name", item_id))
        draw.text((x - 28, y + 28), label, font=font_small, fill=(50, 40, 36))

    def paste_pet(
        species: str,
        level: int,
        box: tuple[int, int],
        accessories: tuple[str, ...] | list[str] | None = None,
    ) -> None:
        try:
            sprite = dressed_sprite(species, level, accessories)
        except FileNotFoundError:
            return
        sprite = sprite.resize((96, 96), Image.Resampling.NEAREST)
        image.paste(sprite, box, sprite)

    if pet_species:
        paste_pet(pet_species, pet_level, (272, 348), pet_accessories)
    if pair_pet_species:
        paste_pet(pair_pet_species, pair_pet_level, (360, 348), pair_pet_accessories)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
