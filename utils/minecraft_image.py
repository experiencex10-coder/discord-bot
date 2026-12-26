"""マイクラ風ドット絵シーンレンダラー（バイオーム別ブロック背景＋ペット＋つるはし＋ホットバー）。"""

from __future__ import annotations

import io
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from utils.minecraft import BIOMES, PICKAXES, McProfile
from utils.pet_image import ALL_SPECIES_KEYS, _apply_accessory, _fit_sprite
from utils.pets import Pet, evolution_stage

FONT_BOLD = Path(r"C:\Windows\Fonts\YuGothB.ttc")
W, H = 900, 500


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(FONT_BOLD), size=size)
    except OSError:
        return ImageFont.load_default()


def _clean_text(text: str) -> str:
    """YuGothB.ttc で豆腐(□)になりやすい絵文字・異体字セレクタを除去する。"""
    cleaned = "".join(
        ch for ch in text
        if ord(ch) < 0x10000 and not (0x2600 <= ord(ch) <= 0x27BF) and ord(ch) not in (0xFE0E, 0xFE0F, 0x200D)
    )
    return " ".join(cleaned.split())


def _draw_block(d: ImageDraw.ImageDraw, x: int, y: int, sz: int, main: tuple[int, int, int], top: tuple[int, int, int] | None = None, speck: tuple[int, int, int] | None = None, seed: int = 0) -> None:
    rng = random.Random(seed)
    d.rectangle((x, y, x + sz - 1, y + sz - 1), fill=(*main, 255), outline=(max(0, main[0] - 22), max(0, main[1] - 22), max(0, main[2] - 22), 255))
    if top:
        d.rectangle((x + 1, y + 1, x + sz - 2, y + sz // 4), fill=(*top, 255))
    if speck:
        for _ in range(4):
            sx = x + rng.randint(4, sz - 10)
            sy = y + rng.randint(6, sz - 10)
            d.rectangle((sx, sy, sx + 5, sy + 5), fill=(*speck, 255))


def _draw_pixel_pickaxe(img: Image.Image, pickaxe_key: str, x: int, y: int) -> None:
    head_colors = {
        "wood": (164, 118, 68, 255),
        "stone": (150, 156, 166, 255),
        "iron": (222, 230, 238, 255),
        "diamond": (72, 232, 236, 255),
        "netherite": (124, 96, 134, 255),
    }
    hi_colors = {
        "wood": (206, 158, 98, 255),
        "stone": (196, 202, 212, 255),
        "iron": (255, 255, 255, 255),
        "diamond": (182, 255, 255, 255),
        "netherite": (255, 136, 72, 255),
    }
    pattern = [
        "....OOOOOO..",
        "..OOHHHHHO..",
        ".OOHCCCOOHO.",
        ".OOCOO..OHO.",
        "..OO.OS..OO.",
        "....OSO.....",
        "...OSO......",
        "..OSO.......",
        ".OSO........",
        ".OO.........",
    ]
    pal = {
        "O": (20, 18, 28, 255),
        "C": head_colors.get(pickaxe_key, head_colors["wood"]),
        "H": hi_colors.get(pickaxe_key, hi_colors["wood"]),
        "S": (148, 96, 48, 255),
    }
    g = Image.new("RGBA", (12, 10), (0, 0, 0, 0))
    px = g.load()
    for ry, row in enumerate(pattern):
        for rx, ch in enumerate(row):
            if ch in pal:
                px[rx, ry] = pal[ch]
    up = g.resize((72, 60), Image.Resampling.NEAREST)
    img.alpha_composite(up, (x, y))


def render_minecraft_scene(
    prof: McProfile,
    inv: dict[str, int],
    pet: Pet | None,
    *,
    job_label: str = "",
    accessory: str | None = None,
    headline: str = "ブロックの世界をペットと冒険しよう！",
) -> bytes:
    """バイオーム別のブロック背景＋ペット＋つるはし＋マイクラ風ホットバーをPNG生成する。"""
    img = Image.new("RGBA", (W, H), (24, 30, 56, 255))
    d = ImageDraw.Draw(img)
    biome = prof.biome
    rng = random.Random(hash((biome, prof.mines_total)) & 0xFFFF)

    # 1. バイオーム別背景
    if biome == "overworld":
        for y in range(340):
            t = y / 340
            c = (int(96 + 70 * t), int(172 + 52 * t), int(248 - 10 * t), 255)
            d.line((0, y, W, y), fill=c)
        # ブロック雲＆太陽
        d.rectangle((740, 42, 812, 114), fill=(255, 242, 146, 255), outline=(255, 212, 82, 255), width=4)
        for cx, cy, cw in ((90, 68, 120), (350, 52, 150), (570, 92, 110)):
            d.rectangle((cx, cy, cx + cw, cy + 32), fill=(246, 250, 255, 235))
        # ブロック木
        for tx in (110, 720):
            d.rectangle((tx, 210, tx + 34, 340), fill=(118, 78, 42, 255), outline=(76, 48, 24, 255), width=2)
            d.rectangle((tx - 40, 130, tx + 74, 220), fill=(58, 148, 56, 255), outline=(36, 98, 36, 255), width=2)
        for bx in range(0, W, 45):
            _draw_block(d, bx, 336, 45, (124, 88, 56), top=(74, 174, 68), seed=bx)
            _draw_block(d, bx, 381, 45, (112, 116, 124), speck=(188, 168, 138) if bx % 135 == 0 else None, seed=bx + 7)
            _draw_block(d, bx, 426, 45, (92, 96, 106), speck=(62, 62, 72), seed=bx + 13)
            _draw_block(d, bx, 471, 45, (72, 76, 86), seed=bx + 19)

    elif biome == "deepslate":
        for y in range(340):
            t = y / 340
            c = (int(28 + 18 * t), int(34 + 16 * t), int(54 + 22 * t), 255)
            d.line((0, y, W, y), fill=c)
        # 洞窟の奥に光るダイヤ＆レッドストーン鉱脈
        for ox, oy, col in ((120, 140, (72, 236, 242)), (260, 210, (236, 52, 62)), (680, 160, (72, 236, 242)), (770, 240, (248, 206, 78))):
            _draw_block(d, ox, oy, 46, (66, 70, 84), speck=col, seed=ox + oy)
        for bx in range(0, W, 45):
            _draw_block(d, bx, 336, 45, (68, 72, 86), top=(86, 92, 108), speck=(72, 236, 242) if bx % 180 == 0 else None, seed=bx)
            _draw_block(d, bx, 381, 45, (54, 58, 70), speck=(236, 52, 62) if bx % 135 == 0 else None, seed=bx + 3)
            _draw_block(d, bx, 426, 45, (42, 46, 58), seed=bx + 9)
            _draw_block(d, bx, 471, 45, (32, 36, 46), seed=bx + 15)

    elif biome == "nether":
        for y in range(340):
            t = y / 340
            c = (int(78 + 64 * t), int(18 + 20 * t), int(24 + 14 * t), 255)
            d.line((0, y, W, y), fill=c)
        # 溶岩滝
        d.rectangle((730, 80, 795, 340), fill=(252, 118, 28, 240))
        d.rectangle((746, 80, 774, 340), fill=(255, 208, 76, 230))
        for bx in range(0, W, 45):
            _draw_block(d, bx, 336, 45, (118, 42, 46), top=(146, 54, 58), speck=(252, 204, 78) if bx % 180 == 0 else None, seed=bx)
            _draw_block(d, bx, 381, 45, (92, 34, 40), speck=(154, 112, 168) if bx % 225 == 0 else None, seed=bx + 5)
            _draw_block(d, bx, 426, 45, (64, 24, 32), seed=bx + 11)
            _draw_block(d, bx, 471, 45, (48, 18, 26), seed=bx + 17)

    else:  # the_end
        for y in range(340):
            t = y / 340
            c = (int(16 + 18 * t), int(10 + 14 * t), int(34 + 28 * t), 255)
            d.line((0, y, W, y), fill=c)
        for _ in range(70):
            sx, sy = rng.randint(0, W - 2), rng.randint(0, 310)
            d.rectangle((sx, sy, sx + 2, sy + 2), fill=(238, 212, 255, 210))
        # 黒曜石の柱＆エンドクリスタル
        for px, ph in ((110, 190), (740, 215)):
            d.rectangle((px, 340 - ph, px + 56, 340), fill=(36, 24, 58, 255), outline=(66, 44, 102, 255), width=3)
            d.polygon([(px + 28, 340 - ph - 32), (px + 44, 340 - ph - 14), (px + 28, 340 - ph), (px + 12, 340 - ph - 14)], fill=(255, 112, 232, 255))
        for bx in range(0, W, 45):
            _draw_block(d, bx, 336, 45, (218, 214, 152), top=(238, 234, 178), seed=bx)
            _draw_block(d, bx, 381, 45, (192, 188, 130), seed=bx + 2)
            _draw_block(d, bx, 426, 45, (164, 160, 110), seed=bx + 8)
            _draw_block(d, bx, 471, 45, (132, 128, 92), seed=bx + 14)

    # 2. ペット（装備中装飾品込み）＋つるはしを中央ブロック地面上に配置
    if pet is not None:
        sp = pet.species if pet.species in ALL_SPECIES_KEYS else "dog"
        st = evolution_stage(pet.level)
        pet_im = _apply_accessory(_fit_sprite(sp, pet.level, 196), accessory, species=sp, stage=st)
        px_x = W // 2 - pet_im.width // 2 - 20
        px_y = 342 - pet_im.height
        # 足元のブロック影
        d.ellipse((W // 2 - 84, 326, W // 2 + 44, 348), fill=(12, 14, 24, 135))
        img.alpha_composite(pet_im, (px_x, px_y))
        _draw_pixel_pickaxe(img, prof.pickaxe, W // 2 + 64, 248)
    else:
        _draw_pixel_pickaxe(img, prof.pickaxe, W // 2 - 36, 255)

    d = ImageDraw.Draw(img)

    # 3. 上部マイクラHUDバー
    b_info = BIOMES[prof.biome]
    p_info = PICKAXES[prof.pickaxe]
    d.rounded_rectangle((20, 16, W - 20, 62), radius=8, fill=(18, 22, 34, 220), outline=(218, 196, 138, 255), width=2)
    top_left = _clean_text(f"{b_info['short']}  |  {p_info['name']}")
    d.text((38, 39), top_left, font=_font(18), fill=(255, 246, 210, 255), anchor="lm")
    if pet is not None:
        top_right = _clean_text(f"{pet.name} Lv.{pet.level} {job_label}")
        d.text((W - 38, 39), top_right, font=_font(17), fill=(174, 240, 255, 255), anchor="rm")

    # 4. 下部ホットバー＆アクションログ
    d.rounded_rectangle((20, 384, W - 20, 484), radius=8, fill=(18, 22, 34, 232), outline=(218, 196, 138, 255), width=2)
    d.text((40, 412), _clean_text(headline)[:46], font=_font(18), fill=(255, 255, 255, 255), anchor="lm")

    # ホットバー5スロット（丸石 / 鉄 / 金 / ダイヤ / 古代のがれき）
    hotbar_items = (
        ("丸石", inv.get("cobble", 0), (168, 174, 184)),
        ("鉄", inv.get("iron", 0), (224, 232, 240)),
        ("金", inv.get("gold", 0), (252, 212, 82)),
        ("ダイヤ", inv.get("diamond", 0), (88, 240, 246)),
        ("がれき", inv.get("ancient_debris", 0), (242, 132, 92)),
        ("鱗", inv.get("dragon_scale", 0), (218, 142, 255)),
    )
    slot_w = 132
    for idx, (label, qty, col) in enumerate(hotbar_items):
        sx0 = 36 + idx * (slot_w + 8)
        d.rounded_rectangle((sx0, 434, sx0 + slot_w, 472), radius=5, fill=(32, 38, 56, 240), outline=(112, 122, 148, 255), width=2)
        d.text((sx0 + slot_w // 2, 453), f"{label}: {qty}", font=_font(15), fill=(*col, 255), anchor="mm")

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", compress_level=1)
    return out.getvalue()
