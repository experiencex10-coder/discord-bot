"""りすモンのジョブ（初期4職＋上級8職）・ジョブLv・専用スキル定義。"""

from __future__ import annotations

from dataclasses import dataclass

MAX_JOB_LEVEL = 20
PROMOTION_LEVEL = 10

# 初期4ジョブ
BASE_JOB_KEYS: tuple[str, ...] = ("hero", "warrior", "priest", "mage")

# 初期ジョブ＋上級ジョブ全12職
ALL_JOBS: dict[str, dict[str, object]] = {
    # === 初期ジョブ（4職）===
    "hero": {
        "name": "勇者",
        "emoji": "⚔️",
        "tier": 1,
        "parent": None,
        "promotions": ("astral_king", "lunar_paladin"),
        "flavor": "星の導きを受け、剣と光で仲間を率いる冒険者",
        "hp_mult": 1.08,
        "mp_base": 120,
        "atk_mult": 1.07,
        "def_mult": 1.06,
        "spd_mult": 1.02,
        "crit_bonus": 0.03,
        "skill_name": "星天斬・ルミナスブレイド",
        "support_skill": "聖光の癒やし・ルミエール",
        "spells": [
            {"key": "luminous_blade", "name": "星天斬・ルミナスブレイド", "mp": 24, "kind": "dmg", "power": 2.15, "desc": "星光を纏う聖剣で敵を切り裂く特大斬撃"},
            {"key": "lumiere_heal", "name": "聖光の癒やし・ルミエール", "mp": 14, "kind": "heal_self", "power": 0.45, "desc": "聖なる光で自分のHPを大きく回復"},
        ],
    },
    "warrior": {
        "name": "戦士",
        "emoji": "🛡️",
        "tier": 1,
        "parent": None,
        "promotions": ("crimson_blademaster", "aegis_guardian"),
        "flavor": "強靭な肉体と不屈の闘志で前線を支える猛者",
        "hp_mult": 1.12,
        "mp_base": 96,
        "atk_mult": 1.07,
        "def_mult": 1.08,
        "spd_mult": 0.96,
        "crit_bonus": 0.03,
        "skill_name": "蒼狼覇撃・フェンリルファング",
        "support_skill": "聖盾結界・イージスウォール",
        "spells": [
            {"key": "fenrir_fang", "name": "蒼狼覇撃・フェンリルファング", "mp": 18, "kind": "dmg", "power": 2.00, "desc": "蒼き闘気を爆発させる渾身の一撃"},
            {"key": "aegis_wall", "name": "聖盾結界・イージスウォール", "mp": 12, "kind": "buff_def", "power": 0.35, "desc": "2ターン味方全体の被ダメを大幅軽減"},
        ],
    },
    "priest": {
        "name": "僧侶",
        "emoji": "✨",
        "tier": 1,
        "parent": None,
        "promotions": ("seraph_archbishop", "star_sage"),
        "flavor": "星天の祈りで傷を癒やし、聖なる光で闇を祓う癒やし手",
        "hp_mult": 1.08,
        "mp_base": 210,
        "atk_mult": 1.04,
        "def_mult": 1.10,
        "spd_mult": 1.02,
        "crit_bonus": 0.03,
        "skill_name": "天界裁光・セラフィムレイ",
        "support_skill": "星導の福音・セレスティアルヒール",
        "spells": [
            {"key": "celestial_heal", "name": "星導の福音・セレスティアルヒール", "mp": 22, "kind": "heal_all", "power": 0.42, "desc": "黄金の聖域で味方全員のHPを大回復"},
            {"key": "seraphim_ray", "name": "天界裁光・セラフィムレイ", "mp": 18, "kind": "dmg", "power": 1.85, "desc": "天より降り注ぐ聖光で敵を浄化"},
        ],
    },
    "mage": {
        "name": "魔法使い",
        "emoji": "🔮",
        "tier": 1,
        "parent": None,
        "promotions": ("celestial_archmage", "chrono_spellblade"),
        "flavor": "星屑と紅蓮の魔力を操り、戦局を覆す神秘の術師",
        "hp_mult": 1.00,
        "mp_base": 240,
        "atk_mult": 1.12,
        "def_mult": 0.98,
        "spd_mult": 1.05,
        "crit_bonus": 0.04,
        "skill_name": "紅蓮星雨・アストラルメテオ",
        "support_skill": "星辰覚醒・アルカナブースト",
        "spells": [
            {"key": "astral_meteor", "name": "紅蓮星雨・アストラルメテオ", "mp": 28, "kind": "dmg", "power": 2.45, "desc": "無数の星屑と紅蓮の魔力を降り注ぐ極大魔法"},
            {"key": "arcana_boost", "name": "星辰覚醒・アルカナブースト", "mp": 16, "kind": "buff_atk", "power": 0.30, "desc": "2ターン味方全体の攻撃力を大幅強化"},
        ],
    },
    # === 上級ジョブ（8職：ジョブLv.10で転職可能）===
    "astral_king": {
        "name": "星剣の聖王",
        "emoji": "🌟",
        "tier": 2,
        "parent": "hero",
        "promotions": (),
        "flavor": "星界の聖剣を統べる伝説の王。攻守すべてが高次元",
        "hp_mult": 1.20,
        "mp_base": 180,
        "atk_mult": 1.22,
        "def_mult": 1.15,
        "spd_mult": 1.10,
        "crit_bonus": 0.06,
        "skill_name": "星界創滅・アストラルカリバー",
        "support_skill": "王冠の加護・ソブリンブレス",
        "spells": [
            {"key": "astral_caliber", "name": "星界創滅・アストラルカリバー", "mp": 28, "kind": "dmg", "power": 2.40, "desc": "星界の光を収束させた聖王の極大斬撃"},
            {"key": "sovereign_bless", "name": "王冠の加護・ソブリンブレス", "mp": 18, "kind": "buff_atk", "power": 0.34, "desc": "味方全体の攻撃力を大幅強化"},
        ],
    },
    "lunar_paladin": {
        "name": "月光の騎士王",
        "emoji": "🌙",
        "tier": 2,
        "parent": "hero",
        "promotions": (),
        "flavor": "白銀の月光を纏い、仲間を守り抜く気高き聖騎士",
        "hp_mult": 1.24,
        "mp_base": 195,
        "atk_mult": 1.15,
        "def_mult": 1.22,
        "spd_mult": 1.07,
        "crit_bonus": 0.05,
        "skill_name": "月輪聖斬・ルナティックセイバー",
        "support_skill": "白銀聖域・シルバームーン",
        "spells": [
            {"key": "lunatic_saber", "name": "月輪聖斬・ルナティックセイバー", "mp": 24, "kind": "dmg", "power": 2.28, "desc": "月輪の刃で闇を断ち切る聖斬"},
            {"key": "silver_moon", "name": "白銀聖域・シルバームーン", "mp": 20, "kind": "heal_all", "power": 0.44, "desc": "白銀の月光で味方全員を癒やす"},
        ],
    },
    "crimson_blademaster": {
        "name": "紅蓮の剣聖",
        "emoji": "🔥",
        "tier": 2,
        "parent": "warrior",
        "promotions": (),
        "flavor": "一閃で嵐を起こす紅蓮の達人。鋭い火力と会心を誇る",
        "hp_mult": 1.16,
        "mp_base": 140,
        "atk_mult": 1.28,
        "def_mult": 1.10,
        "spd_mult": 1.14,
        "crit_bonus": 0.09,
        "skill_name": "煉獄閃・クリムゾンテンペスト",
        "support_skill": "覇王闘気・バーサークソウル",
        "spells": [
            {"key": "crimson_tempest", "name": "煉獄閃・クリムゾンテンペスト", "mp": 24, "kind": "dmg", "power": 2.48, "desc": "紅蓮の剣嵐で敵を焼き尽くす究極剣技"},
            {"key": "berserk_soul", "name": "覇王闘気・バーサークソウル", "mp": 16, "kind": "buff_atk", "power": 0.36, "desc": "覇王の闘気で味方全体の攻撃力を覚醒"},
        ],
    },
    "aegis_guardian": {
        "name": "蒼穹の守護騎士",
        "emoji": "🏰",
        "tier": 2,
        "parent": "warrior",
        "promotions": (),
        "flavor": "いかなる災厄も跳ね返す不落の聖盾。鉄壁の守り手",
        "hp_mult": 1.30,
        "mp_base": 150,
        "atk_mult": 1.12,
        "def_mult": 1.30,
        "spd_mult": 0.98,
        "crit_bonus": 0.05,
        "skill_name": "天砕衝撃・タイタンブレイカー",
        "support_skill": "絶対守護・インヴィンシブルイージス",
        "spells": [
            {"key": "titan_breaker", "name": "天砕衝撃・タイタンブレイカー", "mp": 22, "kind": "dmg", "power": 2.25, "desc": "巨神の一撃のごとき重厚な破砕撃"},
            {"key": "invincible_aegis", "name": "絶対守護・インヴィンシブルイージス", "mp": 16, "kind": "buff_def", "power": 0.40, "desc": "不落の聖盾で味方全体の被ダメを激減"},
        ],
    },
    "seraph_archbishop": {
        "name": "天界の大司教",
        "emoji": "🕊️",
        "tier": 2,
        "parent": "priest",
        "promotions": (),
        "flavor": "熾天使の祝福を降ろす最高位の聖職者。極上の癒やし手",
        "hp_mult": 1.22,
        "mp_base": 290,
        "atk_mult": 1.12,
        "def_mult": 1.22,
        "spd_mult": 1.10,
        "crit_bonus": 0.06,
        "skill_name": "聖罰の星光・ディヴァインジャッジ",
        "support_skill": "天界奇跡・セラフィムブレッシング",
        "spells": [
            {"key": "seraphim_blessing", "name": "天界奇跡・セラフィムブレッシング", "mp": 26, "kind": "heal_all", "power": 0.56, "desc": "天界の奇跡で味方全員のHPを特大回復"},
            {"key": "divine_judge", "name": "聖罰の星光・ディヴァインジャッジ", "mp": 24, "kind": "dmg", "power": 2.28, "desc": "星天の裁きで敵に聖なる大ダメージ"},
        ],
    },
    "star_sage": {
        "name": "星詠みの賢者",
        "emoji": "☀️",
        "tier": 2,
        "parent": "priest",
        "promotions": (),
        "flavor": "星々の理を解き明かし、回復と星魔法の両方を極めた賢者",
        "hp_mult": 1.16,
        "mp_base": 310,
        "atk_mult": 1.22,
        "def_mult": 1.16,
        "spd_mult": 1.12,
        "crit_bonus": 0.07,
        "skill_name": "星辰崩壊・ギャラクシーノヴァ",
        "support_skill": "星導の祈り・アストラルサンクチュアリ",
        "spells": [
            {"key": "galaxy_nova", "name": "星辰崩壊・ギャラクシーノヴァ", "mp": 28, "kind": "dmg", "power": 2.45, "desc": "銀河の超新星爆発を呼び起こす星魔法"},
            {"key": "astral_sanctuary", "name": "星導の祈り・アストラルサンクチュアリ", "mp": 22, "kind": "heal_all", "power": 0.48, "desc": "星導の聖域で味方全員の傷を癒やす"},
        ],
    },
    "celestial_archmage": {
        "name": "星穹の大魔導師",
        "emoji": "🌌",
        "tier": 2,
        "parent": "mage",
        "promotions": (),
        "flavor": "星穹の魔力を自在に操る究極の魔導師。高火力の星魔法を放つ",
        "hp_mult": 1.10,
        "mp_base": 340,
        "atk_mult": 1.30,
        "def_mult": 1.08,
        "spd_mult": 1.14,
        "crit_bonus": 0.08,
        "skill_name": "終焉星墜・カタストロフィメテオ",
        "support_skill": "魔導極限・インフィニティアルカナ",
        "spells": [
            {"key": "catastrophe_meteor", "name": "終焉星墜・カタストロフィメテオ", "mp": 32, "kind": "dmg", "power": 2.58, "desc": "終焉の星々を降らせる禁呪クラスの極大魔法"},
            {"key": "infinity_arcana", "name": "魔導極限・インフィニティアルカナ", "mp": 20, "kind": "buff_atk", "power": 0.38, "desc": "無限の魔力で味方全体の攻撃力を極限強化"},
        ],
    },
    "chrono_spellblade": {
        "name": "時空の魔導騎士",
        "emoji": "⏳",
        "tier": 2,
        "parent": "mage",
        "promotions": (),
        "flavor": "時空を斬り裂く魔剣を操る高速の魔導騎士",
        "hp_mult": 1.15,
        "mp_base": 265,
        "atk_mult": 1.22,
        "def_mult": 1.12,
        "spd_mult": 1.22,
        "crit_bonus": 0.08,
        "skill_name": "時空裂斬・クロノスディメンション",
        "support_skill": "加速詠唱・タイムアクセラレーション",
        "spells": [
            {"key": "chronos_dimension", "name": "時空裂斬・クロノスディメンション", "mp": 26, "kind": "dmg", "power": 2.42, "desc": "時空ごと敵を切り裂く超高速の次元斬"},
            {"key": "time_acceleration", "name": "加速詠唱・タイムアクセラレーション", "mp": 18, "kind": "buff_atk", "power": 0.34, "desc": "時の加速で味方全体の火力を大幅引き上げ"},
        ],
    },
}

