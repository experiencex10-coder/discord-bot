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
SPECIAL_SPECIES_KEYS = (
    "dragon",
    "unicorn",
    "phoenix",
    "fenrir",
    "carbuncle",
    "griffin",
    "snow_rabbit",
    "star_slime",
)
MYTHICAL_SPECIES_KEYS = (
    "mewra",
    "seraphia",
    "ignis",
    "luminas",
    "sylphy",
)
MECHA_SPECIES_KEYS = (
    "rx_stella",
    "crimson_z",
    "freedom_wing",
    "psycho_unicorn",
    "zero_wing",
    "double_x",
    "aerial_gund",
    "turn_butterfly",
)
ALL_SPECIES_KEYS = SPECIES_KEYS + SPECIAL_SPECIES_KEYS + MYTHICAL_SPECIES_KEYS + MECHA_SPECIES_KEYS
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
from utils.fonts import FONT_JP, FONT_JP_BOLD, load_font


def sprite_path(species: str, level: int = 1) -> Path:
    key = species if species in ALL_SPECIES_KEYS else "dog"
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
    return load_font(path, size)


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


def _apply_shiny_aura(sprite: Image.Image) -> Image.Image:
    """色違い（シャイニー）ペット用の黄金シマー＆キラキラ星エフェクトを付与する。"""
    import colorsys

    img = sprite.convert("RGBA")
    px = img.load()
    w, h = img.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 20:
                continue
            hh, ss, vv = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            # 鮮やかなシャイニー色相シフト＋微細な輝度アップ
            hh = (hh + 0.14) % 1.0
            ss = min(1.0, ss * 1.15)
            vv = min(1.0, vv * 1.06)
            nr, ng, nb = colorsys.hsv_to_rgb(hh, ss, vv)
            px[x, y] = (int(nr * 255), int(ng * 255), int(nb * 255), a)
    d = ImageDraw.Draw(img)
    for sx, sy, rad in ((int(w * 0.18), int(h * 0.18), 5), (int(w * 0.84), int(h * 0.24), 6), (int(w * 0.80), int(h * 0.78), 4)):
        d.line([(sx - rad, sy), (sx + rad, sy)], fill=(255, 245, 160, 240), width=2)
        d.line([(sx, sy - rad), (sx, sy + rad)], fill=(255, 245, 160, 240), width=2)
    return img


def render_pet_image(
    species: str,
    level: int,
    accessories: tuple[str, ...] | list[str] | dict[str, str] | str | None = None,
    *,
    is_shiny: bool = False,
) -> bytes:
    ensure_sprite_files()
    key = species if species in ALL_SPECIES_KEYS else "dog"
    pet_level = max(1, int(level))
    stage = evolution_stage(pet_level)
    size = STAGE_PX[stage]
    sprite = dressed_sprite(key, pet_level, accessories, size=size)
    if is_shiny:
        sprite = _apply_shiny_aura(sprite)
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


# 種族×進化段階ごとの実測アンカー (head_rx, head_ry, eye_rx, eye_ry, scale_mult)
_ACCESSORY_ANCHORS: dict[tuple[str, int], tuple[float, float, float, float, float]] = {
    ("dog", 1): (0.62, 0.05, 0.67, 0.24, 0.92),
    ("dog", 2): (0.68, 0.05, 0.74, 0.20, 0.92),
    ("dog", 3): (0.24, 0.06, 0.19, 0.12, 0.54),
    ("cat", 1): (0.63, 0.11, 0.67, 0.28, 0.90),
    ("cat", 2): (0.69, 0.10, 0.73, 0.27, 0.90),
    ("cat", 3): (0.58, 0.07, 0.60, 0.19, 0.54),
    ("fox", 1): (0.67, 0.12, 0.73, 0.30, 0.90),
    ("fox", 2): (0.69, 0.13, 0.75, 0.31, 0.90),
    ("fox", 3): (0.63, 0.12, 0.67, 0.21, 0.50),
    ("owl", 1): (0.54, 0.04, 0.59, 0.26, 0.94),
    ("owl", 2): (0.55, 0.05, 0.62, 0.26, 0.94),
    ("owl", 3): (0.53, 0.17, 0.53, 0.29, 0.52),
}


