"""ペット飼育の状態と保存。

満腹・ごきげん・元気・きれいさは時間とともに下がる。
記録は SQLite に即時コミットする。Botが落ちても、確定済みのペットは残る。
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PETS_DB = DATA_DIR / "pets.db"

MAX_LEVEL = 100
EVOLVE_LEVELS = {
    2: 20,
    3: 50,
}
NAME_MAX = 16
STAT_MAX = 100.0

SPECIES: dict[str, dict[str, str]] = {
    "dog": {"name": "犬", "emoji": "🐶", "flavor": "しっぽを振って待っている相棒"},
    "cat": {"name": "猫", "emoji": "🐱", "flavor": "気ままについてくる相棒"},
    "fox": {"name": "キツネ", "emoji": "🦊", "flavor": "森の匂いを知っている賢い相棒"},
    "owl": {"name": "フクロウ", "emoji": "🦉", "flavor": "夜道を静かに見守る知恵者"},
}

FORM_NAMES: dict[str, tuple[str, str, str]] = {
    "dog": ("こいぬ", "わんこ", "聖護の犬"),
    "cat": ("こねこ", "ねこ", "月影の猫"),
    "owl": ("ひなふくろう", "ふくろう", "賢者のフクロウ"),
    "fox": ("こぎつね", "きつね", "九尾のキツネ"),
    "dragon": ("蒼穹の子竜", "蒼穹の翼竜", "星天の古龍"),
    "unicorn": ("星の仔馬", "月光のユニコーン", "天駆ける聖獣"),
    "phoenix": ("紅のひな鳥", "炎翼のフェニックス", "不滅の紅蓮鳥"),
    "fenrir": ("銀の子狼", "蒼月フェンリル", "神狼フェンリル"),
    "carbuncle": ("宝石の子獣", "翠晶カーバンクル", "星晶の聖獣"),
    "griffin": ("小グリフォン", "烈風のグリフォン", "蒼天の覇王グリフォン"),
    "snow_rabbit": ("雪玉うさぎ", "銀雪のうさぎ", "月宮の聖兎ルナ"),
    "star_slime": ("ぷに星スライム", "星冠スライム", "星界王スライム"),
    # 幻のりすモン（全5種）
    "mewra": ("星の子ミュウラ", "星霊ミュウラ", "星天の幻霊ミュウラ"),
    "seraphia": ("夢幻の幼竜", "夢幻竜セラフィア", "終焉の幻星竜セラフィア"),
    "ignis": ("太陽の雛鳥", "熾炎鳥イグニス", "創世の陽神鳥イグニス"),
    "luminas": ("深海の雫獣", "蒼海姫ルミナス", "星海聖女ルミナス"),
    "sylphy": ("若葉の精霊", "世界樹の精シルフィ", "永劫の聖樹霊シルフィ"),
    # オリジナル機甲リス「リスダム」（全8機）
    "rx_stella": ("試作リスダム01", "蒼星リスダム・ステラ", "星界決戦リスダム・ステラΩ"),
    "crimson_z": ("紅蓮の試作リス", "紅蓮の流星リス・クリムゾン", "真紅の流星リス・クリムゾンΩ"),
    "freedom_wing": ("蒼翼の試作リス", "蒼翼リスダム・アストラル", "星海飛翔リスダム・アストラルΩ"),
    "psycho_unicorn": ("星晶の試作リス", "星晶リスダム・ルミナス角", "結晶覚醒リスダム・ルミナスΩ"),
    "zero_wing": ("白翼の試作リス", "白翼リスダム・セラフ", "零式天使リスダム・セラフΩ"),
    "double_x": ("月光の試作リス", "月光リスダム・ルナキャノン", "蒼月殲滅リスダム・ルナΩ"),
    "aerial_gund": ("翠星の試作リス", "翠星リスダム・エアリス", "星核同調リスダム・エアリスΩ"),
    "turn_butterfly": ("虹翼の試作リス", "虹翼リスダム・パピヨン", "創世蝶翼リスダム・パピヨンΩ"),
}

# スカウトで出会える特別なりすモン（全8種）
SPECIAL_SPECIES: dict[str, dict[str, str]] = {
    "dragon": {"name": "蒼穹の子竜", "emoji": "🐉", "flavor": "空の果てから舞い降りた特別な相棒"},
    "unicorn": {"name": "星月のユニコーン", "emoji": "🦄", "flavor": "星明かりをまとう気高い相棒"},
    "phoenix": {"name": "紅蓮のフェニックス", "emoji": "🔥", "flavor": "不滅の炎を宿す伝説の相棒"},
    "fenrir": {"name": "銀狼フェンリル", "emoji": "🐺", "flavor": "蒼月の加護を受けた誇り高き銀狼"},
    "carbuncle": {"name": "碧玉のカーバンクル", "emoji": "💎", "flavor": "額に紅玉を輝かせる幸運の聖獣"},
    "griffin": {"name": "金翼のグリフォン", "emoji": "🦅", "flavor": "黄金の翼で風を切り裂く天空の守護者"},
    "snow_rabbit": {"name": "雪うさぎルナ", "emoji": "❄️", "flavor": "月光の雪原からやってきた可憐な聖兎"},
    "star_slime": {"name": "星屑スライム", "emoji": "🌟", "flavor": "星のかけらが集まって生まれた不思議な相棒"},
}

# ダンジョン・レイド限定ドロップの「幻のりすモン」（全5種）
MYTHICAL_SPECIES: dict[str, dict[str, str]] = {
    "mewra": {"name": "星霊ミュウラ", "emoji": "🌠", "flavor": "星々の祈りから生まれた幻の光精霊"},
    "seraphia": {"name": "夢幻竜セラフィア", "emoji": "🌌", "flavor": "悪夢と星海の狭間を翔ける幻の古竜"},
    "ignis": {"name": "熾炎鳥イグニス", "emoji": "🔥", "flavor": "太陽の核を宿す不滅の幻神鳥"},
    "luminas": {"name": "蒼海姫ルミナス", "emoji": "💧", "flavor": "深海の星明かりを纏う幻の水精獣"},
    "sylphy": {"name": "世界樹の精シルフィ", "emoji": "🌿", "flavor": "世界樹の祝福を授かった幻の森精霊"},
}

# 宇宙要塞・巨大機甲レイド限定のオリジナル機甲リス「リスダム」（全8機）
MECHA_SPECIES: dict[str, dict[str, str]] = {
    "rx_stella": {"name": "蒼星リスダム・ステラ", "emoji": "🤍", "flavor": "星核のどんぐり炉を宿す伝説の白銀リスダム"},
    "crimson_z": {"name": "紅蓮の流星リス・クリムゾン", "emoji": "❤️", "flavor": "通常の3倍の機動力を誇る真紅の流星リスダム"},
    "freedom_wing": {"name": "蒼翼リスダム・アストラル", "emoji": "🪽", "flavor": "蒼き星翼を広げ全砲門を放つ自由のリスダム"},
    "psycho_unicorn": {"name": "星晶リスダム・ルミナス角", "emoji": "💜", "flavor": "星晶装甲が共鳴し無限の可能性を拓く一角リスダム"},
    "zero_wing": {"name": "白翼リスダム・セラフ", "emoji": "🕊️", "flavor": "純白の翼とツイン・スターバスターを携える天使リスダム"},
    "double_x": {"name": "月光リスダム・ルナキャノン", "emoji": "🌙", "flavor": "月光エネルギーを集束し極大砲を放つ決戦リスダム"},
    "aerial_gund": {"name": "翠星リスダム・エアリス", "emoji": "💠", "flavor": "リス・リンクとアコーンビットを自在に操る翠星リスダム"},
    "turn_butterfly": {"name": "虹翼リスダム・パピヨン", "emoji": "🦋", "flavor": "星塵の虹翼を宿す究極の古代リスダム"},
}

# 旧・3段階レベルの必要成長量。移行用。
OLD_STAGE_FOOD = {
    1: 5,
    2: 12,
}

LEGACY_SPECIES: dict[str, dict[str, str]] = {
    "slime": {"name": "スライム", "emoji": "🟢", "flavor": "ぷにぷにと寄り添う旅の相棒"},
    "dragon": {"name": "子ドラゴン", "emoji": "🐉", "flavor": "まだ小さな炎の守り手"},
    "rabbit": {"name": "ウサギ", "emoji": "🐰", "flavor": "草原を跳ねるやさしい相棒"},
}

FOOD_START = 5
FOOD_MAX = 20
VC_SECONDS_PER_FOOD = 10 * 60

# 1時間あたりの減少量
DECAY_PER_HOUR = {
    "hunger": 5.0,
    "happiness": 4.0,
    "energy": 3.0,
    "cleanliness": 3.0,
}

COOLDOWNS = {
    "feed": 15 * 60,
    "play": 10 * 60,
    "rest": 20 * 60,
    "clean": 15 * 60,
}

ACTION_LABELS = {
    "feed": "餌をあげる",
    "play": "愛でる",
    "rest": "やすむ",
    "clean": "ブラッシング",
}

PET_ACCESSORIES: dict[str, dict[str, str]] = {
    "ribbon_red": {"name": "赤いリボン", "emoji": "🎀", "desc": "頭の上に可愛らしい赤いリボンを飾ります"},
    "ribbon_pink": {"name": "ピンクのリボン", "emoji": "🩷", "desc": "ふんわり優しいピンクのリボンを飾ります"},
    "flower_sakura": {"name": "桜の花飾り", "emoji": "🌸", "desc": "春風のような桜の花飾りを添えます"},
    "glasses": {"name": "丸メガネ", "emoji": "👓", "desc": "知的な雰囲気のゴールド丸メガネを掛けます"},
    "sunglasses": {"name": "サングラス", "emoji": "🕶️", "desc": "クールに決まるブラックサングラスを掛けます"},
    "tophat": {"name": "シルクハット", "emoji": "🎩", "desc": "紳士・淑女風のクラシカルなシルクハット"},
    "witch_hat": {"name": "魔法使いの帽子", "emoji": "🧙", "desc": "星飾りのついたファンタジー風の三角帽子"},
    "halo": {"name": "天使の輪", "emoji": "😇", "desc": "頭上にふわりと輝く黄金のヘイロー"},
    "crown": {"name": "ゴールドクラウン", "emoji": "👑", "desc": "宝石が輝く王者の黄金クラウン"},
    "star_ring": {"name": "星屑オーラリング", "emoji": "✨", "desc": "周囲に煌めく星々の魔法リングを纏います"},
    "santa_hat": {"name": "サンタ帽（クリスマス限定）", "emoji": "🎅", "desc": "聖夜の赤いサンタ帽子とふわふわポンポン"},
    "reindeer_antlers": {"name": "トナカイカチューシャ（クリスマス限定）", "emoji": "🦌", "desc": "金鈴と赤いリボンが揺れるトナカイの角"},
}

ACCESSORY_SLOTS = {
    "head": "あたま",
    "face": "かお",
    "neck": "くび",
    "body": "からだ",
}

ACCESSORIES: dict[str, dict[str, str | int]] = {
    "ribbon": {"name": "リボン", "price": 480, "slot": "head", "rarity": "R"},
    "flower": {"name": "花飾り", "price": 640, "slot": "head", "rarity": "R"},
    "glasses": {"name": "丸メガネ", "price": 720, "slot": "face", "rarity": "R"},
    "monocle": {"name": "モノクル", "price": 880, "slot": "face", "rarity": "SR"},
    "bell": {"name": "鈴の首輪", "price": 560, "slot": "neck", "rarity": "R"},
    "bowtie": {"name": "蝶ネクタイ", "price": 700, "slot": "neck", "rarity": "R"},
    "brooch": {"name": "星のブローチ", "price": 860, "slot": "body", "rarity": "SR"},
    "cape": {"name": "小さなマント", "price": 1100, "slot": "body", "rarity": "SR"},
    "crown": {"name": "王冠", "price": 1500, "slot": "head", "rarity": "SR"},
    "tiara": {"name": "月のティアラ", "price": 1800, "slot": "head", "rarity": "SR"},
}

MAX_PARTY_SIZE = 6

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pets (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    species TEXT NOT NULL,
    hunger REAL NOT NULL,
    happiness REAL NOT NULL,
    energy REAL NOT NULL,
    cleanliness REAL NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    last_feed REAL NOT NULL DEFAULT 0,
    last_play REAL NOT NULL DEFAULT 0,
    last_rest REAL NOT NULL DEFAULT 0,
    last_clean REAL NOT NULL DEFAULT 0,
    food INTEGER NOT NULL DEFAULT 5,
    vc_seconds REAL NOT NULL DEFAULT 0,
    element TEXT NOT NULL DEFAULT 'fire',
    active_slot INTEGER NOT NULL DEFAULT 1,
    nature TEXT NOT NULL DEFAULT 'serious',
    is_shiny INTEGER NOT NULL DEFAULT 0,
    iv_bonus INTEGER NOT NULL DEFAULT 0,
    awakening INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_party_slots (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    name TEXT NOT NULL,
    species TEXT NOT NULL,
    element TEXT NOT NULL DEFAULT 'fire',
    hunger REAL NOT NULL,
    happiness REAL NOT NULL,
    energy REAL NOT NULL,
    cleanliness REAL NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    last_feed REAL NOT NULL DEFAULT 0,
    last_play REAL NOT NULL DEFAULT 0,
    last_rest REAL NOT NULL DEFAULT 0,
    last_clean REAL NOT NULL DEFAULT 0,
    nature TEXT NOT NULL DEFAULT 'serious',
    is_shiny INTEGER NOT NULL DEFAULT 0,
    iv_bonus INTEGER NOT NULL DEFAULT 0,
    awakening INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, slot)
);
CREATE TABLE IF NOT EXISTS pet_select_panels (
    guild_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pet_owner_panels (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_records (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    battle_wins INTEGER NOT NULL DEFAULT 0,
    battle_losses INTEGER NOT NULL DEFAULT 0,
    dungeon_clears INTEGER NOT NULL DEFAULT 0,
    raid_clears INTEGER NOT NULL DEFAULT 0,
    raid_damage_total INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_inventory (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    item_key TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, item_key)
);
CREATE TABLE IF NOT EXISTS pet_equipment (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    equip_key TEXT,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_jobs (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    job_key TEXT NOT NULL DEFAULT 'hero',
    job_xp INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_accessories (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    accessory_key TEXT,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_accessory_bag (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    qty INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, item_id)
);
CREATE TABLE IF NOT EXISTS pet_equipped (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    slot TEXT NOT NULL,
    item_id TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id, slot)
);
CREATE TABLE IF NOT EXISTS pet_skills_learned (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    skill_key TEXT NOT NULL,
    skill_level INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (guild_id, user_id, skill_key)
);
CREATE TABLE IF NOT EXISTS pet_skills_equipped (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    skill_key TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id, slot)
);
CREATE TABLE IF NOT EXISTS pet_settings (
    guild_id INTEGER PRIMARY KEY,
    battle_start_hour INTEGER,
    battle_end_hour INTEGER,
    battle_announce_channel_id INTEGER,
    raid_weekday INTEGER,
    raid_hour INTEGER,
    raid_tier TEXT,
    raid_channel_id INTEGER,
    reward_channel_id INTEGER
);
"""