SPECIES_DEFAULT_JOB: dict[str, str] = {
    "dog": "hero",
    "cat": "warrior",
    "owl": "priest",
    "fox": "mage",
    "dragon": "hero",
    "unicorn": "priest",
    "phoenix": "mage",
    "fenrir": "warrior",
    "carbuncle": "priest",
    "griffin": "hero",
    "snow_rabbit": "mage",
    "star_slime": "warrior",
}


def job_xp_to_next(level: int) -> int:
    """ジョブLvを1上げるのに必要なジョブ経験値。Lv.1→10は合計約330XP（バトル約8〜12戦）。"""
    if level >= MAX_JOB_LEVEL:
        return 0
    return 20 + (level - 1) * 4


def job_level_progress(job_xp: int) -> tuple[int, int, int]:
    """(job_level, into_level_xp, need_for_next) を返す。"""
    remaining = max(0, int(job_xp))
    lv = 1
    while lv < MAX_JOB_LEVEL:
        need = job_xp_to_next(lv)
        if remaining < need:
            return lv, remaining, need
        remaining -= need
        lv += 1
    return MAX_JOB_LEVEL, 0, 0


def get_job_info(job_key: str) -> dict[str, object]:
    return ALL_JOBS.get(job_key, ALL_JOBS["hero"])


