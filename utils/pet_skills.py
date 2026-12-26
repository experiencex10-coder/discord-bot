"""ペットのスキルポイント（SP）・スキル習得＆装備（最大3枠）定義。"""

from __future__ import annotations

from dataclasses import dataclass

MAX_EQUIP_SKILLS = 3


@dataclass(frozen=True)
class PetSkillDef:
    key: str
    name: str
    emoji: str
    kind: str  # "passive" | "active"
    sp_cost: int
    desc: str
    hp_mult: float = 0.0
    atk_mult: float = 0.0
    def_mult: float = 0.0
    spd_mult: float = 0.0
    crit_bonus: float = 0.0
    override_skill_name: str | None = None
    override_skill_emoji: str | None = None


PET_SKILLS: dict[str, PetSkillDef] = {
    # パッシブスキル（8種）
    "might": PetSkillDef(
        "might", "剛腕の心得", "⚔️", "passive", 2,
        "攻撃 +12%", atk_mult=0.12,
    ),
    "iron_wall": PetSkillDef(
        "iron_wall", "鉄壁の守護", "🛡️", "passive", 2,
        "防御 +14%", def_mult=0.14,
    ),
    "vitality": PetSkillDef(
        "vitality", "不屈の生命力", "❤️", "passive", 2,
        "最大HP +15%", hp_mult=0.15,
    ),
    "swiftness": PetSkillDef(
        "swiftness", "疾風迅雷", "💨", "passive", 2,
        "素早さ +15%", spd_mult=0.15,
    ),
    "keen_eye": PetSkillDef(
        "keen_eye", "急所見切り", "🎯", "passive", 3,
        "会心率 +8%", crit_bonus=0.08,
    ),
    "fighting_spirit": PetSkillDef(
        "fighting_spirit", "闘志昂揚", "🔥", "passive", 4,
        "攻撃 +10% / 会心率 +6%", atk_mult=0.10, crit_bonus=0.06,
    ),
    "sanctuary": PetSkillDef(
        "sanctuary", "聖域の加護", "✨", "passive", 4,
        "最大HP +12% / 防御 +12%", hp_mult=0.12, def_mult=0.12,
    ),
    "star_aura": PetSkillDef(
        "star_aura", "星導の覇気", "👑", "passive", 6,
        "全ステータス +10% / 会心率 +5%",
        hp_mult=0.10, atk_mult=0.10, def_mult=0.10, spd_mult=0.10, crit_bonus=0.05,
    ),
    # アクティブ必殺スキル（4種：装備すると固有必殺技が進化！）
    "thunder_edge": PetSkillDef(
        "thunder_edge", "雷光閃・サンダーエッジ", "⚡", "active", 4,
        "攻撃+8% / 素早さ+8% / 必殺技が『雷光閃・サンダーエッジ』に変化",
        atk_mult=0.08, spd_mult=0.08,
        override_skill_name="雷光閃・サンダーエッジ", override_skill_emoji="⚡",
    ),
    "blizzard_nova": PetSkillDef(
        "blizzard_nova", "絶対零度・ブリザードノヴァ", "❄️", "active", 5,
        "攻撃+10% / 防御+8% / 必殺技が『絶対零度・ブリザードノヴァ』に変化",
        atk_mult=0.10, def_mult=0.08,
        override_skill_name="絶対零度・ブリザードノヴァ", override_skill_emoji="❄️",
    ),
    "eclipse_dance": PetSkillDef(
        "eclipse_dance", "月影乱舞・エクリプスダンス", "🌙", "active", 5,
        "素早さ+12% / 会心+10% / 必殺技が『月影乱舞・エクリプスダンス』に変化",
        spd_mult=0.12, crit_bonus=0.10,
        override_skill_name="月影乱舞・エクリプスダンス", override_skill_emoji="🌙",
    ),
    "starlight_end": PetSkillDef(
        "starlight_end", "星天極光・スターライトエンド", "🌟", "active", 8,
        "HP+12% / 攻撃+16% / 会心+10% / 奥義『星天極光・スターライトエンド』解放",
        hp_mult=0.12, atk_mult=0.16, crit_bonus=0.10,
        override_skill_name="星天極光・スターライトエンド", override_skill_emoji="🌟",
    ),
}


def total_skill_points(pet_level: int) -> int:
    """ペットの現在レベルに応じた獲得総SP（Lv.1=1SP、Lv.2ごとに+1SP、Lv.100=51SP）。"""
    return 1 + max(0, int(pet_level)) // 2


def spent_skill_points(learned_keys: list[str] | set[str]) -> int:
    return sum(PET_SKILLS[k].sp_cost for k in learned_keys if k in PET_SKILLS)


def available_skill_points(pet_level: int, learned_keys: list[str] | set[str]) -> int:
    return max(0, total_skill_points(pet_level) - spent_skill_points(learned_keys))