def clamp(value: float) -> float:
    return max(0.0, min(STAT_MAX, float(value)))


def xp_to_next(level: int) -> int:
    """次のレベルまでに必要な成長用の餌。所持エサとは別。"""
    if level >= MAX_LEVEL:
        return 0
    return 2 + max(1, int(level)) // 4


def evolution_stage(level: int) -> int:
    level = max(1, min(MAX_LEVEL, int(level)))
    if level >= EVOLVE_LEVELS[3]:
        return 3
    if level >= EVOLVE_LEVELS[2]:
        return 2
    return 1


def _legacy_xp_to_next(level: int) -> int:
    if level >= 50:
        return 0
    return 30 + max(1, level) * 12


def _legacy_level(xp: int) -> int:
    remaining = max(0, int(xp))
    level = 1
    while level < 50:
        need = _legacy_xp_to_next(level)
        if remaining < need:
            return level
        remaining -= need
        level += 1
    return 50


def _food_curve_level(xp: int) -> int:
    remaining = max(0, int(xp))
    level = 1
    while level < 50:
        need = max(1, level) + 1
        if remaining < need:
            return level
        remaining -= need
        level += 1
    return 50


def _map_old_level(old_level: int) -> int:
    if old_level >= 30:
        return 3
    if old_level >= 10:
        return 2
    return 1


def _food_curve_total(level: int) -> int:
    level = max(1, min(int(level), 50))
    return sum(max(1, current) + 1 for current in range(1, level))


def _three_stage_level(xp: int) -> int:
    remaining = max(0, int(xp))
    if remaining >= OLD_STAGE_FOOD[1] + OLD_STAGE_FOOD[2]:
        return 3
    if remaining >= OLD_STAGE_FOOD[1]:
        return 2
    return 1


def _three_stage_total(level: int) -> int:
    if level >= 3:
        return OLD_STAGE_FOOD[1] + OLD_STAGE_FOOD[2]
    if level >= 2:
        return OLD_STAGE_FOOD[1]
    return 0


def _map_stage_to_level(stage: int) -> int:
    if stage >= 3:
        return EVOLVE_LEVELS[3]
    if stage >= 2:
        return EVOLVE_LEVELS[2]
    return 1


def total_food_for_level(level: int) -> int:
    """そのレベルに到達するまでに必要な累計の餌。Lv.1 は 0。"""
    level = max(1, min(int(level), MAX_LEVEL))
    return sum(xp_to_next(current) for current in range(1, level))


def level_progress(xp: int) -> tuple[int, int, int]:
    """(レベル, このレベルで上げた餌の数, 次までの必要数)。開始は Lv.1。"""
    remaining = max(0, int(xp))
    level = 1
    while level < MAX_LEVEL:
        need = xp_to_next(level)
        if remaining < need:
            return level, remaining, need
        remaining -= need
        level += 1
    return MAX_LEVEL, 0, 0


def growth_stage(level: int, species: str = "dog") -> str:
    forms = FORM_NAMES.get(species) or FORM_NAMES["dog"]
    return forms[evolution_stage(level) - 1]


def mood_text(pet: Pet) -> str:
    if pet.hunger < 25:
        return "おなかがすいている"
    if pet.energy < 25:
        return "つかれている"
    if pet.cleanliness < 25:
        return "よごれている"
    if pet.happiness < 25:
        return "さみしがっている"
    average = (pet.hunger + pet.happiness + pet.energy + pet.cleanliness) / 4
    if average >= 80:
        return "とてもごきげん"
    if average >= 55:
        return "ごきげん"
    return "ふつう"


def stat_bar(value: float, width: int = 10) -> str:
    filled = int(round(clamp(value) / STAT_MAX * width))
    filled = max(0, min(width, filled))
    return "█" * filled + "░" * (width - filled)


def normalize_name(raw: str) -> str | None:
    name = " ".join((raw or "").split())
    if not name or len(name) > NAME_MAX:
        return None
    if any(ch in name for ch in "@#:`"):
        return None
    return name