def _draw_pixel_sprite(
    grid_img: Image.Image,
    pattern: list[str],
    palette: dict[str, tuple[int, int, int, int]],
    cx: int,
    cy: int,
    *,
    anchor: str = "bottom",
) -> None:
    """ドット絵パターン配列をピクセルグリッド上の指定位置へ正確に打つ。"""
    ph = len(pattern)
    pw = max(len(row) for row in pattern) if ph else 0
    x0 = cx - pw // 2
    if anchor == "bottom":
        y0 = cy - ph + 1
    elif anchor == "center":
        y0 = cy - ph // 2
    else:
        y0 = cy
    px = grid_img.load()
    gw, gh = grid_img.size
    for ry, row in enumerate(pattern):
        for rx, ch in enumerate(row):
            col = palette.get(ch)
            if col is None:
                continue
            tx, ty = x0 + rx, y0 + ry
            if 0 <= tx < gw and 0 <= ty < gh:
                px[tx, ty] = col


# 本格ドット絵パレット＆スプライトパターン（1文字 = 1ドット、ペット本体と同じドット密度）
_PIXEL_PATTERNS: dict[str, tuple[list[str], dict[str, tuple[int, int, int, int]], str]] = {
    "crown": (
        [
            "......OO......",
            "..OO.OGGO.OO..",
            ".OYYOOGGOOYYO.",
            ".OYYGYYYYGYYO.",
            ".OGYVRYYRVGYO.",
            ".OGYYYYYYYYGO.",
            "..OBYBYRBYBO..",
            "..OOOOOOOOOO..",
        ],
        {
            "O": (54, 30, 12, 255),
            "G": (212, 148, 28, 255),
            "Y": (255, 218, 82, 255),
            "V": (164, 24, 52, 255),
            "R": (236, 46, 82, 255),
            "B": (72, 188, 255, 255),
        },
        "bottom",
    ),
    "ribbon_red": (
        [
            "..OOO....OOO..",
            ".OHHRO..ORHHO.",
            "OHRRROOORRRRO.",
            "ORRRDPOOPDRRRO",
            ".ODDROOORDDO..",
            "..OOOR..ROOO..",
            "...OR....RO...",
            "...OO....OO...",
        ],
        {
            "O": (58, 12, 24, 255),
            "R": (218, 36, 64, 255),
            "H": (255, 128, 148, 255),
            "D": (136, 18, 38, 255),
            "P": (255, 226, 118, 255),
        },
        "bottom",
    ),
    "ribbon_pink": (
        [
            "..OOO....OOO..",
            ".OHHPO..OPHHO.",
            "OHPPPOOOPPPPO.",
            "OPPPDYOOYDPPPO",
            ".ODDPYOOYPDO..",
            "..OOOP..POOO..",
            "...OP....PO...",
            "...OO....OO...",
        ],
        {
            "O": (98, 28, 68, 255),
            "P": (248, 134, 194, 255),
            "H": (255, 208, 234, 255),
            "D": (188, 68, 132, 255),
            "Y": (255, 238, 168, 255),
        },
        "bottom",
    ),
    "flower_sakura": (
        [
            "....OOO.......",
            "...OHPHO..OO..",
            ".OOOPPPPOOGGO.",
            "OHPPPYPPPOGO..",
            "OPPPYYPPPGO...",
            ".OODPPPDOO....",
            "...O..OO......",
        ],
        {
            "O": (132, 46, 88, 255),
            "P": (255, 178, 218, 255),
            "H": (255, 226, 242, 255),
            "D": (228, 118, 174, 255),
            "Y": (255, 220, 86, 255),
            "G": (78, 178, 102, 255),
        },
        "bottom",
    ),
    "glasses": (
        [
            ".GGGGG....GGGGG.",
            "GWW...G..GWW...G",
            "GW....GGGGW....G",
            "G.....G..G.....G",
            ".GGGGG....GGGGG.",
        ],
        {
            "G": (242, 196, 78, 255),
            "W": (230, 248, 255, 220),
        },
        "center",
    ),
    "sunglasses": (
        [
            "OOOOOOOOOOOOOOOO",
            "OWWDDDDOOWWDDDDO",
            "ODWDDDD..DWDDDDO",
            ".ODDDD....DDDDO.",
            "..OOOO....OOOO..",
        ],
        {
            "O": (26, 28, 42, 255),
            "D": (42, 52, 78, 245),
            "W": (228, 242, 255, 255),
        },
        "center",
    ),
    "tophat": (
        [
            "...OOOOOOOO...",
            "...OSSHDDDO...",
            "...OSSHDDDO...",
            "...OSSHDDDO...",
            "...OSSHDDDO...",
            "...ORRYRRRO...",
            ".OORRRRRRRROO.",
            "OODDDDDDDDDDOO",
            ".OOOOOOOOOOOO.",
        ],
        {
            "O": (16, 16, 26, 255),
            "D": (38, 42, 62, 255),
            "S": (68, 76, 108, 255),
            "H": (108, 118, 156, 255),
            "R": (208, 38, 62, 255),
            "Y": (252, 212, 92, 255),
        },
        "bottom",
    ),
    "witch_hat": (
        [
            "........OOO...",
            ".......OPPDO..",
            "......OHPPDO..",
            ".....OHPPPDO..",
            "....OHPPYPPDO.",
            "....OPPPYPPDO.",
            "...OGGGGGGGGO.",
            ".OOPPPPPPPPPPO",
            "OGPPPPPPPPPPGO",
            ".OOOOOOOOOOOO.",
        ],
        {
            "O": (32, 14, 58, 255),
            "P": (86, 44, 152, 255),
            "H": (136, 86, 212, 255),
            "D": (56, 26, 104, 255),
            "G": (246, 204, 92, 255),
            "Y": (255, 236, 134, 255),
        },
        "bottom",
    ),
    "halo": (
        [
            "...GGGGGGGG...",
            ".GGYYYYYYYYGG.",
            "GYWW......WWYG",
            ".GGYYYYYYYYGG.",
            "...GGGGGGGG...",
        ],
        {
            "G": (218, 162, 42, 235),
            "Y": (255, 224, 96, 255),
            "W": (255, 252, 224, 255),
        },
        "bottom",
    ),
    "santa_hat": (
        [
            "........OOO.....",
            ".......OHRRO.OO.",
            "......OHRRROOWWO",
            ".....OHRRRROOWWO",
            "....OHRRRRRO.OO.",
            "...OHRRRRRDO....",
            "..OOWWWWWWWOO...",
            ".OWWWWWWWWWWWWO.",
            ".OWSSWWWWWWSSWO.",
            "..OOOOOOOOOOOO..",
        ],
        {
            "O": (54, 14, 22, 255),
            "R": (222, 34, 52, 255),
            "H": (255, 118, 128, 255),
            "D": (146, 18, 32, 255),
            "W": (250, 252, 255, 255),
            "S": (208, 218, 232, 255),
        },
        "bottom",
    ),
    "reindeer_antlers": (
        [
            ".OO..........OO.",
            "OBBO..OO..OOOBBO",
            ".OBBOOBO..OBOBO.",
            "..OBBBO....OBBO.",
            "...OBBO....OBBO.",
            "..OORROOOOOORRO.",
            ".ORRRRYGGGYRRRRO",
            "..OOOOOGGGOOOOO.",
        ],
        {
            "O": (56, 28, 16, 255),
            "B": (158, 96, 46, 255),
            "R": (220, 38, 56, 255),
            "Y": (255, 224, 88, 255),
            "G": (212, 154, 34, 255),
        },
        "bottom",
    ),
}


