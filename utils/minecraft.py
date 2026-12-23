"""Discord内マイクラ風ミニゲーム（ペット連動・採掘・モブ/ドラゴン討伐・クラフト）。"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from utils.pet_adventure import compute_combat_stats
from utils.pet_jobs import get_job_info
from utils.pets import Pet

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MC_DB = DATA_DIR / "minecraft.db"

# つるはし（5段階）
PICKAXES: dict[str, dict[str, object]] = {
    "wood": {"name": "木のつるはし", "emoji": "🪵", "tier": 1, "power": 1, "luck": 0.00},
    "stone": {"name": "石のつるはし", "emoji": "🪨", "tier": 2, "power": 2, "luck": 0.05},
    "iron": {"name": "鉄のつるはし", "emoji": "⛏️", "tier": 3, "power": 3, "luck": 0.12},
    "diamond": {"name": "ダイヤのつるはし", "emoji": "💎", "tier": 4, "power": 5, "luck": 0.22},
    "netherite": {"name": "ネザライトのつるはし", "emoji": "🔥", "tier": 5, "power": 8, "luck": 0.35},
}

# 鉱石・素材
MC_MATERIALS: dict[str, dict[str, str]] = {
    "wood": {"name": "原木", "emoji": "🪵"},
    "cobble": {"name": "丸石", "emoji": "🪨"},
    "coal": {"name": "石炭", "emoji": "⚫"},
    "iron": {"name": "鉄インゴット", "emoji": "🔩"},
    "gold": {"name": "金インゴット", "emoji": "🪙"},
    "redstone": {"name": "レッドストーン", "emoji": "🔴"},
    "diamond": {"name": "ダイヤモンド", "emoji": "💎"},
    "blaze_rod": {"name": "ブレイズロッド", "emoji": "🔥"},
    "ancient_debris": {"name": "古代のがれき", "emoji": "🧱"},
    "dragon_scale": {"name": "ドラゴンの鱗", "emoji": "🐉"},
}

# 4バイオーム
BIOMES: dict[str, dict[str, object]] = {
    "overworld": {
        "name": "オーバーワールド（草原＆洞窟）",
        "short": "オーバーワールド",
        "emoji": "🌲",
        "min_tier": 1,
        "drops": [
            ("wood", 32),
            ("cobble", 34),
            ("coal", 16),
            ("iron", 14),
            ("gold", 4),
        ],
        "mobs": [
            ("ゾンビ", "🧟", 140, 20, 12, "iron"),
            ("スケルトン", "💀", 160, 24, 14, "coal"),
            ("クリーパー", "💣", 180, 30, 18, "iron"),
        ],
        "coin_base": 15,
    },
    "deepslate": {
        "name": "ディープスレート（深層岩鉱山）",
        "short": "深層岩鉱山",
        "emoji": "💎",
        "min_tier": 2,
        "drops": [
            ("cobble", 24),
            ("iron", 28),
            ("gold", 16),
            ("redstone", 18),
            ("diamond", 14),
        ],
        "mobs": [
            ("洞窟クモ", "🕷️", 280, 38, 22, "redstone"),
            ("エンダーマン", "👾", 360, 50, 28, "diamond"),
            ("深層ウォーデン幼体", "🔊", 440, 62, 34, "diamond"),
        ],
        "coin_base": 25,
    },
    "nether": {
        "name": "ネザー（紅蓮の異界）",
        "short": "ネザー",
        "emoji": "🔥",
        "min_tier": 3,
        "drops": [
            ("gold", 30),
            ("redstone", 20),
            ("blaze_rod", 26),
            ("diamond", 10),
            ("ancient_debris", 14),
        ],
        "mobs": [
            ("ピグリンブルート", "🐷", 520, 74, 42, "gold"),
            ("ブレイズ", "🔥", 560, 82, 46, "blaze_rod"),
            ("ウィザースケルトン", "☠️", 660, 94, 52, "ancient_debris"),
        ],
        "coin_base": 38,
    },
    "the_end": {
        "name": "ジ・エンド（終焉の島）",
        "short": "ジ・エンド",
        "emoji": "🌌",
        "min_tier": 4,
        "drops": [
            ("diamond", 32),
            ("blaze_rod", 20),
            ("ancient_debris", 26),
            ("dragon_scale", 22),
        ],
        "mobs": [
            ("エンドの守護者", "👾", 820, 110, 60, "ancient_debris"),
            ("エンダードラゴン", "🐉", 1450, 148, 76, "dragon_scale"),
        ],
        "coin_base": 55,
    },
}

# マイクラクラフトレシピ（つるはし強化 ＋ ペット用限定装備＆金のリンゴ）
MC_RECIPES: dict[str, dict[str, object]] = {
    "pick_stone": {
        "name": "石のつるはし",
        "emoji": "🪨",
        "kind": "pickaxe",
        "target": "stone",
        "desc": "採掘力UP＆深層岩鉱山を解放！",
        "cost": {"cobble": 6, "wood": 2},
    },
    "pick_iron": {
        "name": "鉄のつるはし",
        "emoji": "⛏️",
        "kind": "pickaxe",
        "target": "iron",
        "desc": "採掘力UP＆ネザーを解放！",
        "cost": {"iron": 5, "wood": 2},
    },
    "pick_diamond": {
        "name": "ダイヤのつるはし",
        "emoji": "💎",
        "kind": "pickaxe",
        "target": "diamond",
        "desc": "高採掘力＆ジ・エンドを解放！",
        "cost": {"diamond": 4, "iron": 3},
    },
    "pick_netherite": {
        "name": "ネザライトのつるはし",
        "emoji": "🔥",
        "kind": "pickaxe",
        "target": "netherite",
        "desc": "最強の採掘力＆レア鉱石運大幅UP！",
        "cost": {"ancient_debris": 4, "diamond": 3, "gold": 4},
    },
    "pet_golden_apple": {
        "name": "金のリンゴ（ペット育成）",
        "emoji": "🍎",
        "kind": "pet_item",
        "target": "mc_golden_apple",
        "desc": "ペット成長+5＆まんぷく・げんき全回復（/pet bagで使用）",
        "cost": {"gold": 3, "wood": 2},
    },
    "pet_iron_sword": {
        "name": "鉄の剣（ペット限定装備）",
        "emoji": "⚔️",
        "kind": "pet_item",
        "target": "mc_iron_sword",
        "desc": "ペットHP+60 / 攻撃+20 / 防御+12（/pet bagで装備）",
        "cost": {"iron": 6, "coal": 3},
    },
    "pet_diamond_sword": {
        "name": "ダイヤの剣（ペット限定装備）",
        "emoji": "💎",
        "kind": "pet_item",
        "target": "mc_diamond_sword",
        "desc": "ペットHP+120 / 攻撃+40 / 会心+8%（/pet bagで装備）",
        "cost": {"diamond": 5, "blaze_rod": 2},
    },
    "pet_netherite_armor": {
        "name": "ネザライトの鎧（ペット最強装備）",
        "emoji": "🔥",
        "kind": "pet_item",
        "target": "mc_netherite_armor",
        "desc": "ペットHP+210 / 攻撃+46 / 防御+42（/pet bagで装備）",
        "cost": {"ancient_debris": 5, "dragon_scale": 3, "diamond": 4},
    },
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS mc_profiles (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    pickaxe TEXT NOT NULL DEFAULT 'wood',
    biome TEXT NOT NULL DEFAULT 'overworld',
    mines_total INTEGER NOT NULL DEFAULT 0,
    mobs_killed INTEGER NOT NULL DEFAULT 0,
    dragons_killed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS mc_inventory (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    item_key TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, item_key)
);
"""