@dataclass
class Pet:
    guild_id: int
    user_id: int
    name: str
    species: str
    hunger: float
    happiness: float
    energy: float
    cleanliness: float
    xp: int
    created_at: float
    updated_at: float
    last_feed: float
    last_play: float
    last_rest: float
    last_clean: float
    food: int = FOOD_START
    vc_seconds: float = 0.0
    equipped: tuple[str, ...] = ()
    element: str = "fire"
    slot: int = 1
    nature: str = "serious"
    is_shiny: bool = False
    iv_bonus: int = 0
    awakening: int = 0

    @property
    def awakening_stars(self) -> str:
        lv = max(0, min(5, int(self.awakening)))
        return ("★" * lv) if lv > 0 else ""

    @property
    def is_mythical(self) -> bool:
        return self.species in MYTHICAL_SPECIES

    @property
    def is_mecha(self) -> bool:
        return self.species in MECHA_SPECIES

    @property
    def display_name_with_shiny(self) -> str:
        my = "🌠" if self.is_mythical else ("🤖" if self.is_mecha else "")
        sh = "✨" if self.is_shiny else ""
        st = f" {self.awakening_stars}" if self.awakening > 0 else ""
        return f"{my}{sh}{self.name}{st}"

    @property
    def element_label(self) -> str:
        from utils.pet_elements import element_label
        return element_label(self.element)

    @property
    def element_emoji(self) -> str:
        from utils.pet_elements import element_emoji
        return element_emoji(self.element)

    @property
    def level(self) -> int:
        return level_progress(self.xp)[0]

    @property
    def species_info(self) -> dict[str, str]:
        return (
            SPECIES.get(self.species)
            or SPECIAL_SPECIES.get(self.species)
            or MYTHICAL_SPECIES.get(self.species)
            or MECHA_SPECIES.get(self.species)
            or LEGACY_SPECIES.get(self.species)
            or SPECIES["dog"]
        )


@dataclass(frozen=True)
class CareResult:
    ok: bool
    message: str
    pet: Pet | None
    leveled_from: int = 0
    leveled_to: int = 0


@dataclass(frozen=True)
class PetRecord:
    battle_wins: int = 0
    battle_losses: int = 0
    dungeon_clears: int = 0
    raid_clears: int = 0
    raid_damage_total: int = 0


@dataclass(frozen=True)
class PetGuildSettings:
    battle_start_hour: int | None = None
    battle_end_hour: int | None = None
    battle_announce_channel_id: int | None = None
    raid_weekday: int | None = None
    raid_hour: int | None = None
    raid_tier: str | None = None
    raid_channel_id: int | None = None
    reward_channel_id: int | None = None


def apply_decay(pet: Pet, now: float | None = None) -> Pet:
    now = time.time() if now is None else now
    elapsed_hours = max(0.0, (now - pet.updated_at) / 3600.0)
    if elapsed_hours <= 0:
        return pet
    return replace(
        pet,
        hunger=clamp(pet.hunger - DECAY_PER_HOUR["hunger"] * elapsed_hours),
        happiness=clamp(pet.happiness - DECAY_PER_HOUR["happiness"] * elapsed_hours),
        energy=clamp(pet.energy - DECAY_PER_HOUR["energy"] * elapsed_hours),
        cleanliness=clamp(pet.cleanliness - DECAY_PER_HOUR["cleanliness"] * elapsed_hours),
        updated_at=now,
    )


def _cooldown_left(pet: Pet, action: str, now: float) -> int:
    last = {
        "feed": pet.last_feed,
        "play": pet.last_play,
        "rest": pet.last_rest,
        "clean": pet.last_clean,
    }[action]
    left = COOLDOWNS[action] - (now - last)
    return max(0, int(left + 0.999))


def apply_care(pet: Pet, action: str, now: float | None = None) -> CareResult:
    now = time.time() if now is None else now
    pet = apply_decay(pet, now)
    if action not in COOLDOWNS:
        return CareResult(False, "そのお世話はできません。", pet)

    left = _cooldown_left(pet, action, now)
    if left > 0:
        minutes, seconds = divmod(left, 60)
        wait = f"{minutes}分{seconds}秒" if minutes else f"{seconds}秒"
        return CareResult(
            False,
            f"{ACTION_LABELS[action]}のは、あと {wait} 待つ必要があります。",
            pet,
        )

    if action == "play" and pet.hunger < 10:
        return CareResult(False, f"{pet.name} はおなかがすいていて、いまは甘えられません。先に餌をあげてください。", pet)

    old_level = pet.level
    hunger, happiness, energy, cleanliness = pet.hunger, pet.happiness, pet.energy, pet.cleanliness
    gained = 0
    flavor = ""

    if action == "feed":
        if pet.food <= 0:
            return CareResult(False, "エサがありません。VCに入っているとエサが増えます。", pet)
        hunger = clamp(hunger + 40)
        happiness = clamp(happiness + 4)
        cleanliness = clamp(cleanliness - 3)
        gained = 1 if pet.level < MAX_LEVEL else 0
        flavor = f"{pet.name} に餌をあげました。エサは残り {pet.food - 1} 個です。"
        pet = replace(pet, last_feed=now, food=pet.food - 1)
    elif action == "play":
        happiness = clamp(happiness + 35)
        energy = clamp(energy + 8)
        hunger = clamp(hunger - 4)
        gained = 0
        flavor = f"{pet.name} を愛でました。うれしそうで、元気が少し戻りました。"
        pet = replace(pet, last_play=now)
    elif action == "rest":
        energy = clamp(energy + 45)
        hunger = clamp(hunger - 5)
        gained = 0
        flavor = f"{pet.name} はゆっくり休みました。"
        pet = replace(pet, last_rest=now)
    else:
        cleanliness = clamp(cleanliness + 45)
        happiness = clamp(happiness + 6)
        gained = 0
        flavor = f"{pet.name} をブラッシングしました。きれいになりました。"
        pet = replace(pet, last_clean=now)

    new_xp = pet.xp + gained
    pet = replace(
        pet,
        hunger=hunger,
        happiness=happiness,
        energy=energy,
        cleanliness=cleanliness,
        xp=new_xp,
        updated_at=now,
    )
    new_level = pet.level
    if new_level > old_level:
        flavor += f"\n✨ {pet.name} は **Lv.{new_level}** になりました！"
        if evolution_stage(new_level) > evolution_stage(old_level):
            form = growth_stage(new_level, pet.species)
            flavor += f"\n🌟 {pet.name} は **{form}** に進化しました！"
        next_need = xp_to_next(new_level)
        if next_need:
            flavor += f"\n次のレベルまで、成長用の餌があと **{next_need}** 個必要です。"
    elif action == "feed" and new_level < MAX_LEVEL:
        _level, into, need = level_progress(pet.xp)
        flavor += f"\n次のレベルまで、成長は **{into}/{need}** です。"
    return CareResult(True, flavor, pet, old_level, new_level)


