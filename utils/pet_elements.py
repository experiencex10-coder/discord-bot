"""りすモンの5属性（火・水・草・光・闇）定義と相性ダメージ倍率計算。"""

from __future__ import annotations

ELEMENT_KEYS: tuple[str, ...] = ("fire", "water", "grass", "light", "dark")

ELEMENTS: dict[str, dict[str, str]] = {
    "fire": {"name": "火", "emoji": "🔥", "label": "🔥火"},
    "water": {"name": "水", "emoji": "💧", "label": "💧水"},
    "grass": {"name": "草", "emoji": "🌿", "label": "🌿草"},
    "light": {"name": "光", "emoji": "✨", "label": "✨光"},
    "dark": {"name": "闇", "emoji": "🌙", "label": "🌙闇"},
}

# 種族ごとの標準属性（既存ペット移行・スカウト時の初期属性）
SPECIES_DEFAULT_ELEMENT: dict[str, str] = {
    "dog": "fire",
    "cat": "dark",
    "owl": "light",
    "fox": "grass",
    # スカウト限定8種
    "dragon": "water",
    "unicorn": "light",
    "phoenix": "fire",
    "fenrir": "dark",
    "carbuncle": "grass",
    "griffin": "light",
    "snow_rabbit": "water",
    "star_slime": "dark",
    # 幻のりすモン5種
    "mewra": "light",
    "seraphia": "dark",
    "ignis": "fire",
    "luminas": "water",
    "sylphy": "grass",
    # SDメカ機体8機
    "rx_stella": "light",
    "crimson_z": "fire",
    "freedom_wing": "water",
    "psycho_unicorn": "dark",
    "zero_wing": "light",
    "double_x": "water",
    "aerial_gund": "grass",
    "turn_butterfly": "light",
}

# ダンジョンごとの標準属性
DUNGEON_ELEMENTS: dict[str, str] = {
    "forest": "grass",
    "ice_cave": "water",
    "ruins": "dark",
    "sea_temple": "water",
    "volcano": "fire",
    "sakura_maze": "grass",
    "sky_castle": "light",
    "abyss": "dark",
    "clock_tower": "dark",
    "arcadia": "light",
    "mushroom_grove": "grass",
    "desert_pyramid": "fire",
    "haunted_manor": "dark",
    "crystal_mine": "light",
    "dragon_valley": "fire",
    "astral_sea": "light",
    # 追加8ダンジョン
    "amber_canyon": "fire",
    "coral_abyss": "water",
    "emerald_sanctum": "grass",
    "storm_spire": "light",
    "blood_citadel": "dark",
    "starlight_forge": "fire",
    "zero_dimension": "dark",
    "genesis_throne": "light",
    # 宇宙要塞ダンジョン6種
    "space_solomon": "fire",
    "space_abaoaqu": "dark",
    "space_axis": "fire",
    "space_angel_halo": "light",
    "space_messiah": "water",
    "space_laplace": "dark",
}

# レイド・RPGボスの属性
BOSS_ELEMENTS: dict[str, str] = {
    "normal": "grass",
    "hard": "fire",
    "ex": "light",
    "christmas": "water",
    "birthday": "light",
    "anniversary": "light",
    "legend": "dark",
    "ice_empress": "water",
    "kraken": "water",
    "crimson_wyrm": "fire",
    "nine_tails": "fire",
    "thunder_titan": "light",
    "abyss_lord": "dark",
    "chronos": "dark",
    "seraphim": "light",
    "omega_star": "dark",
    "leviathan": "water",
    "valhalla": "light",
    "noctis": "dark",
    "omega": "light",
    "halloween": "dark",
    "newyear": "fire",
    "nightmare": "dark",
    "catastrophe": "fire",
    "apocalypse": "light",
    # 追加9レイドボス
    "inferno_titan": "fire",
    "glacier_dragon": "water",
    "eclipse_valkyrie": "dark",
    "chronos_emperor": "dark",
    "abyss_leviathan": "water",
    "radiant_seraph": "light",
    "chaos_bahamut": "fire",
    "eternity_void": "dark",
    "genesis_god": "light",
    # 巨大MAレイドボス6種
    "ma_big_arc": "grass",
    "ma_red_comet": "fire",
    "ma_psycho_destroyer": "dark",
    "ma_neo_astral": "light",
    "ma_devil_colony": "dark",
    "ma_neo_zeon_omega": "fire",
    # RPGバトル用ボス
    "solo_trial": "grass",
    "solo_knight": "dark",
    "solo_dragon": "fire",
    "coop_final": "dark",
    "coop_dragon": "fire",
    "coop_seraph": "light",
}


def normalize_element(element: str | None, species: str = "dog") -> str:
    if element and element in ELEMENTS:
        return element
    return SPECIES_DEFAULT_ELEMENT.get(species, "fire")


def element_label(element: str | None) -> str:
    info = ELEMENTS.get(element or "fire", ELEMENTS["fire"])
    return info["label"]


def element_emoji(element: str | None) -> str:
    info = ELEMENTS.get(element or "fire", ELEMENTS["fire"])
    return info["emoji"]


def element_multiplier(attacker_el: str | None, defender_el: str | None) -> float:
    """属性相性によるダメージ倍率を返す。
    - 火 > 草 > 水 > 火: 有利 2.0倍 / 不利 0.5倍
    - 光 ↔ 闇: お互いに 1.5倍
    - その他: 1.0倍
    """
    a = attacker_el if attacker_el in ELEMENTS else "fire"
    d = defender_el if defender_el in ELEMENTS else "fire"

    # 3すくみ有利（2.0倍）
    if (a, d) in (("fire", "grass"), ("grass", "water"), ("water", "fire")):
        return 2.0
    # 3すくみ不利（0.5倍）
    if (a, d) in (("fire", "water"), ("water", "grass"), ("grass", "fire")):
        return 0.5
    # 光と闇の相互弱点（1.5倍）
    if (a, d) in (("light", "dark"), ("dark", "light")):
        return 1.5
    return 1.0


def element_effectiveness_tag(mult: float) -> str:
    if mult >= 1.9:
        return "🔥**こうかは ばつぐんだ！(×2.0)**"
    if mult >= 1.4:
        return "✨**光闇共鳴！(×1.5)**"
    if mult <= 0.6:
        return "💧*いまひとつ…(×0.5)*"
    return ""


def advantageous_element_against(target_el: str | None) -> str:
    """指定属性に対して有利な属性キーを返す（UIヒント用）。"""
    return {
        "fire": "water",
        "water": "grass",
        "grass": "fire",
        "light": "dark",
        "dark": "light",
    }.get(target_el or "fire", "water")
