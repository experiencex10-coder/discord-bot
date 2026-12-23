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
    forms = FORM_NAMES.get(species) or FORM_NAMES[key]
    form = forms[stage - 1]
    font = _font(FONT_JP_BOLD, 18)
    draw.text((width // 2, height - 16), f"Lv.{pet_level} {form}", font=font, fill=(255, 236, 196, 255), anchor="mm")
    output = io.BytesIO()
    canvas.save(output, format="PNG", compress_level=3)
    return output.getvalue()


def _apply_accessory(sprite: Image.Image, accessory: str | None) -> Image.Image:
    """ペットの頭上・顔・周囲にドット絵風の装飾品を合成する（スプライトと一緒に動く）。"""
    if not accessory:
        return sprite
    w, h = sprite.size
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.paste(sprite, (0, 0), sprite)
    bbox = sprite.getbbox()
    if not bbox:
        return canvas
    bx0, by0, bx1, by1 = bbox
    cx = (bx0 + bx1) // 2
    bw = max(24, bx1 - bx0)
    bh = max(24, by1 - by0)
    head_y = max(14, by0 + int(bh * 0.08))
    eye_y = by0 + int(bh * 0.34)
    u = max(3, bw // 18)  # 装飾スケール基準
    d = ImageDraw.Draw(canvas)

    if accessory in ("ribbon_red", "ribbon_pink"):
        main_c = (232, 48, 76, 255) if accessory == "ribbon_red" else (255, 134, 194, 255)
        hi_c = (255, 140, 158, 255) if accessory == "ribbon_red" else (255, 206, 232, 255)
        out_c = (70, 16, 30, 255)
        ry = head_y
        d.polygon([(cx, ry), (cx - u * 4, ry - u * 2), (cx - u * 4, ry + u * 2)], fill=main_c, outline=out_c, width=2)
        d.polygon([(cx, ry), (cx + u * 4, ry - u * 2), (cx + u * 4, ry + u * 2)], fill=main_c, outline=out_c, width=2)
        d.ellipse((cx - u, ry - u, cx + u, ry + u), fill=hi_c, outline=out_c, width=2)

    elif accessory == "flower_sakura":
        fx, fy = cx + int(bw * 0.22), head_y + u
        for ox, oy in ((0, -u * 2), (u * 2, -u // 2), (u, u * 2), (-u, u * 2), (-u * 2, -u // 2)):
            d.ellipse((fx + ox - u, fy + oy - u, fx + ox + u, fy + oy + u), fill=(255, 186, 220, 255), outline=(186, 78, 128, 255), width=1)
        d.ellipse((fx - u, fy - u, fx + u, fy + u), fill=(255, 230, 118, 255))

    elif accessory == "glasses":
        r = max(6, int(u * 1.9))
        gap = max(5, int(u * 2.2))
        d.ellipse((cx - gap - r, eye_y - r, cx - gap + r, eye_y + r), fill=(210, 240, 255, 70), outline=(244, 204, 96, 255), width=3)
        d.ellipse((cx + gap - r, eye_y - r, cx + gap + r, eye_y + r), fill=(210, 240, 255, 70), outline=(244, 204, 96, 255), width=3)
        d.line((cx - gap + r, eye_y, cx + gap - r, eye_y), fill=(244, 204, 96, 255), width=3)

    elif accessory == "sunglasses":
        lw = max(10, int(u * 3.4))
        lh = max(7, int(u * 2.1))
        gap = max(3, u)
        d.rounded_rectangle((cx - gap - lw, eye_y - lh // 2, cx - gap, eye_y + lh // 2), radius=3, fill=(20, 24, 36, 240), outline=(230, 236, 250, 255), width=2)
        d.rounded_rectangle((cx + gap, eye_y - lh // 2, cx + gap + lw, eye_y + lh // 2), radius=3, fill=(20, 24, 36, 240), outline=(230, 236, 250, 255), width=2)
        d.line((cx - gap, eye_y - 1, cx + gap, eye_y - 1), fill=(230, 236, 250, 255), width=2)
        # 光沢ライン
        d.line((cx - gap - lw + 3, eye_y - lh // 2 + 2, cx - gap - lw + 7, eye_y + lh // 2 - 2), fill=(255, 255, 255, 190), width=2)
        d.line((cx + gap + 3, eye_y - lh // 2 + 2, cx + gap + 7, eye_y + lh // 2 - 2), fill=(255, 255, 255, 190), width=2)

    elif accessory == "tophat":
        by = head_y + u
        brim_w = u * 5
        hat_w = u * 3
        hat_h = u * 4
        d.rounded_rectangle((cx - brim_w, by - u, cx + brim_w, by + u // 2), radius=3, fill=(28, 30, 44, 255), outline=(12, 12, 20, 255), width=2)
        d.rectangle((cx - hat_w, max(2, by - u - hat_h), cx + hat_w, by - u), fill=(34, 36, 54, 255), outline=(12, 12, 20, 255), width=2)
        d.rectangle((cx - hat_w + 1, by - u * 2, cx + hat_w - 1, by - u), fill=(214, 52, 74, 255))

    elif accessory == "witch_hat":
        by = head_y + u
        brim_w = u * 6
        d.ellipse((cx - brim_w, by - u, cx + brim_w, by + u), fill=(68, 32, 118, 255), outline=(244, 206, 112, 255), width=2)
        d.polygon(
            [(cx - u * 3, by), (cx + u * 3, by), (cx + u, max(2, by - u * 5))],
            fill=(82, 38, 142, 255),
            outline=(244, 206, 112, 255),
            width=2,
        )
        # 星飾り
        d.ellipse((cx - u, by - u * 2, cx + u, by), fill=(255, 232, 118, 255))

    elif accessory == "halo":
        hy = max(6, by0 - u)
        d.ellipse((cx - u * 4, hy - u, cx + u * 4, hy + u), outline=(255, 246, 178, 255), width=4)
        d.ellipse((cx - u * 4 + 1, hy - u + 1, cx + u * 4 - 1, hy + u - 1), outline=(255, 212, 76, 255), width=2)

    elif accessory == "crown":
        by = head_y + u
        cw = u * 4
        ch = u * 3
        top_y = max(2, by - ch)
        pts = [
            (cx - cw, by),
            (cx - cw, top_y),
            (cx - cw // 2, top_y + ch // 2),
            (cx, max(1, top_y - u // 2)),
            (cx + cw // 2, top_y + ch // 2),
            (cx + cw, top_y),
            (cx + cw, by),
        ]
        d.polygon(pts, fill=(252, 206, 68, 255), outline=(140, 88, 18, 255), width=2)
        # 宝石
        d.ellipse((cx - 4, by - u - 2, cx + 4, by - u + 6), fill=(235, 54, 92, 255))
        d.ellipse((cx - cw // 2 - 3, by - u, cx - cw // 2 + 3, by - u + 6), fill=(86, 198, 255, 255))
        d.ellipse((cx + cw // 2 - 3, by - u, cx + cw // 2 + 3, by - u + 6), fill=(86, 198, 255, 255))

    elif accessory == "star_ring":
        ry = (by0 + by1) // 2
        d.arc((bx0 - u * 2, ry - u * 3, bx1 + u * 2, ry + u * 3), 0, 360, fill=(255, 232, 132, 215), width=3)
        for sx, sy in ((bx0 - u, ry - u), (bx1 + u, ry + u), (cx, max(4, by0 - u))):
            d.ellipse((sx - 4, sy - 4, sx + 4, sy + 4), fill=(255, 248, 196, 255))

    return canvas


def render_pet_gif(
    species: str,
    level: int,
    *,
    mood: str = "ごきげん",
    accessory: str | None = None,
) -> bytes:
    """ペットの『ようす（気分）』と装飾品に合わせて動きや見た目が変化するアニメーションGIFを生成する。"""
    pet_level = max(1, int(level))
    stage = evolution_stage(pet_level)
    mood_key_map = {
        "とてもごきげん": "super_happy",
        "ごきげん": "happy",
        "ふつう": "normal",
        "おなかがすいている": "hungry",
        "つかれている": "tired",
        "よごれている": "dirty",
        "さみしがっている": "lonely",
    }
    mood_key = mood_key_map.get(mood, "happy")
    for custom in (
        ASSET_DIR / f"{species}_lv{stage}_{mood_key}.gif",
        ASSET_DIR / f"{species}_lv{stage}.gif",
        ASSET_DIR / f"{species}.gif",
    ):
        if custom.exists():
            return custom.read_bytes()

    ensure_sprite_files()
    key = species if species in SPECIES_KEYS else "dog"
    size = STAGE_PX[stage]
    base_sprite = _apply_accessory(_fit_sprite(key, pet_level, size), accessory)
    pad_x = 34
    pad_top = 36
    pad_bottom = 42
    width = size + pad_x * 2
    height = size + pad_top + pad_bottom
    base_bg = _night_background(width, height, moon=False)
    forms = FORM_NAMES.get(species) or FORM_NAMES[key]
    form = forms[stage - 1]
    font = _font(FONT_JP_BOLD, 18)
    fx_font = _font(FONT_JP_BOLD, 16)

    # 気分ごとのモーション: (dx, dy, scale_x, scale_y, angle_deg) と再生速度(ms)
    if mood_key == "super_happy":
        duration_ms = 95
        motion: tuple[tuple[int, int, float, float, float], ...] = (
            (0, 4, 1.10, 0.88, 0.0),
            (-5, -14, 0.92, 1.10, 7.0),
            (-10, -28, 0.96, 1.06, 10.0),
            (-7, -20, 0.98, 1.02, 5.0),
            (-2, -6, 1.02, 0.97, 1.0),
            (0, 5, 1.12, 0.86, 0.0),
            (0, 4, 1.10, 0.88, 0.0),
            (5, -14, 0.92, 1.10, -7.0),
            (10, -28, 0.96, 1.06, -10.0),
            (7, -20, 0.98, 1.02, -5.0),
            (2, -6, 1.02, 0.97, -1.0),
            (0, 5, 1.12, 0.86, 0.0),
        )
    elif mood_key == "normal":
        duration_ms = 150
        motion = (
            (0, 0, 1.00, 1.00, 0.0),
            (0, -2, 0.99, 1.02, 1.0),
            (1, -5, 0.98, 1.03, 1.5),
            (1, -4, 0.99, 1.02, 1.0),
            (0, -1, 1.01, 0.99, 0.0),
            (0, 1, 1.02, 0.98, 0.0),
            (0, 0, 1.00, 1.00, 0.0),
            (-1, -2, 0.99, 1.02, -1.0),
            (-1, -5, 0.98, 1.03, -1.5),
            (-1, -4, 0.99, 1.02, -1.0),
            (0, -1, 1.01, 0.99, 0.0),
            (0, 1, 1.02, 0.98, 0.0),
        )
    elif mood_key == "hungry":
        duration_ms = 125
        motion = (
            (-3, 2, 1.04, 0.95, -2.0),
            (3, 2, 1.04, 0.95, 2.0),
            (-3, 3, 1.05, 0.94, -2.5),
            (3, 3, 1.05, 0.94, 2.5),
            (0, 1, 1.01, 0.98, 0.0),
            (0, 0, 1.00, 1.00, 0.0),
            (-2, 2, 1.04, 0.95, -2.0),
            (2, 2, 1.04, 0.95, 2.0),
            (-3, 4, 1.06, 0.93, -3.0),
            (3, 4, 1.06, 0.93, 3.0),
            (0, 2, 1.02, 0.97, 0.0),
            (0, 1, 1.00, 0.99, 0.0),
        )
    elif mood_key == "tired":
        duration_ms = 210
        motion = (
            (0, 3, 1.03, 0.95, -1.0),
            (0, 4, 1.05, 0.93, -2.0),
            (0, 5, 1.06, 0.91, -3.0),
            (0, 6, 1.07, 0.90, -3.5),
            (0, 5, 1.05, 0.92, -2.5),
            (0, 3, 1.03, 0.95, -1.0),
            (0, 2, 1.02, 0.96, 0.0),
            (0, 4, 1.04, 0.94, 1.5),
            (0, 6, 1.06, 0.91, 2.5),
            (0, 5, 1.05, 0.92, 2.0),
            (0, 4, 1.04, 0.94, 1.0),
            (0, 3, 1.03, 0.95, 0.0),
        )
    elif mood_key == "dirty":
        duration_ms = 135
        motion = (
            (-4, 1, 1.02, 0.97, -5.0),
            (4, 1, 1.02, 0.97, 5.0),
            (-5, 0, 1.03, 0.96, -6.0),
            (5, 0, 1.03, 0.96, 6.0),
            (0, 2, 1.04, 0.95, 0.0),
            (0, 2, 1.03, 0.96, 0.0),
            (-3, 1, 1.02, 0.97, -4.0),
            (3, 1, 1.02, 0.97, 4.0),
            (0, 2, 1.04, 0.95, 0.0),
            (0, 2, 1.03, 0.96, 0.0),
            (0, 1, 1.01, 0.98, 0.0),
            (0, 1, 1.01, 0.98, 0.0),
        )
    elif mood_key == "lonely":
        duration_ms = 190
        motion = (
            (-2, 3, 0.98, 0.97, -3.0),
            (-3, 4, 0.97, 0.96, -4.0),
            (-2, 4, 0.97, 0.96, -3.5),
            (0, 3, 0.98, 0.97, -1.0),
            (2, 3, 0.98, 0.97, 2.0),
            (3, 4, 0.97, 0.96, 3.5),
            (2, 4, 0.97, 0.96, 3.0),
            (0, 3, 0.98, 0.97, 1.0),
            (-1, 3, 0.98, 0.97, -1.5),
            (-2, 4, 0.97, 0.96, -3.0),
            (-1, 3, 0.98, 0.97, -1.5),
            (0, 3, 0.98, 0.97, 0.0),
        )
    else:  # happy
        duration_ms = 115
        motion = (
            (0, 3, 1.07, 0.91, 0.0),
            (-3, -10, 0.94, 1.07, 5.0),
            (-6, -20, 0.96, 1.04, 7.0),
            (-5, -16, 0.98, 1.02, 4.0),
            (-2, -6, 1.01, 0.98, 1.0),
            (0, 4, 1.09, 0.89, 0.0),
            (0, 3, 1.07, 0.91, 0.0),
            (3, -10, 0.94, 1.07, -5.0),
            (6, -20, 0.96, 1.04, -7.0),
            (5, -16, 0.98, 1.02, -4.0),
            (2, -6, 1.01, 0.98, -1.0),
            (0, 4, 1.09, 0.89, 0.0),
        )

    sparkle_spots = (
        (pad_x - 8, pad_top + 14),
        (width - pad_x + 8, pad_top + 20),
        (pad_x - 10, pad_top + size - 36),
        (width - pad_x + 10, pad_top + size - 28),
    )

    ground_y = pad_top + size
    cx_base = width // 2

    frames: list[Image.Image] = []
    for idx, (dx, dy, sx, sy, angle) in enumerate(motion):
        frame = base_bg.copy()
        draw = ImageDraw.Draw(frame)

        lift = max(0, -dy)
        shadow_w = max(32, int(size * (0.56 - lift * 0.011)))
        shadow_h = max(8, int(shadow_w * 0.22))
        scx = cx_base + dx
        scy = ground_y - 2
        draw.ellipse(
            (scx - shadow_w // 2, scy - shadow_h // 2, scx + shadow_w // 2, scy + shadow_h // 2),
            fill=(5, 10, 26, 155),
        )

        # 進化段階ごとの背面オーラ（Lv.20第2形態＝蒼銀、Lv.50最終形態＝黄金で進化の違いを明確化）
        if stage >= 2:
            aura_r = int(size * (0.44 if stage == 2 else 0.50))
            aura_col = (120, 200, 255, 62) if stage == 2 else (255, 215, 100, 78)
            acx = cx_base + dx
            acy = ground_y - size // 2 + dy
            draw.ellipse(
                (acx - aura_r, acy - aura_r, acx + aura_r, acy + aura_r),
                outline=aura_col,
                width=4 if stage == 2 else 6,
            )

        new_w = max(16, int(round(size * sx)))
        new_h = max(16, int(round(size * sy)))
        morphed = base_sprite.resize((new_w, new_h), Image.Resampling.NEAREST)
        if angle != 0.0:
            morphed = morphed.rotate(angle, resample=Image.Resampling.NEAREST, expand=True)

        paste_x = cx_base + dx - morphed.width // 2
        paste_y = ground_y - morphed.height + dy
        frame.paste(morphed, (paste_x, paste_y), morphed)

        # 気分ごとのエフェクト描画
        if mood_key in ("super_happy", "happy"):
            for s_idx, (sp_x, sp_y) in enumerate(sparkle_spots):
                phase = (idx + s_idx * 3) % len(motion)
                r = (7 if mood_key == "super_happy" else 5) if phase in (2, 3, 8, 9) else 2
                float_y = sp_y - (phase % 4) * 3
                color = (255, 192, 232, 245) if (mood_key == "super_happy" and s_idx % 2 == 0) else (
                    (255, 236, 140, 245) if s_idx % 2 == 0 else (160, 236, 255, 225)
                )
                draw.line((sp_x - r, float_y, sp_x + r, float_y), fill=color, width=2)
                draw.line((sp_x, float_y - r, sp_x, float_y + r), fill=color, width=2)
        elif mood_key == "tired":
            zy = pad_top + 28 - (idx % 6) * 4
            zx = width - pad_x - 6 + (idx % 3) * 3
            draw.text((zx, zy), "Z", font=fx_font, fill=(176, 214, 255, 235), anchor="mm")
            draw.text((zx + 12, zy - 12), "z", font=fx_font, fill=(142, 186, 245, 200), anchor="mm")
        elif mood_key == "hungry":
            drop_y = pad_top + 26 + (idx % 4) * 4
            drop_x = width - pad_x - 2
            draw.ellipse((drop_x - 4, drop_y, drop_x + 4, drop_y + 10), fill=(120, 215, 255, 235))
        elif mood_key == "dirty":
            for p_idx, (px, py) in enumerate(((pad_x - 2, pad_top + 42), (width - pad_x + 2, pad_top + 56))):
                oy = py - ((idx + p_idx * 3) % 5) * 3
                draw.ellipse((px - 7, oy - 5, px + 7, oy + 5), fill=(156, 134, 178, 195))
        elif mood_key == "lonely":
            ty = pad_top + 44 + (idx % 5) * 4
            tx = pad_x + 4
            draw.ellipse((tx - 3, ty, tx + 3, ty + 8), fill=(132, 188, 255, 220))
        else:
            sp_x, sp_y = sparkle_spots[idx % 2]
            r = 3 if idx % 4 in (1, 2) else 2
            draw.line((sp_x - r, sp_y, sp_x + r, sp_y), fill=(255, 236, 170, 185), width=1)
            draw.line((sp_x, sp_y - r, sp_x, sp_y + r), fill=(255, 236, 170, 185), width=1)

        stage_stars = "★" * stage
        draw.text(
            (cx_base, height - 18),
            f"{stage_stars} Lv.{pet_level} {form}",
            font=font,
            fill=(255, 236, 196, 255),
            anchor="mm",
        )
        frames.append(frame.convert("P", palette=Image.Palette.ADAPTIVE, colors=128))

    out = io.BytesIO()
    frames[0].save(
        out,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=0,
        optimize=True,
    )
    return out.getvalue()


def render_final_evolution_card(
    owner_name: str,
    pet_name: str,
    species: str,
    level: int,
    avatar_bytes: bytes | None = None,
) -> bytes:
    """最終進化達成時の記念イラストカード（プレイヤー × 最終進化りすモン）を生成する。"""
    ensure_sprite_files()
    width, height = 900, 500
    canvas = _night_background(width, height, moon=True)
    draw = ImageDraw.Draw(canvas)

    # ゴールドの二重額縁
    gold = (243, 212, 138, 255)
    draw.rounded_rectangle((12, 12, width - 13, height - 13), radius=24, outline=gold, width=4)
    draw.rounded_rectangle((22, 22, width - 23, height - 23), radius=18, outline=(212, 175, 55, 160), width=2)

    title_font = _font(FONT_JP_BOLD, 34)
    sub_font = _font(FONT_JP_BOLD, 24)
    small_font = _font(FONT_JP, 18)

    draw.text(
        (width // 2, 58),
        "★ 最終進化 達成記念 ★",
        font=title_font,
        fill=gold,
        anchor="mm",
    )

    # 左側：プレイヤーアイコン
    av_size = 180
    av_cx, av_cy = 235, 245
    draw.ellipse(
        (av_cx - av_size // 2 - 8, av_cy - av_size // 2 - 8, av_cx + av_size // 2 + 8, av_cy + av_size // 2 + 8),
        outline=gold,
        width=5,
    )
    face = Image.new("RGBA", (av_size, av_size), (28, 48, 86, 255))
    if avatar_bytes:
        try:
            with Image.open(io.BytesIO(avatar_bytes)) as raw:
                face = raw.convert("RGBA").resize((av_size, av_size), Image.Resampling.LANCZOS)
        except OSError:
            pass
    mask = Image.new("L", (av_size, av_size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, av_size - 1, av_size - 1), fill=255)
    face.putalpha(mask)
    canvas.paste(face, (av_cx - av_size // 2, av_cy - av_size // 2), face)
    draw.text((av_cx, 372), owner_name[:18], font=sub_font, fill=(246, 252, 248, 255), anchor="mm")

    # 中央：× マーク
    draw.text((width // 2, 245), "×", font=_font(FONT_JP_BOLD, 48), fill=gold, anchor="mm")

    # 右側：最終進化りすモン
    key = species if species in SPECIES_KEYS else "dog"
    pet_box = 220
    pet_cx, pet_cy = 665, 238
    sprite = _fit_sprite(key, max(50, level), pet_box)
    canvas.paste(sprite, (pet_cx - pet_box // 2, pet_cy - pet_box // 2), sprite)
    forms = FORM_NAMES.get(species) or FORM_NAMES[key]
    form = forms[2]
    draw.text((pet_cx, 372), f"{pet_name}（{form}）", font=sub_font, fill=(255, 236, 196, 255), anchor="mm")

    draw.text(
        (width // 2, 444),
        f"Lv.{level} 到達おめでとう！ これからも一緒に冒険しよう — りすモン",
        font=small_font,
        fill=(206, 224, 242, 255),
        anchor="mm",
    )

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", compress_level=3)
    return out.getvalue()