class PetStore:
    """ペットを SQLite に保存する。書き込みは毎回コミットする。"""

    def __init__(self, path: Path = PETS_DB) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(_SCHEMA)
        self._ensure_columns()
        self._conn.commit()

    def _ensure_columns(self) -> None:
        columns = {
            str(row[1])
            for row in self._conn.execute("PRAGMA table_info(pets)").fetchall()
        }
        if "food" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN food INTEGER NOT NULL DEFAULT 5")
        if "vc_seconds" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN vc_seconds REAL NOT NULL DEFAULT 0")
        if "food_curve" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN food_curve INTEGER NOT NULL DEFAULT 0")
            rows = self._conn.execute("SELECT guild_id, user_id, xp FROM pets").fetchall()
            for guild_id, user_id, xp in rows:
                kept_level = _legacy_level(int(xp))
                self._conn.execute(
                    "UPDATE pets SET xp = ?, food_curve = 1 WHERE guild_id = ? AND user_id = ?",
                    (_food_curve_total(kept_level), guild_id, user_id),
                )
            self._conn.commit()
        if "growth_chart" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN growth_chart INTEGER NOT NULL DEFAULT 0")
            rows = self._conn.execute("SELECT guild_id, user_id, xp FROM pets").fetchall()
            for guild_id, user_id, xp in rows:
                new_level = _map_old_level(_food_curve_level(int(xp)))
                self._conn.execute(
                    "UPDATE pets SET xp = ?, growth_chart = 1 WHERE guild_id = ? AND user_id = ?",
                    (_three_stage_total(new_level), guild_id, user_id),
                )
            self._conn.commit()
        if "max100" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN max100 INTEGER NOT NULL DEFAULT 0")
            rows = self._conn.execute("SELECT guild_id, user_id, xp FROM pets").fetchall()
            for guild_id, user_id, xp in rows:
                new_level = _map_stage_to_level(_three_stage_level(int(xp)))
                self._conn.execute(
                    "UPDATE pets SET xp = ?, max100 = 1 WHERE guild_id = ? AND user_id = ?",
                    (total_food_for_level(new_level), guild_id, user_id),
                )
            self._conn.commit()
        sk_cols = {
            str(row[1])
            for row in self._conn.execute("PRAGMA table_info(pet_skills_learned)").fetchall()
        }
        if "skill_level" not in sk_cols:
            self._conn.execute(
                "ALTER TABLE pet_skills_learned ADD COLUMN skill_level INTEGER NOT NULL DEFAULT 1"
            )
            self._conn.commit()
        if "element" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN element TEXT NOT NULL DEFAULT ''")
            self._conn.commit()
        if "active_slot" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN active_slot INTEGER NOT NULL DEFAULT 1")
            self._conn.commit()
        if "nature" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN nature TEXT NOT NULL DEFAULT 'serious'")
            self._conn.commit()
        if "is_shiny" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN is_shiny INTEGER NOT NULL DEFAULT 0")
            self._conn.commit()
        if "iv_bonus" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN iv_bonus INTEGER NOT NULL DEFAULT 0")
            self._conn.commit()
        if "awakening" not in columns:
            self._conn.execute("ALTER TABLE pets ADD COLUMN awakening INTEGER NOT NULL DEFAULT 0")
            self._conn.commit()
        slot_cols = {
            str(row[1])
            for row in self._conn.execute("PRAGMA table_info(pet_party_slots)").fetchall()
        }
        if "nature" not in slot_cols:
            self._conn.execute("ALTER TABLE pet_party_slots ADD COLUMN nature TEXT NOT NULL DEFAULT 'serious'")
            self._conn.commit()
        if "is_shiny" not in slot_cols:
            self._conn.execute("ALTER TABLE pet_party_slots ADD COLUMN is_shiny INTEGER NOT NULL DEFAULT 0")
            self._conn.commit()
        if "iv_bonus" not in slot_cols:
            self._conn.execute("ALTER TABLE pet_party_slots ADD COLUMN iv_bonus INTEGER NOT NULL DEFAULT 0")
            self._conn.commit()
        if "awakening" not in slot_cols:
            self._conn.execute("ALTER TABLE pet_party_slots ADD COLUMN awakening INTEGER NOT NULL DEFAULT 0")
            self._conn.commit()
        # 既存ペットを自動で pet_party_slots (枠1) に移行 & 属性付与
        from utils.pet_elements import normalize_element
        rows = self._conn.execute(
            """
            SELECT guild_id, user_id, name, species, hunger, happiness, energy, cleanliness,
                   xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                   element, active_slot
            FROM pets
            """
        ).fetchall()
        migrated = False
        for r in rows:
            gid, uid, name, sp = int(r[0]), int(r[1]), str(r[2]), str(r[3])
            el = normalize_element(str(r[15] or ""), sp)
            slot = max(1, min(MAX_PARTY_SIZE, int(r[16] or 1)))
            if str(r[15] or "") != el:
                self._conn.execute(
                    "UPDATE pets SET element = ?, active_slot = ? WHERE guild_id = ? AND user_id = ?",
                    (el, slot, gid, uid),
                )
                migrated = True
            has_slot = self._conn.execute(
                "SELECT 1 FROM pet_party_slots WHERE guild_id = ? AND user_id = ? LIMIT 1",
                (gid, uid),
            ).fetchone()
            if has_slot is None:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO pet_party_slots (
                        guild_id, user_id, slot, name, species, element,
                        hunger, happiness, energy, cleanliness, xp,
                        created_at, updated_at, last_feed, last_play, last_rest, last_clean
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        gid, uid, slot, name, sp, el,
                        float(r[4]), float(r[5]), float(r[6]), float(r[7]), int(r[8]),
                        float(r[9]), float(r[10]), float(r[11]), float(r[12]), float(r[13]), float(r[14]),
                    ),
                )
                migrated = True
        if migrated:
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _row_to_pet(self, row: sqlite3.Row | tuple) -> Pet:
        from utils.pet_elements import normalize_element
        sp = str(row[3])
        el = normalize_element(str(row[17]) if len(row) > 17 and row[17] else "", sp)
        slot = max(1, min(MAX_PARTY_SIZE, int(row[18]) if len(row) > 18 and row[18] else 1))
        nature = str(row[19]) if len(row) > 19 and row[19] else "serious"
        is_shiny = bool(row[20]) if len(row) > 20 else False
        iv_bonus = int(row[21]) if len(row) > 21 and row[21] is not None else 0
        awakening = max(0, min(5, int(row[22]) if len(row) > 22 and row[22] is not None else 0))
        return Pet(
            guild_id=int(row[0]),
            user_id=int(row[1]),
            name=str(row[2]),
            species=sp,
            hunger=float(row[4]),
            happiness=float(row[5]),
            energy=float(row[6]),
            cleanliness=float(row[7]),
            xp=int(row[8]),
            created_at=float(row[9]),
            updated_at=float(row[10]),
            last_feed=float(row[11]),
            last_play=float(row[12]),
            last_rest=float(row[13]),
            last_clean=float(row[14]),
            food=int(row[15]) if len(row) > 15 else FOOD_START,
            vc_seconds=float(row[16]) if len(row) > 16 else 0.0,
            element=el,
            slot=slot,
            nature=nature,
            is_shiny=is_shiny,
            iv_bonus=iv_bonus,
            awakening=awakening,
        )

    def _fetch(self, guild_id: int, user_id: int) -> Pet | None:
        row = self._conn.execute(
            """
            SELECT guild_id, user_id, name, species, hunger, happiness, energy, cleanliness,
                   xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                   food, vc_seconds, element, active_slot, nature, is_shiny, iv_bonus, awakening
            FROM pets
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        ).fetchone()
        if row is None:
            return None
        pet = self._row_to_pet(row)
        return replace(pet, equipped=self._equipped_ids(guild_id, user_id))

    def _equipped_ids(self, guild_id: int, user_id: int) -> tuple[str, ...]:
        rows = self._conn.execute(
            "SELECT item_id FROM pet_equipped WHERE guild_id = ? AND user_id = ? ORDER BY slot",
            (guild_id, user_id),
        ).fetchall()
        ids = [str(r[0]) for r in rows if str(r[0]) in ACCESSORIES]
        if not ids:
            acc = self._conn.execute(
                "SELECT accessory_key FROM pet_accessories WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if acc and acc[0]:
                ids.append(str(acc[0]))
        return tuple(ids)

    def accessory_bag(self, guild_id: int, user_id: int) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT item_id, qty FROM pet_accessory_bag
                WHERE guild_id = ? AND user_id = ? AND qty > 0
                """,
                (guild_id, user_id),
            ).fetchall()
        return {str(item_id): int(qty) for item_id, qty in rows if str(item_id) in ACCESSORIES}

    def add_accessory(self, guild_id: int, user_id: int, item_id: str) -> tuple[bool, str]:
        item = ACCESSORIES.get(item_id)
        if item is None:
            return False, "その装飾品はありません。"
        with self._lock:
            row = self._conn.execute(
                """
                SELECT qty FROM pet_accessory_bag
                WHERE guild_id = ? AND user_id = ? AND item_id = ?
                """,
                (guild_id, user_id, item_id),
            ).fetchone()
            if row is not None and int(row[0]) > 0:
                return False, f"{item['name']} はもう持っています。"
            self._conn.execute(
                """
                INSERT INTO pet_accessory_bag (guild_id, user_id, item_id, qty)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(guild_id, user_id, item_id) DO UPDATE SET qty = 1
                """,
                (guild_id, user_id, item_id),
            )
            self._conn.commit()
        return True, f"{item['name']} を買いました。"

    def equip_accessory(self, guild_id: int, user_id: int, item_id: str) -> tuple[bool, str]:
        item = ACCESSORIES.get(item_id)
        if item is None:
            return False, "その装飾品はありません。"
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return False, "先にペットを迎えてください。"
            owned = self._conn.execute(
                """
                SELECT qty FROM pet_accessory_bag
                WHERE guild_id = ? AND user_id = ? AND item_id = ?
                """,
                (guild_id, user_id, item_id),
            ).fetchone()
            if owned is None or int(owned[0]) <= 0:
                return False, f"{item['name']} を持っていません。"
            slot = str(item["slot"])
            current = self._conn.execute(
                """
                SELECT item_id FROM pet_equipped
                WHERE guild_id = ? AND user_id = ? AND slot = ?
                """,
                (guild_id, user_id, slot),
            ).fetchone()
            if current is not None and str(current[0]) == item_id:
                self._conn.execute(
                    "DELETE FROM pet_equipped WHERE guild_id = ? AND user_id = ? AND slot = ?",
                    (guild_id, user_id, slot),
                )
                self._conn.commit()
                return True, f"{item['name']} を外しました。"
            self._conn.execute(
                """
                INSERT INTO pet_equipped (guild_id, user_id, slot, item_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id, slot) DO UPDATE SET item_id = excluded.item_id
                """,
                (guild_id, user_id, slot, item_id),
            )
            self._conn.commit()
        return True, f"{item['name']} をつけました。"

    def unequip_slot(self, guild_id: int, user_id: int, slot: str) -> tuple[bool, str]:
        if slot not in ACCESSORY_SLOTS:
            return False, "その場所はありません。"
        with self._lock:
            row = self._conn.execute(
                """
                SELECT item_id FROM pet_equipped
                WHERE guild_id = ? AND user_id = ? AND slot = ?
                """,
                (guild_id, user_id, slot),
            ).fetchone()
            if row is None:
                return False, "そこには何もつけていません。"
            item = ACCESSORIES.get(str(row[0]), {"name": "装飾品"})
            self._conn.execute(
                "DELETE FROM pet_equipped WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, slot),
            )
            self._conn.commit()
        return True, f"{item['name']} を外しました。"

    def _write_slot(self, pet: Pet) -> None:
        from utils.pet_elements import normalize_element
        el = normalize_element(pet.element, pet.species)
        slot = max(1, min(MAX_PARTY_SIZE, int(pet.slot or 1)))
        self._conn.execute(
            """
            INSERT INTO pet_party_slots (
                guild_id, user_id, slot, name, species, element,
                hunger, happiness, energy, cleanliness, xp,
                created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                nature, is_shiny, iv_bonus, awakening
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id, slot) DO UPDATE SET
                name = excluded.name,
                species = excluded.species,
                element = excluded.element,
                hunger = excluded.hunger,
                happiness = excluded.happiness,
                energy = excluded.energy,
                cleanliness = excluded.cleanliness,
                xp = excluded.xp,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at,
                last_feed = excluded.last_feed,
                last_play = excluded.last_play,
                last_rest = excluded.last_rest,
                last_clean = excluded.last_clean,
                nature = excluded.nature,
                is_shiny = excluded.is_shiny,
                iv_bonus = excluded.iv_bonus,
                awakening = excluded.awakening
            """,
            (
                pet.guild_id, pet.user_id, slot, pet.name, pet.species, el,
                pet.hunger, pet.happiness, pet.energy, pet.cleanliness, pet.xp,
                pet.created_at, pet.updated_at, pet.last_feed, pet.last_play, pet.last_rest, pet.last_clean,
                pet.nature or "serious", 1 if pet.is_shiny else 0, max(0, int(pet.iv_bonus)),
                max(0, min(5, int(pet.awakening))),
            ),
        )

    def _write(self, pet: Pet) -> None:
        from utils.pet_elements import normalize_element
        el = normalize_element(pet.element, pet.species)
        slot = max(1, min(MAX_PARTY_SIZE, int(pet.slot or 1)))
        self._conn.execute(
            """
            INSERT INTO pets (
                guild_id, user_id, name, species, hunger, happiness, energy, cleanliness,
                xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                food, vc_seconds, element, active_slot, nature, is_shiny, iv_bonus, awakening
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
                name = excluded.name,
                species = excluded.species,
                hunger = excluded.hunger,
                happiness = excluded.happiness,
                energy = excluded.energy,
                cleanliness = excluded.cleanliness,
                xp = excluded.xp,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at,
                last_feed = excluded.last_feed,
                last_play = excluded.last_play,
                last_rest = excluded.last_rest,
                last_clean = excluded.last_clean,
                food = excluded.food,
                vc_seconds = excluded.vc_seconds,
                element = excluded.element,
                active_slot = excluded.active_slot,
                nature = excluded.nature,
                is_shiny = excluded.is_shiny,
                iv_bonus = excluded.iv_bonus,
                awakening = excluded.awakening
            """,
            (
                pet.guild_id,
                pet.user_id,
                pet.name,
                pet.species,
                pet.hunger,
                pet.happiness,
                pet.energy,
                pet.cleanliness,
                pet.xp,
                pet.created_at,
                pet.updated_at,
                pet.last_feed,
                pet.last_play,
                pet.last_rest,
                pet.last_clean,
                pet.food,
                pet.vc_seconds,
                el,
                slot,
                pet.nature or "serious",
                1 if pet.is_shiny else 0,
                max(0, int(pet.iv_bonus)),
                max(0, min(5, int(pet.awakening))),
            ),
        )
        self._write_slot(replace(pet, element=el, slot=slot))
        self._conn.commit()

    def get(self, guild_id: int, user_id: int) -> Pet | None:
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return None
            decayed = apply_decay(pet)
            if decayed.updated_at != pet.updated_at:
                self._write(decayed)
            return decayed

    def _slot_row_to_pet(
        self,
        row: tuple,
        *,
        food: int,
        vc_seconds: float,
        equipped: tuple[str, ...],
    ) -> Pet:
        from utils.pet_elements import normalize_element
        sp = str(row[4])
        el = normalize_element(str(row[5] or ""), sp)
        return Pet(
            guild_id=int(row[0]),
            user_id=int(row[1]),
            slot=int(row[2]),
            name=str(row[3]),
            species=sp,
            element=el,
            hunger=float(row[6]),
            happiness=float(row[7]),
            energy=float(row[8]),
            cleanliness=float(row[9]),
            xp=int(row[10]),
            created_at=float(row[11]),
            updated_at=float(row[12]),
            last_feed=float(row[13]),
            last_play=float(row[14]),
            last_rest=float(row[15]),
            last_clean=float(row[16]),
            food=food,
            vc_seconds=vc_seconds,
            equipped=equipped,
            nature=str(row[17]) if len(row) > 17 and row[17] else "serious",
            is_shiny=bool(row[18]) if len(row) > 18 else False,
            iv_bonus=int(row[19]) if len(row) > 19 and row[19] is not None else 0,
            awakening=max(0, min(5, int(row[20]) if len(row) > 20 and row[20] is not None else 0)),
        )

    def get_party(self, guild_id: int, user_id: int) -> list[Pet]:
        """所持中の全ペット（最大6匹）をスロット昇順で返す。"""
        with self._lock:
            active = self._fetch(guild_id, user_id)
            food = active.food if active else FOOD_START
            vc_sec = active.vc_seconds if active else 0.0
            eq = active.equipped if active else self._equipped_ids(guild_id, user_id)
            rows = self._conn.execute(
                """
                SELECT guild_id, user_id, slot, name, species, element,
                       hunger, happiness, energy, cleanliness, xp,
                       created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                       nature, is_shiny, iv_bonus, awakening
                FROM pet_party_slots
                WHERE guild_id = ? AND user_id = ?
                ORDER BY slot ASC
                """,
                (guild_id, user_id),
            ).fetchall()
            if not rows and active is not None:
                self._write_slot(active)
                self._conn.commit()
                return [apply_decay(active)]
            result: list[Pet] = []
            for r in rows:
                p = apply_decay(self._slot_row_to_pet(r, food=food, vc_seconds=vc_sec, equipped=eq))
                result.append(p)
            return result

    def get_pet_slot(self, guild_id: int, user_id: int, slot: int) -> Pet | None:
        for p in self.get_party(guild_id, user_id):
            if p.slot == slot:
                return p
        return None

    def set_active_slot(self, guild_id: int, user_id: int, slot: int) -> Pet | None:
        """育成中のアクティブペットを指定スロット（1〜6）へ切り替える。"""
        with self._lock:
            active = self._fetch(guild_id, user_id)
            food = active.food if active else FOOD_START
            vc_sec = active.vc_seconds if active else 0.0
            eq = active.equipped if active else self._equipped_ids(guild_id, user_id)
            row = self._conn.execute(
                """
                SELECT guild_id, user_id, slot, name, species, element,
                       hunger, happiness, energy, cleanliness, xp,
                       created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                       nature, is_shiny, iv_bonus, awakening
                FROM pet_party_slots
                WHERE guild_id = ? AND user_id = ? AND slot = ?
                """,
                (guild_id, user_id, int(slot)),
            ).fetchone()
            if row is None:
                return None
            if active is not None:
                self._write_slot(apply_decay(active))
            chosen = apply_decay(self._slot_row_to_pet(row, food=food, vc_seconds=vc_sec, equipped=eq))
            self._write(chosen)
            return chosen

    def adopt(
        self,
        guild_id: int,
        user_id: int,
        name: str,
        species: str,
        element: str | None = None,
        *,
        allow_special: bool = False,
        nature: str | None = None,
        is_shiny: bool | None = None,
        iv_bonus: int | None = None,
    ) -> Pet | None:
        """空きスロット（最大6匹）へペットをお迎えし、そのペットを育成対象にする（性格・色違い・個体値付与）。"""
        from utils.pet_elements import normalize_element
        from utils.pet_traits import NATURES, roll_iv_bonus, roll_nature, roll_shiny
        if species not in SPECIES and not (allow_special and (species in SPECIAL_SPECIES or species in MYTHICAL_SPECIES or species in MECHA_SPECIES)):
            return None
        cleaned = normalize_name(name)
        if cleaned is None:
            return None
        el = normalize_element(element, species)
        nat = nature if (nature and nature in NATURES) else roll_nature()
        shiny = roll_shiny() if is_shiny is None else bool(is_shiny)
        iv = roll_iv_bonus() if iv_bonus is None else max(0, min(10, int(iv_bonus)))
        now = time.time()
        with self._lock:
            used_rows = self._conn.execute(
                "SELECT slot FROM pet_party_slots WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchall()
            used_slots = {int(r[0]) for r in used_rows}
            free_slot = next((s for s in range(1, MAX_PARTY_SIZE + 1) if s not in used_slots), None)
            if free_slot is None:
                return None
            active = self._fetch(guild_id, user_id)
            food = active.food if active else FOOD_START
            vc_sec = active.vc_seconds if active else 0.0
            if active is not None:
                self._write_slot(apply_decay(active))
            pet = Pet(
                guild_id=guild_id,
                user_id=user_id,
                name=cleaned,
                species=species,
                hunger=80.0,
                happiness=80.0,
                energy=80.0,
                cleanliness=90.0,
                xp=0,
                created_at=now,
                updated_at=now,
                last_feed=0.0,
                last_play=0.0,
                last_rest=0.0,
                last_clean=0.0,
                food=food,
                vc_seconds=vc_sec,
                element=el,
                slot=free_slot,
                nature=nat,
                is_shiny=shiny,
                iv_bonus=iv,
            )
            self._write(pet)
        return pet

    def set_element(self, guild_id: int, user_id: int, element: str, slot: int | None = None) -> Pet | None:
        from utils.pet_elements import ELEMENTS
        if element not in ELEMENTS:
            return None
        with self._lock:
            active = self._fetch(guild_id, user_id)
            if active is None:
                return None
            target_slot = active.slot if slot is None else int(slot)
            if target_slot == active.slot:
                updated = replace(apply_decay(active), element=element)
                self._write(updated)
                return updated
            self._conn.execute(
                "UPDATE pet_party_slots SET element = ? WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (element, guild_id, user_id, target_slot),
            )
            self._conn.commit()
        return self.get_pet_slot(guild_id, user_id, target_slot)

    def set_nature(self, guild_id: int, user_id: int, nature: str, slot: int | None = None) -> Pet | None:
        from utils.pet_traits import NATURES
        if nature not in NATURES:
            return None
        with self._lock:
            active = self._fetch(guild_id, user_id)
            if active is None:
                return None
            target_slot = active.slot if slot is None else int(slot)
            if target_slot == active.slot:
                updated = replace(apply_decay(active), nature=nature)
                self._write(updated)
                return updated
            self._conn.execute(
                "UPDATE pet_party_slots SET nature = ? WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (nature, guild_id, user_id, target_slot),
            )
            self._conn.commit()
        return self.get_pet_slot(guild_id, user_id, target_slot)

    def boost_iv(self, guild_id: int, user_id: int, delta: int = 1, slot: int | None = None) -> Pet | None:
        with self._lock:
            active = self._fetch(guild_id, user_id)
            if active is None:
                return None
            target_slot = active.slot if slot is None else int(slot)
            if target_slot == active.slot:
                new_iv = min(10, int(active.iv_bonus) + max(1, int(delta)))
                updated = replace(apply_decay(active), iv_bonus=new_iv)
                self._write(updated)
                return updated
            self._conn.execute(
                "UPDATE pet_party_slots SET iv_bonus = MIN(10, iv_bonus + ?) WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (max(1, int(delta)), guild_id, user_id, target_slot),
            )
            self._conn.commit()
        return self.get_pet_slot(guild_id, user_id, target_slot)

    def set_shiny(self, guild_id: int, user_id: int, slot: int | None = None) -> Pet | None:
        with self._lock:
            active = self._fetch(guild_id, user_id)
            if active is None:
                return None
            target_slot = active.slot if slot is None else int(slot)
            if target_slot == active.slot:
                updated = replace(apply_decay(active), is_shiny=True)
                self._write(updated)
                return updated
            self._conn.execute(
                "UPDATE pet_party_slots SET is_shiny = 1 WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, target_slot),
            )
            self._conn.commit()
        return self.get_pet_slot(guild_id, user_id, target_slot)

    def increment_awakening(self, guild_id: int, user_id: int, slot: int | None = None) -> Pet | None:
        with self._lock:
            active = self._fetch(guild_id, user_id)
            if active is None:
                return None
            target_slot = active.slot if slot is None else int(slot)
            if target_slot == active.slot:
                new_aw = min(5, int(active.awakening) + 1)
                updated = replace(apply_decay(active), awakening=new_aw)
                self._write(updated)
                return updated
            self._conn.execute(
                "UPDATE pet_party_slots SET awakening = MIN(5, awakening + 1) WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, target_slot),
            )
            self._conn.commit()
        return self.get_pet_slot(guild_id, user_id, target_slot)

    def rename(self, guild_id: int, user_id: int, name: str) -> Pet | None:
        cleaned = normalize_name(name)
        if cleaned is None:
            return None
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return None
            pet = apply_decay(pet)
            pet = replace(pet, name=cleaned)
            self._write(pet)
            return pet

    def release_slot(self, guild_id: int, user_id: int, slot: int) -> Pet | None:
        with self._lock:
            active = self._fetch(guild_id, user_id)
            food = active.food if active else FOOD_START
            vc_sec = active.vc_seconds if active else 0.0
            eq = active.equipped if active else self._equipped_ids(guild_id, user_id)
            row = self._conn.execute(
                """
                SELECT guild_id, user_id, slot, name, species, element,
                       hunger, happiness, energy, cleanliness, xp,
                       created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                       nature, is_shiny, iv_bonus, awakening
                FROM pet_party_slots
                WHERE guild_id = ? AND user_id = ? AND slot = ?
                """,
                (guild_id, user_id, int(slot)),
            ).fetchone()
            if row is None:
                if active is not None and active.slot == int(slot):
                    self._conn.execute("DELETE FROM pets WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
                    self._conn.commit()
                    return active
                return None
            removed = self._slot_row_to_pet(row, food=food, vc_seconds=vc_sec, equipped=eq)
            self._conn.execute(
                "DELETE FROM pet_party_slots WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, int(slot)),
            )
            if active is not None and active.slot == int(slot):
                nxt = self._conn.execute(
                    """
                    SELECT guild_id, user_id, slot, name, species, element,
                           hunger, happiness, energy, cleanliness, xp,
                           created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                           nature, is_shiny, iv_bonus, awakening
                    FROM pet_party_slots
                    WHERE guild_id = ? AND user_id = ?
                    ORDER BY slot ASC LIMIT 1
                    """,
                    (guild_id, user_id),
                ).fetchone()
                if nxt is not None:
                    promoted = self._slot_row_to_pet(nxt, food=food, vc_seconds=vc_sec, equipped=eq)
                    self._write(promoted)
                else:
                    self._conn.execute("DELETE FROM pets WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
                    self._conn.commit()
            else:
                self._conn.commit()
            return removed

    def release(self, guild_id: int, user_id: int) -> Pet | None:
        active = self.get(guild_id, user_id)
        if active is None:
            return None
        return self.release_slot(guild_id, user_id, active.slot)

    def care(self, guild_id: int, user_id: int, action: str) -> CareResult:
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return CareResult(False, "まだペットがいません。`/pet adopt` で迎えてください。", None)
            result = apply_care(pet, action)
            if result.pet is not None:
                self._write(result.pet)
            return result

    def feed_party(
        self,
        guild_id: int,
        user_id: int,
        now: float | None = None,
    ) -> tuple[list[tuple[int, str, int, int]], list[tuple[int, str, str]], int]:
        """パーティ全員へ一括でエサをあげる。
        Returns: (fed: [(slot, name, old_lv, new_lv)], skipped: [(slot, name, reason)], remaining_food)
        """
        now = time.time() if now is None else now
        fed: list[tuple[int, str, int, int]] = []
        skipped: list[tuple[int, str, str]] = []
        with self._lock:
            active = self._fetch(guild_id, user_id)
            if active is None:
                return fed, skipped, 0
            cur_food = int(active.food)
            vc_sec = float(active.vc_seconds)
            eq = active.equipped
            rows = self._conn.execute(
                """
                SELECT guild_id, user_id, slot, name, species, element,
                       hunger, happiness, energy, cleanliness, xp,
                       created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                       nature, is_shiny, iv_bonus, awakening
                FROM pet_party_slots
                WHERE guild_id = ? AND user_id = ?
                ORDER BY slot ASC
                """,
                (guild_id, user_id),
            ).fetchall()
            if not rows:
                party_pets = [active]
            else:
                party_pets = [
                    self._slot_row_to_pet(r, food=cur_food, vc_seconds=vc_sec, equipped=eq)
                    for r in rows
                ]

            for p in party_pets:
                p_with_food = replace(p, food=cur_food)
                if cur_food <= 0:
                    skipped.append((p.slot, p.name, "エサ不足"))
                    continue
                old_lv = p.level
                res = apply_care(p_with_food, "feed", now=now)
                if not res.ok or res.pet is None:
                    skipped.append((p.slot, p.name, res.message))
                    continue
                cur_food = int(res.pet.food)
                if res.pet.slot == active.slot:
                    self._write(res.pet)
                else:
                    self._write_slot(res.pet)
                fed.append((res.pet.slot, res.pet.name, old_lv, res.pet.level))

            # アクティブ行のエサ残量を最終値で確実に同期
            self._conn.execute(
                "UPDATE pets SET food = ? WHERE guild_id = ? AND user_id = ?",
                (cur_food, guild_id, user_id),
            )
            self._conn.commit()

        if fed:
            try:
                from utils.pet_endgame import grant_sphere_points

                grant_sphere_points(guild_id, user_id, len(fed))
            except Exception:
                pass
        return fed, skipped, cur_food

    def add_vc_seconds(self, guild_id: int, user_id: int, seconds: float) -> Pet | None:
        if seconds <= 0:
            return self.get(guild_id, user_id)
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return None
            pet = apply_decay(pet)
            total = pet.vc_seconds + seconds
            gained = int(total // VC_SECONDS_PER_FOOD)
            leftover = total - gained * VC_SECONDS_PER_FOOD
            food = min(FOOD_MAX, pet.food + gained)
            if food >= FOOD_MAX:
                leftover = 0.0
            pet = replace(pet, food=food, vc_seconds=leftover)
            self._write(pet)
            return pet

    def save_select_panel(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_select_panels (guild_id, channel_id, message_id)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    channel_id = excluded.channel_id,
                    message_id = excluded.message_id
                """,
                (guild_id, channel_id, message_id),
            )
            self._conn.commit()

    def get_select_panel(self, guild_id: int) -> tuple[int, int] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT channel_id, message_id FROM pet_select_panels WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
        if row is None:
            return None
        return int(row[0]), int(row[1])

    def list_select_panels(self) -> list[tuple[int, int, int]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT guild_id, channel_id, message_id FROM pet_select_panels"
            ).fetchall()
        return [(int(row[0]), int(row[1]), int(row[2])) for row in rows]

    def save_owner_panel(
        self, guild_id: int, user_id: int, channel_id: int, message_id: int
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_owner_panels (guild_id, user_id, channel_id, message_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    channel_id = excluded.channel_id,
                    message_id = excluded.message_id
                """,
                (guild_id, user_id, channel_id, message_id),
            )
            self._conn.commit()

    def get_owner_panel(self, guild_id: int, user_id: int) -> tuple[int, int] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT channel_id, message_id FROM pet_owner_panels
                WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return int(row[0]), int(row[1])

    def list_owner_panels(self) -> list[tuple[int, int, int, int]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT guild_id, user_id, channel_id, message_id FROM pet_owner_panels"
            ).fetchall()
        return [(int(row[0]), int(row[1]), int(row[2]), int(row[3])) for row in rows]

    def list_pets(self) -> list[Pet]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT guild_id, user_id, name, species, hunger, happiness, energy, cleanliness,
                       xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                       food, vc_seconds, element, active_slot, nature, is_shiny, iv_bonus, awakening
                FROM pets
                """
            ).fetchall()
        return [self._row_to_pet(row) for row in rows]

    def get_record(self, guild_id: int, user_id: int) -> PetRecord:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT battle_wins, battle_losses, dungeon_clears, raid_clears, raid_damage_total
                FROM pet_records
                WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            ).fetchone()
        if row is None:
            return PetRecord()
        return PetRecord(
            battle_wins=int(row[0]),
            battle_losses=int(row[1]),
            dungeon_clears=int(row[2]),
            raid_clears=int(row[3]),
            raid_damage_total=int(row[4]),
        )

    def apply_adventure_result(
        self,
        guild_id: int,
        user_id: int,
        *,
        xp_gain: int = 0,
        food_gain: int = 0,
        energy_cost: float = 0.0,
        hunger_cost: float = 0.0,
        battle_win: int = 0,
        battle_loss: int = 0,
        dungeon_clear: int = 0,
        raid_clear: int = 0,
        raid_damage: int = 0,
        slot: int | None = None,
    ) -> tuple[Pet | None, int, int]:
        """バトル・ダンジョン・レイドの報酬・消費・戦績をまとめて反映する（指定スロット対応）。"""
        with self._lock:
            active = self._fetch(guild_id, user_id)
            if active is None:
                return None, 0, 0
            target_slot = active.slot if slot is None else int(slot)
            if target_slot == active.slot:
                pet = apply_decay(active)
            else:
                row = self._conn.execute(
                    """
                    SELECT guild_id, user_id, slot, name, species, element,
                           hunger, happiness, energy, cleanliness, xp,
                           created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                           nature, is_shiny, iv_bonus, awakening
                    FROM pet_party_slots
                    WHERE guild_id = ? AND user_id = ? AND slot = ?
                    """,
                    (guild_id, user_id, target_slot),
                ).fetchone()
                pet = (
                    apply_decay(self._slot_row_to_pet(row, food=active.food, vc_seconds=active.vc_seconds, equipped=active.equipped))
                    if row is not None
                    else apply_decay(active)
                )
            old_level = pet.level
            max_xp = total_food_for_level(MAX_LEVEL)
            new_xp = min(max_xp, pet.xp + max(0, int(xp_gain)))
            new_food = min(FOOD_MAX, max(0, active.food + int(food_gain)))
            updated = replace(
                pet,
                xp=new_xp,
                food=new_food,
                energy=clamp(pet.energy - energy_cost),
                hunger=clamp(pet.hunger - hunger_cost),
            )
            if updated.slot == active.slot:
                self._write(updated)
            else:
                self._write_slot(updated)
                self._conn.execute(
                    "UPDATE pets SET food = ? WHERE guild_id = ? AND user_id = ?",
                    (new_food, guild_id, user_id),
                )
                self._conn.commit()
            if any((battle_win, battle_loss, dungeon_clear, raid_clear, raid_damage)):
                self._conn.execute(
                    """
                    INSERT INTO pet_records (
                        guild_id, user_id, battle_wins, battle_losses,
                        dungeon_clears, raid_clears, raid_damage_total
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(guild_id, user_id) DO UPDATE SET
                        battle_wins = pet_records.battle_wins + excluded.battle_wins,
                        battle_losses = pet_records.battle_losses + excluded.battle_losses,
                        dungeon_clears = pet_records.dungeon_clears + excluded.dungeon_clears,
                        raid_clears = pet_records.raid_clears + excluded.raid_clears,
                        raid_damage_total = pet_records.raid_damage_total + excluded.raid_damage_total
                    """,
                    (
                        guild_id,
                        user_id,
                        max(0, int(battle_win)),
                        max(0, int(battle_loss)),
                        max(0, int(dungeon_clear)),
                        max(0, int(raid_clear)),
                        max(0, int(raid_damage)),
                    ),
                )
                self._conn.commit()
        sp_gain = (
            max(0, int(battle_win)) * 5
            + max(0, int(battle_loss)) * 2
            + max(0, int(dungeon_clear)) * 6
            + max(0, int(raid_clear)) * 10
            + (2 if int(raid_damage) > 0 and int(raid_clear) == 0 else 0)
        )
        if sp_gain > 0:
            try:
                from utils.pet_endgame import grant_sphere_points

                grant_sphere_points(guild_id, user_id, sp_gain)
            except Exception:
                pass
        return updated, old_level, updated.level

    def set_species(self, guild_id: int, user_id: int, species: str, new_name: str | None = None) -> Pet | None:
        """スカウトした特別りすモンを相棒として迎える（レベル・育成は引き継ぐ）。"""
        if species not in SPECIES and species not in SPECIAL_SPECIES and species not in MYTHICAL_SPECIES and species not in MECHA_SPECIES:
            return None
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return None
            pet = apply_decay(pet)
            name = normalize_name(new_name) if new_name else pet.name
            updated = replace(pet, species=species, name=name or pet.name)
            self._write(updated)
            return updated

    def add_item(self, guild_id: int, user_id: int, item_key: str, amount: int = 1) -> int:
        if amount <= 0:
            return 0
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_inventory (guild_id, user_id, item_key, quantity)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id, item_key) DO UPDATE SET
                    quantity = pet_inventory.quantity + excluded.quantity
                """,
                (guild_id, user_id, item_key, int(amount)),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT quantity FROM pet_inventory WHERE guild_id = ? AND user_id = ? AND item_key = ?",
                (guild_id, user_id, item_key),
            ).fetchone()
            return int(row[0]) if row else 0

    def get_inventory(self, guild_id: int, user_id: int) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT item_key, quantity FROM pet_inventory WHERE guild_id = ? AND user_id = ? AND quantity > 0",
                (guild_id, user_id),
            ).fetchall()
        return {str(k): int(q) for k, q in rows}

    def consume_item(self, guild_id: int, user_id: int, item_key: str, amount: int = 1) -> bool:
        if amount <= 0:
            return False
        with self._lock:
            row = self._conn.execute(
                "SELECT quantity FROM pet_inventory WHERE guild_id = ? AND user_id = ? AND item_key = ?",
                (guild_id, user_id, item_key),
            ).fetchone()
            if row is None or int(row[0]) < amount:
                return False
            new_qty = int(row[0]) - amount
            if new_qty <= 0:
                self._conn.execute(
                    "DELETE FROM pet_inventory WHERE guild_id = ? AND user_id = ? AND item_key = ?",
                    (guild_id, user_id, item_key),
                )
            else:
                self._conn.execute(
                    "UPDATE pet_inventory SET quantity = ? WHERE guild_id = ? AND user_id = ? AND item_key = ?",
                    (new_qty, guild_id, user_id, item_key),
                )
            self._conn.commit()
            return True

    def equip_item(self, guild_id: int, user_id: int, equip_key: str | None) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_equipment (guild_id, user_id, equip_key)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    equip_key = excluded.equip_key
                """,
                (guild_id, user_id, equip_key),
            )
            self._conn.commit()

    def get_equipped(self, guild_id: int, user_id: int) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT equip_key FROM pet_equipment WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        return str(row[0]) if row and row[0] else None

    def get_accessory(self, guild_id: int, user_id: int) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT accessory_key FROM pet_accessories WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        key = str(row[0]) if row and row[0] else None
        return key if key in PET_ACCESSORIES else None

    def set_accessory(self, guild_id: int, user_id: int, accessory_key: str | None) -> str | None:
        key = accessory_key if (accessory_key and accessory_key in PET_ACCESSORIES) else None
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_accessories (guild_id, user_id, accessory_key)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    accessory_key = excluded.accessory_key
                """,
                (guild_id, user_id, key),
            )
            self._conn.commit()
        return key

    def get_job(self, guild_id: int, user_id: int, *, species: str = "dog") -> tuple[str, int]:
        """(job_key, job_xp) を返す。未登録時は種族の初期ジョブ・XP 0 を返す。"""
        from utils.pet_jobs import ALL_JOBS, default_job_for_species

        with self._lock:
            row = self._conn.execute(
                "SELECT job_key, job_xp FROM pet_jobs WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        if row is None or str(row[0]) not in ALL_JOBS:
            return default_job_for_species(species), 0
        return str(row[0]), max(0, int(row[1]))

    def set_job(self, guild_id: int, user_id: int, job_key: str) -> tuple[str, int]:
        """ジョブを変更・転職する（ジョブ経験値は引き継ぐ）。"""
        from utils.pet_jobs import ALL_JOBS

        key = job_key if job_key in ALL_JOBS else "hero"
        with self._lock:
            row = self._conn.execute(
                "SELECT job_xp FROM pet_jobs WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            xp = max(0, int(row[0])) if row else 0
            self._conn.execute(
                """
                INSERT INTO pet_jobs (guild_id, user_id, job_key, job_xp)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    job_key = excluded.job_key
                """,
                (guild_id, user_id, key, xp),
            )
            self._conn.commit()
        return key, xp

    def add_job_xp(
        self,
        guild_id: int,
        user_id: int,
        amount: int,
        *,
        species: str = "dog",
    ) -> tuple[str, int, int, int]:
        """ジョブ経験値を加算し、(job_key, new_xp, old_lv, new_lv) を返す。"""
        from utils.pet_jobs import job_level_progress

        gain = max(0, int(amount))
        job_key, old_xp = self.get_job(guild_id, user_id, species=species)
        old_lv = job_level_progress(old_xp)[0]
        new_xp = old_xp + gain
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_jobs (guild_id, user_id, job_key, job_xp)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    job_xp = excluded.job_xp
                """,
                (guild_id, user_id, job_key, new_xp),
            )
            self._conn.commit()
        new_lv = job_level_progress(new_xp)[0]
        return job_key, new_xp, old_lv, new_lv

    # --- スキルポイント・スキル習得＆Lv強化＆装備（最大3枠） ---
    def get_learned_skill_levels(self, guild_id: int, user_id: int) -> dict[str, int]:
        from utils.pet_skills import MAX_SKILL_LEVEL, PET_SKILLS

        with self._lock:
            rows = self._conn.execute(
                "SELECT skill_key, skill_level FROM pet_skills_learned WHERE guild_id = ? AND user_id = ? ORDER BY skill_key",
                (guild_id, user_id),
            ).fetchall()
        return {
            str(r[0]): max(1, min(MAX_SKILL_LEVEL, int(r[1] or 1)))
            for r in rows
            if str(r[0]) in PET_SKILLS
        }

    def get_learned_skills(self, guild_id: int, user_id: int) -> list[str]:
        return list(self.get_learned_skill_levels(guild_id, user_id).keys())

    def get_equipped_skills(self, guild_id: int, user_id: int) -> list[str]:
        from utils.pet_skills import PET_SKILLS

        with self._lock:
            rows = self._conn.execute(
                "SELECT skill_key FROM pet_skills_equipped WHERE guild_id = ? AND user_id = ? ORDER BY slot",
                (guild_id, user_id),
            ).fetchall()
        return [str(r[0]) for r in rows if str(r[0]) in PET_SKILLS]

    def get_equipped_skill_levels(self, guild_id: int, user_id: int) -> dict[str, int]:
        learned = self.get_learned_skill_levels(guild_id, user_id)
        equipped = self.get_equipped_skills(guild_id, user_id)
        return {k: learned.get(k, 1) for k in equipped if k in learned}

    def learn_skill(self, guild_id: int, user_id: int, skill_key: str) -> tuple[bool, str]:
        from utils.pet_adventure import ITEMS
        from utils.pet_skills import (
            JOB_FAMILY_LABELS,
            PET_SKILLS,
            available_skill_points,
            is_skill_usable_for_job,
        )

        sk = PET_SKILLS.get(skill_key)
        if sk is None:
            return False, "そのスキルは存在しません。"
        pet = self.get(guild_id, user_id)
        if pet is None:
            return False, "先にペットを迎えてください。"
        learned = self.get_learned_skill_levels(guild_id, user_id)
        if skill_key in learned:
            return False, f"{sk.emoji} **{sk.name}** はすでに習得済みです（強化メニューからLvアップできます）。"
        if sk.job_family:
            jkey, _ = self.get_job(guild_id, user_id, species=pet.species)
            if not is_skill_usable_for_job(sk, jkey):
                fam_label = JOB_FAMILY_LABELS.get(sk.job_family, sk.job_family)
                return False, f"{sk.emoji} **{sk.name}** は **{fam_label}** 専用スキルです。`/pet job` で対象ジョブに転職してください。"
        if sk.required_book:
            inv = self.get_inventory(guild_id, user_id)
            if inv.get(sk.required_book, 0) < 1:
                book_name = str(ITEMS.get(sk.required_book, {}).get("name", sk.required_book))
                return False, f"📖 **{book_name}** を所持していません。ダンジョンボス撃破でドロップします！"
        rem_sp = available_skill_points(pet.level, learned)
        if rem_sp < sk.sp_cost:
            return False, f"スキルポイント（SP）が足りません（必要: **{sk.sp_cost} SP** / 残り: **{rem_sp} SP**）。"
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO pet_skills_learned (guild_id, user_id, skill_key, skill_level) VALUES (?, ?, ?, 1)",
                (guild_id, user_id, skill_key),
            )
            self._conn.commit()
        return True, f"✨ {sk.emoji} **{sk.name}（Lv.1）** を習得しました！（消費 {sk.sp_cost} SP）"

    def upgrade_skill(self, guild_id: int, user_id: int, skill_key: str) -> tuple[bool, str]:
        from utils.pet_skills import (
            MAX_SKILL_LEVEL,
            PET_SKILLS,
            available_skill_points,
            format_skill_effect,
        )

        sk = PET_SKILLS.get(skill_key)
        if sk is None:
            return False, "そのスキルは存在しません。"
        pet = self.get(guild_id, user_id)
        if pet is None:
            return False, "先にペットを迎えてください。"
        learned = self.get_learned_skill_levels(guild_id, user_id)
        cur_lv = learned.get(skill_key)
        if cur_lv is None:
            return False, f"{sk.emoji} **{sk.name}** をまだ習得していません。"
        if cur_lv >= MAX_SKILL_LEVEL:
            return False, f"{sk.emoji} **{sk.name}** はすでに最大レベル（Lv.{MAX_SKILL_LEVEL}）です！"
        rem_sp = available_skill_points(pet.level, learned)
        if rem_sp < sk.upgrade_sp_cost:
            return False, f"強化に必要なSPが足りません（必要: **{sk.upgrade_sp_cost} SP** / 残り: **{rem_sp} SP**）。"
        new_lv = cur_lv + 1
        with self._lock:
            self._conn.execute(
                "UPDATE pet_skills_learned SET skill_level = ? WHERE guild_id = ? AND user_id = ? AND skill_key = ?",
                (new_lv, guild_id, user_id, skill_key),
            )
            self._conn.commit()
        eff = format_skill_effect(sk, new_lv)
        return True, f"⬆️ {sk.emoji} **{sk.name}** を **Lv.{cur_lv} → Lv.{new_lv}** に強化しました！（消費 {sk.upgrade_sp_cost} SP）\n└ 効果: {eff}"

    def toggle_equip_skill(self, guild_id: int, user_id: int, skill_key: str) -> tuple[bool, str]:
        from utils.pet_skills import (
            JOB_FAMILY_LABELS,
            MAX_EQUIP_SKILLS,
            PET_SKILLS,
            is_skill_usable_for_job,
        )

        sk = PET_SKILLS.get(skill_key)
        if sk is None:
            return False, "そのスキルは存在しません。"
        learned = self.get_learned_skill_levels(guild_id, user_id)
        if skill_key not in learned:
            return False, f"{sk.emoji} **{sk.name}** をまだ習得していません。"
        equipped = self.get_equipped_skills(guild_id, user_id)
        if skill_key in equipped:
            new_eq = [k for k in equipped if k != skill_key]
            msg = f"↩️ {sk.emoji} **{sk.name}** を装備から外しました。"
        else:
            if sk.job_family:
                pet = self.get(guild_id, user_id)
                jkey, _ = self.get_job(guild_id, user_id, species=pet.species if pet else "dog")
                if not is_skill_usable_for_job(sk, jkey):
                    fam_label = JOB_FAMILY_LABELS.get(sk.job_family, sk.job_family)
                    return False, f"{sk.emoji} **{sk.name}** は **{fam_label}** 専用のため、現在のジョブでは装備できません。"
            if len(equipped) >= MAX_EQUIP_SKILLS:
                return False, f"スキル装備枠（最大 **{MAX_EQUIP_SKILLS}枠**）がいっぱいです。先にどれかを外してください。"
            new_eq = equipped + [skill_key]
            lv = learned.get(skill_key, 1)
            msg = f"⚡ {sk.emoji} **{sk.name} Lv.{lv}** をスキル枠（{len(new_eq)}/{MAX_EQUIP_SKILLS}）に装備しました！"
        with self._lock:
            self._conn.execute(
                "DELETE FROM pet_skills_equipped WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            )
            for idx, k in enumerate(new_eq, 1):
                self._conn.execute(
                    "INSERT INTO pet_skills_equipped (guild_id, user_id, slot, skill_key) VALUES (?, ?, ?, ?)",
                    (guild_id, user_id, idx, k),
                )
            self._conn.commit()
        return True, msg

    def reset_skills(self, guild_id: int, user_id: int) -> int:
        learned = self.get_learned_skill_levels(guild_id, user_id)
        if not learned:
            return 0
        with self._lock:
            self._conn.execute("DELETE FROM pet_skills_equipped WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
            self._conn.execute("DELETE FROM pet_skills_learned WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
            self._conn.commit()
        return len(learned)

    def get_pet_settings(self, guild_id: int) -> PetGuildSettings:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT battle_start_hour, battle_end_hour, battle_announce_channel_id,
                       raid_weekday, raid_hour, raid_tier, raid_channel_id, reward_channel_id
                FROM pet_settings WHERE guild_id = ?
                """,
                (guild_id,),
            ).fetchone()
        if row is None:
            return PetGuildSettings()
        return PetGuildSettings(
            battle_start_hour=row[0],
            battle_end_hour=row[1],
            battle_announce_channel_id=row[2],
            raid_weekday=row[3],
            raid_hour=row[4],
            raid_tier=row[5],
            raid_channel_id=row[6],
            reward_channel_id=row[7],
        )

    def list_pet_settings(self) -> list[tuple[int, PetGuildSettings]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT guild_id, battle_start_hour, battle_end_hour, battle_announce_channel_id,
                       raid_weekday, raid_hour, raid_tier, raid_channel_id, reward_channel_id
                FROM pet_settings
                """
            ).fetchall()
        result: list[tuple[int, PetGuildSettings]] = []
        for row in rows:
            result.append(
                (
                    int(row[0]),
                    PetGuildSettings(
                        battle_start_hour=row[1],
                        battle_end_hour=row[2],
                        battle_announce_channel_id=row[3],
                        raid_weekday=row[4],
                        raid_hour=row[5],
                        raid_tier=row[6],
                        raid_channel_id=row[7],
                        reward_channel_id=row[8],
                    ),
                )
            )
        return result

    def update_pet_settings(self, guild_id: int, **kwargs: int | str | None) -> PetGuildSettings:
        current = self.get_pet_settings(guild_id)
        merged = {
            "battle_start_hour": current.battle_start_hour,
            "battle_end_hour": current.battle_end_hour,
            "battle_announce_channel_id": current.battle_announce_channel_id,
            "raid_weekday": current.raid_weekday,
            "raid_hour": current.raid_hour,
            "raid_tier": current.raid_tier,
            "raid_channel_id": current.raid_channel_id,
            "reward_channel_id": current.reward_channel_id,
        }
        for k, v in kwargs.items():
            if k in merged:
                merged[k] = v
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_settings (
                    guild_id, battle_start_hour, battle_end_hour, battle_announce_channel_id,
                    raid_weekday, raid_hour, raid_tier, raid_channel_id, reward_channel_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    battle_start_hour = excluded.battle_start_hour,
                    battle_end_hour = excluded.battle_end_hour,
                    battle_announce_channel_id = excluded.battle_announce_channel_id,
                    raid_weekday = excluded.raid_weekday,
                    raid_hour = excluded.raid_hour,
                    raid_tier = excluded.raid_tier,
                    raid_channel_id = excluded.raid_channel_id,
                    reward_channel_id = excluded.reward_channel_id
                """,
                (
                    guild_id,
                    merged["battle_start_hour"],
                    merged["battle_end_hour"],
                    merged["battle_announce_channel_id"],
                    merged["raid_weekday"],
                    merged["raid_hour"],
                    merged["raid_tier"],
                    merged["raid_channel_id"],
                    merged["reward_channel_id"],
                ),
            )
            self._conn.commit()
        return self.get_pet_settings(guild_id)