def _apply_accessory(
    sprite: Image.Image,
    accessory: str | None,
    *,
    species: str = "dog",
    stage: int = 1,
) -> Image.Image:
    """ペット本体と同じドット絵解像度（ピクセルグリッド）で装飾品を自然に合成する。"""
    if not accessory:
        return sprite

    w, h = sprite.size
    bbox = sprite.getbbox()
    if not bbox:
        return sprite

    # 頭上の帽子・王冠・天使の輪が上端で見切れないよう上方向に余白を確保
    top_pad = max(20, int(round(h * 0.14)))
    padded = Image.new("RGBA", (w, h + top_pad), (0, 0, 0, 0))
    padded.paste(sprite, (0, top_pad), sprite)
    pw, ph = padded.size

    bx0, by0, bx1, by1 = bbox
    by0 += top_pad
    by1 += top_pad
    bw = max(24, bx1 - bx0)
    bh = max(24, by1 - by0)
    hrx, hry, erx, ery, sc_mult = _ACCESSORY_ANCHORS.get((species, stage), (0.58, 0.08, 0.64, 0.27, 0.90))

    # ペットのドット粒度に合わせたピクセルグリッド（基準64px、進化スケールに応じて調整）
    grid_w = max(44, min(88, int(round(62 / max(0.50, sc_mult)))))
    grid_h = int(round(grid_w * ph / pw))
    back_grid = Image.new("RGBA", (grid_w, grid_h), (0, 0, 0, 0))
    front_grid = Image.new("RGBA", (grid_w, grid_h), (0, 0, 0, 0))
    shadow_grid = Image.new("RGBA", (grid_w, grid_h), (0, 0, 0, 0))

    gx_head = int(round((bx0 + bw * hrx) / pw * grid_w))
    gy_head = int(round((by0 + bh * hry) / ph * grid_h))
    gx_eye = int(round((bx0 + bw * erx) / pw * grid_w))
    gy_eye = int(round((by0 + bh * ery) / ph * grid_h))

    if accessory == "star_ring":
        rcx = int(round((bx0 + bx1) * 0.5 / pw * grid_w))
        rcy = int(round((by0 + bh * 0.56) / ph * grid_h))
        rx = max(12, int(round(bw * 0.54 / pw * grid_w)))
        ry = max(5, int(round(bh * 0.16 / ph * grid_h)))
        bd = ImageDraw.Draw(back_grid)
        fd = ImageDraw.Draw(front_grid)
        bd.arc((rcx - rx, rcy - ry, rcx + rx, rcy + ry), 195, 345, fill=(218, 168, 64, 220), width=1)
        fd.arc((rcx - rx, rcy - ry, rcx + rx, rcy + ry), 5, 175, fill=(255, 232, 126, 255), width=1)
        fd.arc((rcx - rx, rcy - ry + 1, rcx + rx, rcy + ry + 1), 15, 165, fill=(255, 252, 212, 230), width=1)
        for sx, sy in ((rcx - rx + 1, rcy + 1), (rcx + rx - 1, rcy), (rcx - rx // 2, rcy + ry), (rcx + rx // 2, rcy + ry - 1)):
            for ox, oy, col in ((0, 0, (255, 255, 236, 255)), (-1, 0, (255, 224, 112, 255)), (1, 0, (255, 224, 112, 255)), (0, -1, (255, 224, 112, 255)), (0, 1, (255, 224, 112, 255))):
                if 0 <= sx + ox < grid_w and 0 <= sy + oy < grid_h:
                    front_grid.putpixel((sx + ox, sy + oy), col)
    elif accessory in _PIXEL_PATTERNS:
        pattern, palette, anchor = _PIXEL_PATTERNS[accessory]
        if accessory in ("glasses", "sunglasses"):
            cx, cy = gx_eye, gy_eye
        elif accessory == "halo":
            cx, cy = gx_head, max(5, gy_head - 3)
        elif accessory == "flower_sakura":
            cx, cy = gx_head + 3, gy_head + 2
        else:
            cx, cy = gx_head, gy_head + 1

        if accessory != "halo":
            sh_pal = {k: (16, 12, 28, 110) for k in palette}
            _draw_pixel_sprite(shadow_grid, pattern, sh_pal, cx, cy + 1, anchor=anchor)
        _draw_pixel_sprite(front_grid, pattern, palette, cx, cy, anchor=anchor)

    back_up = back_grid.resize((pw, ph), Image.Resampling.NEAREST)
    shadow_up = shadow_grid.resize((pw, ph), Image.Resampling.NEAREST)
    front_up = front_grid.resize((pw, ph), Image.Resampling.NEAREST)

    out = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    out.alpha_composite(back_up)
    out.alpha_composite(padded)
    pet_alpha = padded.getchannel("A")
    clipped_shadow = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    clipped_shadow.paste(shadow_up, (0, 0), pet_alpha)
    out.alpha_composite(clipped_shadow)
    out.alpha_composite(front_up)
    return out


def render_pet_gif(
    species: str,
    level: int,
    *,
    mood: str = "ごきげん",
    accessory: str | None = None,
    is_shiny: bool = False,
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
    key = species if species in ALL_SPECIES_KEYS else "dog"
    size = STAGE_PX[stage]
    base_sprite = _apply_accessory(_fit_sprite(key, pet_level, size), accessory, species=key, stage=stage)
    if is_shiny:
        base_sprite = _apply_shiny_aura(base_sprite)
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

        new_w = max(16, int(round(base_sprite.width * sx)))
        new_h = max(16, int(round(base_sprite.height * sy)))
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
    key = species if species in ALL_SPECIES_KEYS else "dog"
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


def dressed_sprite(
    species: str,
    level: int,
    accessories: tuple[str, ...] | list[str] | dict[str, str] | str | None = None,
    *,
    size: int = 220,
) -> Image.Image:
    """マイルーム・Web描画用のペットスプライト（装飾品対応の互換関数）。"""
    key = species if species in ALL_SPECIES_KEYS else "dog"
    stage = evolution_stage(level)
    sprite = _fit_sprite(key, level, size)
    acc_keys: list[str] = []
    if isinstance(accessories, str):
        acc_keys = [accessories]
    elif isinstance(accessories, dict):
        acc_keys = [str(v) for v in accessories.values() if v]
    elif isinstance(accessories, (list, tuple, set)):
        acc_keys = [str(v) for v in accessories if v]
    for acc_key in acc_keys:
        sprite = _apply_accessory(sprite, acc_key, species=key, stage=stage)
    return sprite
