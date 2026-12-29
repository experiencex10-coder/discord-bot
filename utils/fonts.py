"""Windows / Ubuntu(Linux) 両対応の日本語フォント探索＆TTC日本語インデックス自動判定ヘルパー。"""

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

_TTC_INDEX_CACHE: dict[str, int] = {}
_CACHE: dict[tuple[str, int, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def detect_jp_ttc_index(path: Path) -> int:
    """TTCフォント内から日本語フェイス（例: Noto Sans/Serif CJK JP）のインデックスを自動特定する。

    Ubuntu の NotoSerifCJK-Bold.ttc 等は index=0 が SC（中国語簡体字）で JP が index=2 のため、
    名前を検査して必ず JP フェイスを選ぶ。Windows の YuGoth*.ttc 等はそのまま 0 を返す。
    """
    key = str(path)
    cached = _TTC_INDEX_CACHE.get(key)
    if cached is not None:
        return cached

    chosen = 0
    if path.suffix.lower() == ".ttc" and path.exists():
        jp_mono_fallback: int | None = None
        for idx in range(16):
            try:
                f = ImageFont.truetype(key, size=16, index=idx)
            except OSError:
                break
            family = " ".join(str(x) for x in f.getname()).upper()
            if "JP" in family or "JAPAN" in family:
                if "MONO" in family:
                    if jp_mono_fallback is None:
                        jp_mono_fallback = idx
                else:
                    chosen = idx
                    break
        else:
            if jp_mono_fallback is not None:
                chosen = jp_mono_fallback

    _TTC_INDEX_CACHE[key] = chosen
    return chosen


def load_font(
    path: Path,
    size: int,
    index: int | None = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    is_ttc = path.suffix.lower() == ".ttc"
    eff_index = detect_jp_ttc_index(path) if (index is None and is_ttc) else (index or 0)
    key = (str(path), size, eff_index)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    try:
        if is_ttc:
            font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.truetype(
                str(path), size=size, index=eff_index
            )
        else:
            font = ImageFont.truetype(str(path), size=size)
    except OSError:
        try:
            fb_idx = detect_jp_ttc_index(FONT_JP_BOLD)
            font = ImageFont.truetype(str(FONT_JP_BOLD), size=size, index=fb_idx)
        except OSError:
            font = ImageFont.load_default()
    _CACHE[key] = font
    return font