def default_job_for_species(species: str) -> str:
    return SPECIES_DEFAULT_JOB.get(species, "hero")


def available_promotions(job_key: str, job_level: int) -> list[str]:
    """現在ジョブとジョブLvから転職可能な上級ジョブキー一覧を返す。"""
    if job_level < PROMOTION_LEVEL:
        return []
    info = get_job_info(job_key)
    if int(info["tier"]) == 1:
        return list(info["promotions"])  # type: ignore[arg-type]
    # すでに上級ジョブの場合、同じ系統のもう一方の上級ジョブへ転向可能
    parent = info.get("parent")
    if isinstance(parent, str) and parent in ALL_JOBS:
        return [k for k in ALL_JOBS[parent]["promotions"] if k != job_key]  # type: ignore[union-attr]
    return []


@dataclass(frozen=True)
class PetJob:
    job_key: str
    job_xp: int

    @property
    def info(self) -> dict[str, object]:
        return get_job_info(self.job_key)

    @property
    def name(self) -> str:
        return str(self.info["name"])

    @property
    def emoji(self) -> str:
        return str(self.info["emoji"])

    @property
    def tier(self) -> int:
        return int(self.info["tier"])

    @property
    def level(self) -> int:
        return job_level_progress(self.job_xp)[0]

    @property
    def can_promote(self) -> bool:
        return self.tier == 1 and self.level >= PROMOTION_LEVEL
