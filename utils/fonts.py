"""Windows / Ubuntu(Linux) 両対応の日本語フォント探索＆キャッシュヘルパー。"""

from __future__ import annotations

from pathlib import Path

from PIL import ImageFont

_JP_BOLD_CANDIDATES: tuple[str, ...] = (
    # Windows
    r"C:\Windows\Fonts\YuGothB.ttc",
    r"C:\Windows\Fonts\meiryob.ttc",
    r"C:\Windows\Fonts\msgothic.ttc",
    # Ubuntu / Debian (fonts-noto-cjk / fonts-ipafont / fonts-takao)
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
    "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
    "/usr/share/fonts/truetype/takao-gothic/TakaoPGothic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)

_JP_REGULAR_CANDIDATES: tuple[str, ...] = (
    # Windows
    r"C:\Windows\Fonts\YuGothM.ttc",
    r"C:\Windows\Fonts\meiryo.ttc",
    r"C:\Windows\Fonts\YuGothB.ttc",
    # Ubuntu / Debian
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
    "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
    "/usr/share/fonts/truetype/takao-gothic/TakaoPGothic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)

_SERIF_CANDIDATES: tuple[str, ...] = (
    r"C:\Windows\Fonts\yumindb.ttf",
    r"C:\Windows\Fonts\YuGothB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/fonts-japanese-mincho.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
)

_LATIN_CANDIDATES: tuple[str, ...] = (
    r"C:\Windows\Fonts\timesbd.ttf",
    r"C:\Windows\Fonts\georgia.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
)


def _pick_font(candidates: tuple[str, ...]) -> Path:
    for raw in candidates:
        p = Path(raw)
        if p.exists():
            return p
    return Path(candidates[0])


FONT_JP_BOLD: Path = _pick_font(_JP_BOLD_CANDIDATES)
FONT_JP: Path = _pick_font(_JP_REGULAR_CANDIDATES)
FONT_SERIF: Path = _pick_font(_SERIF_CANDIDATES)
FONT_LATIN: Path = _pick_font(_LATIN_CANDIDATES)

_CACHE: dict[tuple[str, int, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def load_font(
    path: Path,
    size: int,
    index: int = 0,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (str(path), size, index)
    cached = _CACHE.get(key)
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
        try:
            font = ImageFont.truetype(str(FONT_JP_BOLD), size=size, index=0)
        except OSError:
            font = ImageFont.load_default()
    _CACHE[key] = font
    return font