@dataclass(frozen=True)
class McProfile:
    guild_id: int
    user_id: int
    pickaxe: str
    biome: str
    mines_total: int
    mobs_killed: int
    dragons_killed: int


class MinecraftStore:
    def __init__(self, path: Path = MC_DB) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def get_profile(self, guild_id: int, user_id: int) -> McProfile:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT pickaxe, biome, mines_total, mobs_killed, dragons_killed
                FROM mc_profiles WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT OR IGNORE INTO mc_profiles (guild_id, user_id) VALUES (?, ?)",
                    (guild_id, user_id),
                )
                self._conn.commit()
                return McProfile(guild_id, user_id, "wood", "overworld", 0, 0, 0)
        return McProfile(
            guild_id=guild_id,
            user_id=user_id,
            pickaxe=str(row[0]) if row[0] in PICKAXES else "wood",
            biome=str(row[1]) if row[1] in BIOMES else "overworld",
            mines_total=int(row[2]),
            mobs_killed=int(row[3]),
            dragons_killed=int(row[4]),
        )

    def set_biome(self, guild_id: int, user_id: int, biome: str) -> McProfile:
        prof = self.get_profile(guild_id, user_id)
        if biome not in BIOMES:
            return prof
        with self._lock:
            self._conn.execute(
                "UPDATE mc_profiles SET biome = ? WHERE guild_id = ? AND user_id = ?",
                (biome, guild_id, user_id),
            )
            self._conn.commit()
        return self.get_profile(guild_id, user_id)

    def set_pickaxe(self, guild_id: int, user_id: int, pickaxe: str) -> McProfile:
        prof = self.get_profile(guild_id, user_id)
        if pickaxe not in PICKAXES:
            return prof
        with self._lock:
            self._conn.execute(
                "UPDATE mc_profiles SET pickaxe = ? WHERE guild_id = ? AND user_id = ?",
                (pickaxe, guild_id, user_id),
            )
            self._conn.commit()
        return self.get_profile(guild_id, user_id)

    def add_stats(self, guild_id: int, user_id: int, *, mines: int = 0, mobs: int = 0, dragons: int = 0) -> None:
        self.get_profile(guild_id, user_id)
        with self._lock:
            self._conn.execute(
                """
                UPDATE mc_profiles
                SET mines_total = mines_total + ?,
                    mobs_killed = mobs_killed + ?,
                    dragons_killed = dragons_killed + ?
                WHERE guild_id = ? AND user_id = ?
                """,
                (max(0, mines), max(0, mobs), max(0, dragons), guild_id, user_id),
            )
            self._conn.commit()

    def get_inventory(self, guild_id: int, user_id: int) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT item_key, quantity FROM mc_inventory WHERE guild_id = ? AND user_id = ? AND quantity > 0",
                (guild_id, user_id),
            ).fetchall()
        return {str(k): int(q) for k, q in rows}

    def add_material(self, guild_id: int, user_id: int, item_key: str, amount: int = 1) -> int:
        if amount <= 0:
            return 0
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO mc_inventory (guild_id, user_id, item_key, quantity)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id, item_key) DO UPDATE SET
                    quantity = mc_inventory.quantity + excluded.quantity
                """,
                (guild_id, user_id, item_key, int(amount)),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT quantity FROM mc_inventory WHERE guild_id = ? AND user_id = ? AND item_key = ?",
                (guild_id, user_id, item_key),
            ).fetchone()
        return int(row[0]) if row else 0

    def consume_materials(self, guild_id: int, user_id: int, cost: dict[str, int]) -> bool:
        inv = self.get_inventory(guild_id, user_id)
        if any(inv.get(k, 0) < need for k, need in cost.items()):
            return False
        with self._lock:
            for k, need in cost.items():
                new_q = inv[k] - need
                if new_q <= 0:
                    self._conn.execute(
                        "DELETE FROM mc_inventory WHERE guild_id = ? AND user_id = ? AND item_key = ?",
                        (guild_id, user_id, k),
                    )
                else:
                    self._conn.execute(
                        "UPDATE mc_inventory SET quantity = ? WHERE guild_id = ? AND user_id = ? AND item_key = ?",
                        (new_q, guild_id, user_id, k),
                    )
            self._conn.commit()
        return True


def can_craft_mc(inv: dict[str, int], recipe_key: str) -> bool:
    rec = MC_RECIPES.get(recipe_key)
    if not rec:
        return False
    cost: dict[str, int] = rec["cost"]  # type: ignore[assignment]
    return all(inv.get(k, 0) >= q for k, q in cost.items())


def format_mc_cost(recipe_key: str, inv: dict[str, int]) -> str:
    rec = MC_RECIPES[recipe_key]
    cost: dict[str, int] = rec["cost"]  # type: ignore[assignment]
    parts = []
    for k, need in cost.items():
        m = MC_MATERIALS.get(k, {"emoji": "📦", "name": k})
        parts.append(f"{m['emoji']}{m['name']} {inv.get(k, 0)}/{need}")
    return " ＋ ".join(parts)


@dataclass(frozen=True)
class MineOutcome:
    drops: list[tuple[str, int]]
    coins: int
    pet_xp: int
    job_xp: int
    pet_bonus_note: str
    headline: str


def run_mine_action(
    prof: McProfile,
    pet: Pet | None,
    *,
    job_key: str | None = None,
    job_level: int = 1,
) -> MineOutcome:
    """ペットと一緒に採掘する（ペットのLv＆ジョブで採掘量・レア運UP）。"""
    biome = BIOMES[prof.biome]
    pick = PICKAXES[prof.pickaxe]
    power = int(pick["power"])
    luck = float(pick["luck"])

    pet_bonus_note = "（ペットを迎えると採掘ボーナスUP！）"
    rolls = 2 + (1 if power >= 3 else 0) + (1 if power >= 5 else 0)
    if pet is not None:
        jinfo = get_job_info(job_key or "hero")
        luck += min(0.25, pet.level * 0.003 + job_level * 0.008)
        if pet.level >= 20:
            rolls += 1
        if pet.level >= 50:
            rolls += 1
        pet_bonus_note = f"🐾 {pet.name}（Lv.{pet.level} {jinfo['emoji']}{jinfo['name']}）が採掘をサポート！"

    raw_drops: list[tuple[str, int]] = list(biome["drops"])  # type: ignore[arg-type]
    # レア鉱石（後ろの要素ほど希少）に luck 補正を加える
    weights = []
    for idx, (_k, w) in enumerate(raw_drops):
        rarity_boost = 1.0 + luck * (idx / max(1, len(raw_drops) - 1)) * 2.2
        weights.append(w * rarity_boost)

    found: dict[str, int] = {}
    for _ in range(rolls):
        chosen = random.choices([k for k, _ in raw_drops], weights=weights, k=1)[0]
        qty = 1 + (1 if random.random() < (0.18 + power * 0.05) else 0)
        found[chosen] = found.get(chosen, 0) + qty

    coins = int(biome["coin_base"]) + power * 3 + (pet.level // 5 if pet else 0)
    pet_xp = 1 if (pet is not None and random.random() < 0.65) else 0
    job_xp = 12 + int(pick["tier"]) * 3 if pet is not None else 0

    top_k = max(found.items(), key=lambda kv: kv[1])[0]
    m_info = MC_MATERIALS[top_k]
    headline = f"{pick['emoji']} {m_info['name']} などを採掘した！"
    return MineOutcome(
        drops=list(found.items()),
        coins=coins,
        pet_xp=pet_xp,
        job_xp=job_xp,
        pet_bonus_note=pet_bonus_note,
        headline=headline,
    )


@dataclass(frozen=True)
class HuntOutcome:
    mob_name: str
    mob_emoji: str
    is_dragon: bool
    victory: bool
    logs: list[str]
    drops: list[tuple[str, int]]
    coins: int
    pet_xp: int
    pet_food: int
    job_xp: int
    headline: str


def run_hunt_action(
    prof: McProfile,
    pet: Pet,
    *,
    equipped_key: str | None = None,
    job_key: str | None = None,
    job_level: int = 1,
) -> HuntOutcome:
    """ペットと一緒にマイクラモブ（またはエンダードラゴン）と戦う。"""
    biome = BIOMES[prof.biome]
    mobs = list(biome["mobs"])  # type: ignore[arg-type]
    mob_name, mob_emoji, m_hp, m_atk, m_def, drop_key = random.choice(mobs)
    is_dragon = "ドラゴン" in mob_name

    stats = compute_combat_stats(pet, equipped_key=equipped_key, job_key=job_key, job_level=job_level)
    pick_bonus = int(PICKAXES[prof.pickaxe]["power"]) * 10
    p_hp = stats.max_hp
    p_atk = stats.atk + pick_bonus
    e_hp = int(m_hp)
    logs: list[str] = [f"{mob_emoji} **{mob_name}**（HP {e_hp}）が現れた！"]

    for turn in range(1, 10):
        use_skill = (turn % 2 == 0)
        mult = 1.65 if use_skill else 1.05
        dmg = max(15, int(round((p_atk * mult - m_def * 0.35) * random.uniform(0.92, 1.15))))
        e_hp = max(0, e_hp - dmg)
        if use_skill:
            logs.append(f"T{turn}: {stats.skill_emoji} **{pet.name}** の『{stats.skill_name}』！ **{dmg}** ダメージ！")
        else:
            logs.append(f"T{turn}: ⚔️ **{pet.name}** の攻撃！ **{dmg}** ダメージ！")
        if e_hp <= 0:
            break
        edmg = max(8, int(round((m_atk - stats.defense * 0.42) * random.uniform(0.88, 1.12))))
        p_hp = max(0, p_hp - edmg)
        logs.append(f"T{turn}: {mob_emoji} {mob_name} の反撃！ **{edmg}** ダメージ（残HP {p_hp}）")
        if p_hp <= 0:
            break

    victory = e_hp <= 0
    if victory:
        qty = 2 if is_dragon else 1
        drops = [(drop_key, qty)]
        if is_dragon:
            drops.append(("diamond", 2))
        coins = int(biome["coin_base"]) * (3 if is_dragon else 2)
        pet_xp = 5 if is_dragon else 2
        pet_food = 2 if is_dragon else 1
        job_xp = 45 if is_dragon else 24
        headline = f"🏆 {mob_name} を討伐した！"
    else:
        drops = []
        coins = 8
        pet_xp = 1
        pet_food = 0
        job_xp = 10
        headline = f"💨 {mob_name} から撤退した…"

    return HuntOutcome(
        mob_name=mob_name,
        mob_emoji=mob_emoji,
        is_dragon=is_dragon,
        victory=victory,
        logs=logs[-6:],
        drops=drops,
        coins=coins,
        pet_xp=pet_xp,
        pet_food=pet_food,
        job_xp=job_xp,
        headline=headline,
    )
