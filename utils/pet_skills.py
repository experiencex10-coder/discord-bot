"""ペットのスキルポイント（SP）・スキル習得＆Lv強化（最大Lv.5）・ジョブ専用スキル・
ダンジョン限定スキル書・特殊効果（吸血／バリア／状態異常／反射／リジェネ）定義。
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_EQUIP_SKILLS = 3
MAX_SKILL_LEVEL = 5

# スキルLvごとの効果倍率（Lv.1=1.0倍 〜 Lv.5=1.6倍）
SKILL_LEVEL_MULTS: dict[int, float] = {
    1: 1.00,
    2: 1.15,
    3: 1.30,
    4: 1.45,
    5: 1.60,
}

JOB_FAMILY_LABELS: dict[str, str] = {
    "hero": "⚔️ 勇者系",
    "warrior": "🛡️ 戦士系",
    "priest": "✨ 僧侶系",
    "mage": "🔮 魔法使い系",
}

SKILL_CATEGORY_LABELS: dict[str, str] = {
    "general": "📘 汎用スキル",
    "job": "🎖️ ジョブ専用",
    "book": "📖 秘伝スキル書",
}


@dataclass(frozen=True)
class PetSkillDef:
    key: str
    name: str
    emoji: str
    kind: str  # "passive" | "active"
    sp_cost: int
    desc: str
    category: str = "general"  # "general" | "job" | "book"
    upgrade_sp_cost: int = 1
    hp_mult: float = 0.0
    atk_mult: float = 0.0
    def_mult: float = 0.0
    spd_mult: float = 0.0
    crit_bonus: float = 0.0
    # 特殊効果（Lv.1 基準値：スキルLvでスケール）
    lifesteal_rate: float = 0.0
    barrier_ratio: float = 0.0
    regen_ratio: float = 0.0
    reflect_rate: float = 0.0
    poison_chance: float = 0.0
    burn_chance: float = 0.0
    stun_chance: float = 0.0
    status_resist: float = 0.0
    # 制限・解放条件
    job_family: str | None = None
    required_book: str | None = None
    # 必殺技上書き
    override_skill_name: str | None = None
    override_skill_emoji: str | None = None


PET_SKILLS: dict[str, PetSkillDef] = {
    # =========================================================================
    # 1. 汎用スキル（12種：パッシブ8 + アクティブ4）
    # =========================================================================
    "might": PetSkillDef(
        "might", "剛腕の心得", "⚔️", "passive", 2,
        "攻撃 +12%", category="general", upgrade_sp_cost=1,
        atk_mult=0.12,
    ),
    "iron_wall": PetSkillDef(
        "iron_wall", "鉄壁の守護", "🛡️", "passive", 2,
        "防御 +14%", category="general", upgrade_sp_cost=1,
        def_mult=0.14,
    ),
    "vitality": PetSkillDef(
        "vitality", "不屈の生命力", "❤️", "passive", 2,
        "最大HP +15%", category="general", upgrade_sp_cost=1,
        hp_mult=0.15,
    ),
    "swiftness": PetSkillDef(
        "swiftness", "疾風迅雷", "💨", "passive", 2,
        "素早さ +15%", category="general", upgrade_sp_cost=1,
        spd_mult=0.15,
    ),
    "keen_eye": PetSkillDef(
        "keen_eye", "急所見切り", "🎯", "passive", 3,
        "会心率 +8%", category="general", upgrade_sp_cost=1,
        crit_bonus=0.08,
    ),
    "fighting_spirit": PetSkillDef(
        "fighting_spirit", "闘志昂揚", "🔥", "passive", 4,
        "攻撃 +10% / 会心率 +6%", category="general", upgrade_sp_cost=1,
        atk_mult=0.10, crit_bonus=0.06,
    ),
    "sanctuary": PetSkillDef(
        "sanctuary", "聖域の加護", "✨", "passive", 4,
        "最大HP +12% / 防御 +12%", category="general", upgrade_sp_cost=1,
        hp_mult=0.12, def_mult=0.12,
    ),
    "star_aura": PetSkillDef(
        "star_aura", "星導の覇気", "👑", "passive", 6,
        "全ステータス +7% / 会心率 +4%", category="general", upgrade_sp_cost=2,
        hp_mult=0.07, atk_mult=0.07, def_mult=0.07, spd_mult=0.07, crit_bonus=0.04,
    ),
    "thunder_edge": PetSkillDef(
        "thunder_edge", "雷光閃・サンダーエッジ", "⚡", "active", 4,
        "攻撃+7% / 素早さ+7% / 必殺技進化『雷光閃・サンダーエッジ』",
        category="general", upgrade_sp_cost=1,
        atk_mult=0.07, spd_mult=0.07,
        override_skill_name="雷光閃・サンダーエッジ", override_skill_emoji="⚡",
    ),
    "blizzard_nova": PetSkillDef(
        "blizzard_nova", "絶対零度・ブリザードノヴァ", "❄️", "active", 5,
        "攻撃+8% / 防御+7% / 必殺技進化『絶対零度・ブリザードノヴァ』",
        category="general", upgrade_sp_cost=2,
        atk_mult=0.08, def_mult=0.07,
        override_skill_name="絶対零度・ブリザードノヴァ", override_skill_emoji="❄️",
    ),
    "eclipse_dance": PetSkillDef(
        "eclipse_dance", "月影乱舞・エクリプスダンス", "🌙", "active", 5,
        "素早さ+10% / 会心+7% / 必殺技進化『月影乱舞・エクリプスダンス』",
        category="general", upgrade_sp_cost=2,
        spd_mult=0.10, crit_bonus=0.07,
        override_skill_name="月影乱舞・エクリプスダンス", override_skill_emoji="🌙",
    ),
    "starlight_end": PetSkillDef(
        "starlight_end", "星天極光・スターライトエンド", "🌟", "active", 8,
        "HP+8% / 攻撃+11% / 会心+6% / 奥義『星天極光・スターライトエンド』",
        category="general", upgrade_sp_cost=2,
        hp_mult=0.08, atk_mult=0.11, crit_bonus=0.06,
        override_skill_name="星天極光・スターライトエンド", override_skill_emoji="🌟",
    ),
    # リスダム専用スキル（全7種：/pet skill から習得・Lv強化・装備可能）
    "trans_am": PetSkillDef(
        "trans_am", "ハイパーブースト（紅蓮加速）", "🔴", "passive", 6,
        "【リスダム機構】攻撃+11% / 素早さ+14% / 会心+5%",
        category="general", upgrade_sp_cost=2,
        atk_mult=0.11, spd_mult=0.14, crit_bonus=0.05,
    ),
    "limiter_release": PetSkillDef(
        "limiter_release", "リミッター解除", "🔓", "passive", 7,
        "【リスダム機構】攻撃+13% / 素早さ+12% / 会心+7%",
        category="general", upgrade_sp_cost=2,
        atk_mult=0.13, spd_mult=0.12, crit_bonus=0.07,
    ),
    "gund_arm": PetSkillDef(
        "gund_arm", "リス・リンク（星核同調）", "💠", "passive", 7,
        "【リスダム機構】全ステ+8% / 開幕障壁14% / 異常耐性+20%",
        category="general", upgrade_sp_cost=2,
        hp_mult=0.08, atk_mult=0.08, def_mult=0.08, spd_mult=0.08,
        barrier_ratio=0.14, status_resist=0.20,
    ),
    "twin_buster_skill": PetSkillDef(
        "twin_buster_skill", "ツイン・スターバスター", "💥", "active", 8,
        "【極大星砲】攻撃+14% / 会心+7% / 奥義『ツイン・スターバスター最大出力』",
        category="general", upgrade_sp_cost=2,
        atk_mult=0.14, crit_bonus=0.07,
        override_skill_name="ツイン・スターバスター最大出力", override_skill_emoji="💥",
    ),
    "twin_satellite_skill": PetSkillDef(
        "twin_satellite_skill", "ツイン・ムーンキャノン", "🌙", "active", 8,
        "【月光極大砲】HP+10% / 攻撃+14% / 奥義『ツイン・ムーンキャノン発射』",
        category="general", upgrade_sp_cost=2,
        hp_mult=0.10, atk_mult=0.14,
        override_skill_name="ツイン・ムーンキャノン発射", override_skill_emoji="🌙",
    ),
    "photon_torpedo_skill": PetSkillDef(
        "photon_torpedo_skill", "アストラル・トルピード", "⚛️", "active", 9,
        "【星光魚雷】攻撃+12% / 吸血9% / 火傷22% / 奥義『アストラル・トルピード』",
        category="general", upgrade_sp_cost=2,
        atk_mult=0.12, lifesteal_rate=0.09, burn_chance=0.22,
        override_skill_name="アストラル・トルピード", override_skill_emoji="⚛️",
    ),
    "moonlight_butterfly": PetSkillDef(
        "moonlight_butterfly", "星塵の蝶翼（スターバタフライ）", "🦋", "active", 10,
        "【究極奥義】全ステ+9% / 毎T再生6% / 反射14% / 奥義『スターダスト・バタフライ！』",
        category="general", upgrade_sp_cost=3,
        hp_mult=0.09, atk_mult=0.09, def_mult=0.09, spd_mult=0.09,
        regen_ratio=0.06, reflect_rate=0.14,
        override_skill_name="スターダスト・バタフライ！", override_skill_emoji="🦋",
    ),
    # =========================================================================
    # 2. ジョブ専用スキル（4系統・全8種：初期職＆上級職で習得・装備可能）
    # =========================================================================
    "hero_oath": PetSkillDef(
        "hero_oath", "聖剣の誓い", "⚔️", "passive", 4,
        "【勇者系専用】攻撃+9% / 毎ターンHP+4%自動回復（リジェネ）",
        category="job", upgrade_sp_cost=1, job_family="hero",
        atk_mult=0.09, regen_ratio=0.04,
    ),
    "hero_radiance": PetSkillDef(
        "hero_radiance", "王者の威光・グランドクロス", "🌟", "active", 6,
        "【勇者系専用】攻撃+10% / 会心+5% / 火傷付与16% / 必殺技進化",
        category="job", upgrade_sp_cost=2, job_family="hero",
        atk_mult=0.10, crit_bonus=0.05, burn_chance=0.16,
        override_skill_name="王者の威光・グランドクロス", override_skill_emoji="🌟",
    ),
    "warrior_counter": PetSkillDef(
        "warrior_counter", "不屈の反撃", "🛡️", "passive", 4,
        "【戦士系専用】防御+11% / 被ダメの13%を相手へ反射",
        category="job", upgrade_sp_cost=1, job_family="warrior",
        def_mult=0.11, reflect_rate=0.13,
    ),
    "warrior_bloodlust": PetSkillDef(
        "warrior_bloodlust", "修羅の血気", "🩸", "passive", 5,
        "【戦士系専用】攻撃+9% / 与ダメの11%をHP吸収（吸血）",
        category="job", upgrade_sp_cost=2, job_family="warrior",
        atk_mult=0.09, lifesteal_rate=0.11,
    ),
    "priest_barrier": PetSkillDef(
        "priest_barrier", "聖域の絶対障壁", "🔰", "passive", 4,
        "【僧侶系専用】防御+8% / 開幕に最大HP15%分のバリア展開",
        category="job", upgrade_sp_cost=1, job_family="priest",
        def_mult=0.08, barrier_ratio=0.15,
    ),
    "priest_blessing": PetSkillDef(
        "priest_blessing", "天界の祝福", "🕊️", "passive", 5,
        "【僧侶系専用】最大HP+8% / 毎ターンHP+6%回復 / 状態異常耐性+35%",
        category="job", upgrade_sp_cost=2, job_family="priest",
        hp_mult=0.08, regen_ratio=0.06, status_resist=0.35,
    ),
    "mage_burn": PetSkillDef(
        "mage_burn", "紅蓮の業火", "🔥", "passive", 4,
        "【魔法使い系専用】攻撃+9% / 攻撃時24%で火傷付与（継続ダメ＋敵火力低下）",
        category="job", upgrade_sp_cost=1, job_family="mage",
        atk_mult=0.09, burn_chance=0.24,
    ),
    "mage_chrono": PetSkillDef(
        "mage_chrono", "時空の呪縛", "⏳", "passive", 6,
        "【魔法使い系専用】素早さ+10% / 攻撃時14%でスタン（1T行動不能）",
        category="job", upgrade_sp_cost=2, job_family="mage",
        spd_mult=0.10, stun_chance=0.14,
    ),
    # =========================================================================
    # 3. ダンジョン限定「スキル書」秘伝スキル（全6種）
    # =========================================================================
    "vampire_fang": PetSkillDef(
        "vampire_fang", "紅月の吸血牙", "🩸", "passive", 3,
        "【秘伝書】攻撃+6% / 与ダメの12%をHP吸収（吸血）",
        category="book", upgrade_sp_cost=1, required_book="book_vampire",
        atk_mult=0.06, lifesteal_rate=0.12,
    ),
    "aegis_barrier": PetSkillDef(
        "aegis_barrier", "古代の星盾バリア", "🔰", "passive", 3,
        "【秘伝書】防御+8% / 開幕に最大HP16%分のダメージ吸収バリア",
        category="book", upgrade_sp_cost=1, required_book="book_aegis",
        def_mult=0.08, barrier_ratio=0.16,
    ),
    "venom_blade": PetSkillDef(
        "venom_blade", "紫煙の猛毒刃", "☠️", "passive", 3,
        "【秘伝書】攻撃+6% / 攻撃時26%で猛毒付与（毎T継続ダメージ）",
        category="book", upgrade_sp_cost=1, required_book="book_venom",
        atk_mult=0.06, poison_chance=0.26,
    ),
    "thunder_chain": PetSkillDef(
        "thunder_chain", "天罰の雷鎖", "⚡", "passive", 4,
        "【秘伝書】会心+5% / 攻撃時14%でスタン（1T行動不能）",
        category="book", upgrade_sp_cost=2, required_book="book_paralysis",
        crit_bonus=0.05, stun_chance=0.14,
    ),
    "mirror_reflect": PetSkillDef(
        "mirror_reflect", "月鏡の反射結界", "🪞", "passive", 4,
        "【秘伝書】防御+9% / 被ダメの15%を相手へ反射",
        category="book", upgrade_sp_cost=2, required_book="book_reflect",
        def_mult=0.09, reflect_rate=0.15,
    ),
    "genesis_aura": PetSkillDef(
        "genesis_aura", "創世の光輪・ジェネシスオーラ", "👑", "active", 6,
        "【秘伝書】全ステ+7% / 会心+4% / 吸血7% / 開幕障壁10% / 必殺技進化",
        category="book", upgrade_sp_cost=2, required_book="book_genesis",
        hp_mult=0.07, atk_mult=0.07, def_mult=0.07, spd_mult=0.07, crit_bonus=0.04,
        lifesteal_rate=0.07, barrier_ratio=0.10,
        override_skill_name="創世の光輪・ジェネシスオーラ", override_skill_emoji="👑",
    ),
}

# ダンジョンごとの限定スキル書ドロップ設定: tier_key -> (book_item_key, base_drop_chance)
DUNGEON_SKILL_BOOKS: dict[str, tuple[str, float]] = {
    "forest": ("book_vampire", 0.20),
    "ice_cave": ("book_vampire", 0.24),
    "ruins": ("book_aegis", 0.22),
    "sea_temple": ("book_aegis", 0.25),
    "volcano": ("book_venom", 0.24),
    "sakura_maze": ("book_venom", 0.26),
    "sky_castle": ("book_paralysis", 0.25),
    "abyss": ("book_paralysis", 0.28),
    "clock_tower": ("book_reflect", 0.28),
    "arcadia": ("book_genesis", 0.30),
    "mushroom_grove": ("book_venom", 0.22),
    "desert_pyramid": ("book_vampire", 0.24),
    "haunted_manor": ("book_vampire", 0.25),
    "crystal_mine": ("book_aegis", 0.26),
    "dragon_valley": ("book_reflect", 0.28),
    "astral_sea": ("book_genesis", 0.32),
}


def skill_level_mult(level: int) -> float:
    lv = max(1, min(MAX_SKILL_LEVEL, int(level)))
    return SKILL_LEVEL_MULTS[lv]


def job_family_for(job_key: str | None) -> str:
    """初期職・上級職キーから4大系統（hero / warrior / priest / mage）を返す。"""
    if not job_key:
        return "hero"
    from utils.pet_jobs import ALL_JOBS

    info = ALL_JOBS.get(job_key)
    if not info:
        return "hero"
    parent = info.get("parent")
    return str(parent) if parent else str(job_key)


def is_skill_usable_for_job(skill: PetSkillDef, job_key: str | None) -> bool:
    if not skill.job_family:
        return True
    return job_family_for(job_key) == skill.job_family


def total_skill_points(pet_level: int) -> int:
    """ペットの現在レベルに応じた獲得総SP（Lv.1=1SP、Lv.2ごとに+1SP、Lv.100=51SP）。"""
    return 1 + max(0, int(pet_level)) // 2


def skill_spent_sp(skill_key: str, level: int = 1) -> int:
    sk = PET_SKILLS.get(skill_key)
    if sk is None:
        return 0
    lv = max(1, min(MAX_SKILL_LEVEL, int(level)))
    return sk.sp_cost + (lv - 1) * sk.upgrade_sp_cost


def spent_skill_points(learned: dict[str, int] | list[str] | set[str]) -> int:
    if isinstance(learned, dict):
        return sum(skill_spent_sp(k, lv) for k, lv in learned.items() if k in PET_SKILLS)
    return sum(skill_spent_sp(k, 1) for k in learned if k in PET_SKILLS)


def available_skill_points(pet_level: int, learned: dict[str, int] | list[str] | set[str]) -> int:
    return max(0, total_skill_points(pet_level) - spent_skill_points(learned))


def format_skill_effect(sk: PetSkillDef, level: int = 1) -> str:
    """現在のスキルLvに応じた効果サマリーを短く返す。"""
    m = skill_level_mult(level)
    parts: list[str] = []
    if sk.hp_mult and sk.atk_mult and sk.def_mult and sk.spd_mult and (
        sk.hp_mult == sk.atk_mult == sk.def_mult == sk.spd_mult
    ):
        parts.append(f"全ステ+{int(round(sk.hp_mult * m * 100))}%")
    else:
        if sk.hp_mult:
            parts.append(f"HP+{int(round(sk.hp_mult * m * 100))}%")
        if sk.atk_mult:
            parts.append(f"攻+{int(round(sk.atk_mult * m * 100))}%")
        if sk.def_mult:
            parts.append(f"防+{int(round(sk.def_mult * m * 100))}%")
        if sk.spd_mult:
            parts.append(f"速+{int(round(sk.spd_mult * m * 100))}%")
    if sk.crit_bonus:
        parts.append(f"会心+{int(round(sk.crit_bonus * m * 100))}%")
    if sk.lifesteal_rate:
        parts.append(f"吸血{int(round(sk.lifesteal_rate * m * 100))}%")
    if sk.barrier_ratio:
        parts.append(f"障壁{int(round(sk.barrier_ratio * m * 100))}%")
    if sk.regen_ratio:
        parts.append(f"再生{int(round(sk.regen_ratio * m * 100))}%")
    if sk.reflect_rate:
        parts.append(f"反射{int(round(sk.reflect_rate * m * 100))}%")
    if sk.poison_chance:
        parts.append(f"猛毒{min(60, int(round(sk.poison_chance * m * 100)))}%")
    if sk.burn_chance:
        parts.append(f"火傷{min(60, int(round(sk.burn_chance * m * 100)))}%")
    if sk.stun_chance:
        parts.append(f"スタン{min(30, int(round(sk.stun_chance * m * 100)))}%")
    if sk.status_resist:
        parts.append(f"異常耐性{min(75, int(round(sk.status_resist * m * 100)))}%")
    if sk.override_skill_name:
        parts.append(f"必殺『{sk.override_skill_name}』")
    return " / ".join(parts) if parts else sk.desc
