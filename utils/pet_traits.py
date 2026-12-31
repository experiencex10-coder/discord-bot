"""りすモンの性格（8種）・色違い（シャイニー）・個体値（IV）システム。"""

from __future__ import annotations

import random
from dataclasses import dataclass

SHINY_BASE_RATE = 0.05   # 通常お迎え・スカウト時 5%
SHINY_EGG_RATE = 0.12    # タマゴ孵化時 12%


@dataclass(frozen=True)
class NatureDef:
    key: str
    name: str
    desc: str
    hp_mult: float = 1.0
    atk_mult: float = 1.0
    def_mult: float = 1.0
    spd_mult: float = 1.0


NATURES: dict[str, NatureDef] = {
    "adamant": NatureDef("adamant", "いじっぱり", "攻撃+10% / 防御-5%", atk_mult=1.10, def_mult=0.95),
    "jolly": NatureDef("jolly", "ようき", "素早さ+10% / 防御-5%", spd_mult=1.10, def_mult=0.95),
    "impish": NatureDef("impish", "わんぱく", "防御+10% / 素早さ-5%", def_mult=1.10, spd_mult=0.95),
    "bold": NatureDef("bold", "ずぶとい", "最大HP+10% / 攻撃-5%", hp_mult=1.10, atk_mult=0.95),
    "brave": NatureDef("brave", "ゆうかん", "攻撃+8% / 最大HP+5% / 素早さ-6%", hp_mult=1.05, atk_mult=1.08, spd_mult=0.94),
    "hasty": NatureDef("hasty", "せっかち", "素早さ+8% / 攻撃+5% / 最大HP-6%", hp_mult=0.94, atk_mult=1.05, spd_mult=1.08),
    "calm": NatureDef("calm", "おだやか", "防御+8% / 最大HP+5% / 攻撃-6%", hp_mult=1.05, atk_mult=0.94, def_mult=1.08),
    "serious": NatureDef("serious", "すなお", "バランス型（全能力+2%）", hp_mult=1.02, atk_mult=1.02, def_mult=1.02, spd_mult=1.02),
}


def get_nature(key: str | None) -> NatureDef:
    return NATURES.get(key or "serious", NATURES["serious"])


def roll_nature() -> str:
    return random.choice(list(NATURES.keys()))


def roll_shiny(*, from_egg: bool = False) -> bool:
    return random.random() < (SHINY_EGG_RATE if from_egg else SHINY_BASE_RATE)


def roll_iv_bonus(*, from_egg: bool = False, parent_a_iv: int = 0, parent_b_iv: int = 0) -> int:
    """個体値ボーナス（0〜10%）。タマゴは両親の平均から引き継ぎ＋上振れしやすい。"""
    if from_egg:
        base = (max(0, parent_a_iv) + max(0, parent_b_iv)) // 2
        return max(3, min(10, base + random.randint(0, 3)))
    return random.randint(0, 6)


def shiny_badge(is_shiny: bool) -> str:
    return "✨" if is_shiny else ""


def format_trait_line(nature_key: str | None, is_shiny: bool, iv_bonus: int) -> str:
    n = get_nature(nature_key)
    sh = "✨**色違い(シャイニー)**（全能力+4%） / " if is_shiny else ""
    return f"{sh}性格: **{n.name}**（{n.desc}） / 個体値ボーナス: **+{max(0, iv_bonus)}%**"
