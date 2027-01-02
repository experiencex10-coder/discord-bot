"""無限バトルタワー・サーバートーナメント大会・タマゴ＆配合（ブリーディング）エンジン＆DB。"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from utils.pet_adventure import ITEMS, CombatStats, _calc_damage, compute_combat_stats
from utils.pet_elements import ELEMENT_KEYS, element_effectiveness_tag, element_label, element_multiplier
from utils.pet_traits import roll_iv_bonus, roll_nature, roll_shiny
from utils.pets import DATA_DIR, Pet, evolution_stage

ENDGAME_DB = DATA_DIR / "pet_endgame.db"

AWAKEN_MAX = 5
AWAKEN_COSTS: dict[int, int] = {
    1: 1000,
    2: 2000,
    3: 3500,
    4: 5500,
    5: 8000,
}

LAB_COSTS: dict[str, int] = {
    "mint": 800,         # 性格変更ミント
    "bottle_cap": 600,   # ぎんのおうかん（個体値+1%、上限+10%）
    "shiny_drop": 8000,  # シャイニーの雫（色違い化）
}

DEX_MILESTONES: dict[str, dict] = {
    "species_3": {
        "label": "図鑑 3種発見",
        "req_species": 3,
        "req_shiny": 0,
        "coins": 500,
        "food": 3,
        "premium_food": 1,
    },
    "species_6": {
        "label": "図鑑 6種発見",
        "req_species": 6,
        "req_shiny": 0,
        "coins": 1200,
        "food": 6,
        "premium_food": 2,
    },
    "species_9": {
        "label": "図鑑 9種発見",
        "req_species": 9,
        "req_shiny": 0,
        "coins": 2500,
        "food": 10,
        "premium_food": 3,
    },
    "species_12": {
        "label": "図鑑 全12種コンプリート",
        "req_species": 12,
        "req_shiny": 0,
        "coins": 6000,
        "food": 15,
        "premium_food": 5,
    },
    "shiny_1": {
        "label": "初の色違い（シャイニー）発見",
        "req_species": 0,
        "req_shiny": 1,
        "req_mythical": 0,
        "coins": 2000,
        "food": 5,
        "premium_food": 2,
    },
    "mythical_1": {
        "label": "幻のりすモン 初発見",
        "req_species": 0,
        "req_shiny": 0,
        "req_mythical": 1,
        "coins": 3000,
        "food": 8,
        "premium_food": 3,
    },
    "mythical_5": {
        "label": "幻のりすモン 全5種コンプリート",
        "req_species": 0,
        "req_shiny": 0,
        "req_mythical": 5,
        "coins": 12000,
        "food": 20,
        "premium_food": 8,
    },
}

EXPEDITION_COURSES: dict[str, dict] = {
    "short": {
        "name": "🌲 近くの森を探索（1時間）",
        "duration_sec": 3600,
        "coins_range": (180, 280),
        "food": 2,
        "xp": 2,
        "mat_count": 1,
        "bonus_food_chance": 0.10,
    },
    "medium": {
        "name": "⛰️ 古代遺跡の調査（3時間）",
        "duration_sec": 10800,
        "coins_range": (500, 750),
        "food": 4,
        "xp": 5,
        "mat_count": 2,
        "bonus_food_chance": 0.25,
    },
    "long": {
        "name": "🌌 星界の秘境遠征（6時間）",
        "duration_sec": 21600,
        "coins_range": (1100, 1600),
        "food": 8,
        "xp": 10,
        "mat_count": 3,
        "bonus_food_chance": 0.50,
    },
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tower_records (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    best_floor INTEGER NOT NULL DEFAULT 0,
    total_runs INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS tournament_champions (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    wins INTEGER NOT NULL DEFAULT 0,
    last_won_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_eggs (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    species TEXT NOT NULL,
    element TEXT NOT NULL,
    parent_a_name TEXT NOT NULL,
    parent_b_name TEXT NOT NULL,
    parent_a_iv INTEGER NOT NULL DEFAULT 0,
    parent_b_iv INTEGER NOT NULL DEFAULT 0,
    steps INTEGER NOT NULL DEFAULT 0,
    steps_needed INTEGER NOT NULL DEFAULT 15,
    created_at REAL NOT NULL,
    last_warm_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_dex (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    species TEXT NOT NULL,
    max_stage INTEGER NOT NULL DEFAULT 1,
    shiny_seen INTEGER NOT NULL DEFAULT 0,
    first_seen_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, species)
);
CREATE TABLE IF NOT EXISTS pet_dex_claims (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    milestone_key TEXT NOT NULL,
    claimed_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, milestone_key)
);
CREATE TABLE IF NOT EXISTS pet_expeditions (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    course_key TEXT NOT NULL,
    started_at REAL NOT NULL,
    ends_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id, slot)
);
CREATE TABLE IF NOT EXISTS pet_sphere_points (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    sp INTEGER NOT NULL DEFAULT 0,
    starter_claimed INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS pet_sphere_nodes (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    node_id TEXT NOT NULL,
    unlocked_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, slot, node_id)
);
"""


@dataclass
class DexEntry:
    species: str
    max_stage: int
    shiny_seen: bool
    first_seen_at: float


@dataclass
class PetExpedition:
    guild_id: int
    user_id: int
    slot: int
    course_key: str
    started_at: float
    ends_at: float

    @property
    def is_done(self) -> bool:
        return time.time() >= self.ends_at


def roll_expedition_rewards(course_key: str) -> dict:
    """遠征完了時の報酬を抽選して返す。"""
    c = EXPEDITION_COURSES.get(course_key, EXPEDITION_COURSES["short"])
    lo, hi = c["coins_range"]
    coins = random.randint(int(lo), int(hi))
    food = int(c["food"])
    xp = int(c["xp"])
    mat_keys = [k for k, v in ITEMS.items() if v.get("kind") == "material"]
    materials: list[str] = []
    if mat_keys:
        for _ in range(int(c["mat_count"])):
            materials.append(random.choice(mat_keys))
    bonus_item = "premium_food" if random.random() < float(c.get("bonus_food_chance", 0.0)) else None
    return {
        "coins": coins,
        "food": food,
        "xp": xp,
        "materials": materials,
        "bonus_item": bonus_item,
    }


@dataclass
class PetEgg:
    guild_id: int
    user_id: int
    species: str
    element: str
    parent_a_name: str
    parent_b_name: str
    parent_a_iv: int
    parent_b_iv: int
    steps: int
    steps_needed: int
    created_at: float
    last_warm_at: float

    @property
    def ready_to_hatch(self) -> bool:
        return self.steps >= self.steps_needed


class PetEndgameStore:
    def __init__(self, path: Path = ENDGAME_DB) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- バトルタワー記録 ---
    def record_tower(self, guild_id: int, user_id: int, floor_cleared: int) -> tuple[int, bool]:
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT best_floor, total_runs FROM tower_records WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            old_best = int(row[0]) if row else 0
            new_best = max(old_best, int(floor_cleared))
            is_record = int(floor_cleared) > old_best
            self._conn.execute(
                """
                INSERT INTO tower_records (guild_id, user_id, best_floor, total_runs, updated_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    best_floor = MAX(tower_records.best_floor, excluded.best_floor),
                    total_runs = tower_records.total_runs + 1,
                    updated_at = excluded.updated_at
                """,
                (guild_id, user_id, new_best, now),
            )
            self._conn.commit()
        return new_best, is_record

    def tower_ranking(self, guild_id: int, limit: int = 10) -> list[tuple[int, int, int]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT user_id, best_floor, total_runs
                FROM tower_records
                WHERE guild_id = ? AND best_floor > 0
                ORDER BY best_floor DESC, updated_at ASC
                LIMIT ?
                """,
                (guild_id, limit),
            ).fetchall()
        return [(int(r[0]), int(r[1]), int(r[2])) for r in rows]

    # --- トーナメント優勝履歴 ---
    def record_champion(self, guild_id: int, user_id: int) -> int:
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO tournament_champions (guild_id, user_id, wins, last_won_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    wins = tournament_champions.wins + 1,
                    last_won_at = excluded.last_won_at
                """,
                (guild_id, user_id, now),
            )
            row = self._conn.execute(
                "SELECT wins FROM tournament_champions WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            self._conn.commit()
        return int(row[0]) if row else 1

    def champion_ranking(self, guild_id: int, limit: int = 10) -> list[tuple[int, int]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT user_id, wins FROM tournament_champions
                WHERE guild_id = ? ORDER BY wins DESC, last_won_at ASC LIMIT ?
                """,
                (guild_id, limit),
            ).fetchall()
        return [(int(r[0]), int(r[1])) for r in rows]

    # --- タマゴ＆配合 ---
    def get_egg(self, guild_id: int, user_id: int) -> PetEgg | None:
        with self._lock:
            r = self._conn.execute(
                """
                SELECT guild_id, user_id, species, element, parent_a_name, parent_b_name,
                       parent_a_iv, parent_b_iv, steps, steps_needed, created_at, last_warm_at
                FROM pet_eggs WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            ).fetchone()
        if r is None:
            return None
        return PetEgg(
            guild_id=int(r[0]), user_id=int(r[1]), species=str(r[2]), element=str(r[3]),
            parent_a_name=str(r[4]), parent_b_name=str(r[5]),
            parent_a_iv=int(r[6]), parent_b_iv=int(r[7]),
            steps=int(r[8]), steps_needed=int(r[9]),
            created_at=float(r[10]), last_warm_at=float(r[11]),
        )

    def create_egg(self, guild_id: int, user_id: int, parent_a: Pet, parent_b: Pet) -> PetEgg:
        species = random.choice([parent_a.species, parent_b.species])
        element = random.choice([parent_a.element, parent_b.element])
        now = time.time()
        egg = PetEgg(
            guild_id=guild_id, user_id=user_id, species=species, element=element,
            parent_a_name=parent_a.name, parent_b_name=parent_b.name,
            parent_a_iv=int(parent_a.iv_bonus), parent_b_iv=int(parent_b.iv_bonus),
            steps=0, steps_needed=15, created_at=now, last_warm_at=0.0,
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_eggs (
                    guild_id, user_id, species, element, parent_a_name, parent_b_name,
                    parent_a_iv, parent_b_iv, steps, steps_needed, created_at, last_warm_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    species=excluded.species, element=excluded.element,
                    parent_a_name=excluded.parent_a_name, parent_b_name=excluded.parent_b_name,
                    parent_a_iv=excluded.parent_a_iv, parent_b_iv=excluded.parent_b_iv,
                    steps=0, steps_needed=excluded.steps_needed,
                    created_at=excluded.created_at, last_warm_at=0
                """,
                (
                    guild_id, user_id, egg.species, egg.element, egg.parent_a_name, egg.parent_b_name,
                    egg.parent_a_iv, egg.parent_b_iv, 0, egg.steps_needed, now, 0.0,
                ),
            )
            self._conn.commit()
        return egg

    def add_egg_steps(self, guild_id: int, user_id: int, delta: int, *, set_warm_ts: bool = False) -> PetEgg | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT steps, steps_needed FROM pet_eggs WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if row is None:
                return None
            new_steps = min(int(row[1]), int(row[0]) + max(0, int(delta)))
            if set_warm_ts:
                self._conn.execute(
                    "UPDATE pet_eggs SET steps = ?, last_warm_at = ? WHERE guild_id = ? AND user_id = ?",
                    (new_steps, time.time(), guild_id, user_id),
                )
            else:
                self._conn.execute(
                    "UPDATE pet_eggs SET steps = ? WHERE guild_id = ? AND user_id = ?",
                    (new_steps, guild_id, user_id),
                )
            self._conn.commit()
        return self.get_egg(guild_id, user_id)

    def delete_egg(self, guild_id: int, user_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM pet_eggs WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
            self._conn.commit()

    # --- りすモン図鑑 ---
    def sync_dex_from_party(self, guild_id: int, user_id: int, party: list[Pet]) -> None:
        """手持ちパーティの種族・進化段階・色違い発見を図鑑へ自動登録する。"""
        if not party:
            return
        now = time.time()
        with self._lock:
            for p in party:
                st = evolution_stage(p.level)
                sh = 1 if p.is_shiny else 0
                self._conn.execute(
                    """
                    INSERT INTO pet_dex (guild_id, user_id, species, max_stage, shiny_seen, first_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(guild_id, user_id, species) DO UPDATE SET
                        max_stage = MAX(pet_dex.max_stage, excluded.max_stage),
                        shiny_seen = MAX(pet_dex.shiny_seen, excluded.shiny_seen)
                    """,
                    (guild_id, user_id, p.species, st, sh, now),
                )
            self._conn.commit()

    def get_dex(self, guild_id: int, user_id: int) -> dict[str, DexEntry]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT species, max_stage, shiny_seen, first_seen_at
                FROM pet_dex WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            ).fetchall()
        return {
            str(r[0]): DexEntry(
                species=str(r[0]),
                max_stage=int(r[1]),
                shiny_seen=bool(r[2]),
                first_seen_at=float(r[3]),
            )
            for r in rows
        }

    def get_dex_claims(self, guild_id: int, user_id: int) -> set[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT milestone_key FROM pet_dex_claims WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchall()
        return {str(r[0]) for r in rows}

    def claim_dex_milestone(self, guild_id: int, user_id: int, milestone_key: str) -> bool:
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT OR IGNORE INTO pet_dex_claims (guild_id, user_id, milestone_key, claimed_at)
                VALUES (?, ?, ?, ?)
                """,
                (guild_id, user_id, milestone_key, now),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # --- 控えペットの放置遠征 ---
    def get_expeditions(self, guild_id: int, user_id: int) -> list[PetExpedition]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT guild_id, user_id, slot, course_key, started_at, ends_at
                FROM pet_expeditions
                WHERE guild_id = ? AND user_id = ?
                ORDER BY slot ASC
                """,
                (guild_id, user_id),
            ).fetchall()
        return [
            PetExpedition(
                guild_id=int(r[0]),
                user_id=int(r[1]),
                slot=int(r[2]),
                course_key=str(r[3]),
                started_at=float(r[4]),
                ends_at=float(r[5]),
            )
            for r in rows
        ]

    def start_expedition(self, guild_id: int, user_id: int, slot: int, course_key: str) -> PetExpedition:
        c = EXPEDITION_COURSES.get(course_key, EXPEDITION_COURSES["short"])
        now = time.time()
        ends = now + float(c["duration_sec"])
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_expeditions (guild_id, user_id, slot, course_key, started_at, ends_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id, slot) DO UPDATE SET
                    course_key = excluded.course_key,
                    started_at = excluded.started_at,
                    ends_at = excluded.ends_at
                """,
                (guild_id, user_id, slot, course_key, now, ends),
            )
            self._conn.commit()
        return PetExpedition(guild_id, user_id, slot, course_key, now, ends)

    def claim_expedition(self, guild_id: int, user_id: int, slot: int) -> PetExpedition | None:
        with self._lock:
            r = self._conn.execute(
                """
                SELECT guild_id, user_id, slot, course_key, started_at, ends_at
                FROM pet_expeditions
                WHERE guild_id = ? AND user_id = ? AND slot = ?
                """,
                (guild_id, user_id, slot),
            ).fetchone()
            if r is None:
                return None
            exp = PetExpedition(
                guild_id=int(r[0]),
                user_id=int(r[1]),
                slot=int(r[2]),
                course_key=str(r[3]),
                started_at=float(r[4]),
                ends_at=float(r[5]),
            )
            if not exp.is_done:
                return None
            self._conn.execute(
                "DELETE FROM pet_expeditions WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, slot),
            )
            self._conn.commit()
        return exp

    # --- 専用スフィアポイント（SP）＆星界スフィア盤 ---
    def get_sp(self, guild_id: int, user_id: int) -> int:
        with self._lock:
            r = self._conn.execute(
                "SELECT sp FROM pet_sphere_points WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        return int(r[0]) if r else 0

    def ensure_starter_sp(self, guild_id: int, user_id: int, bonus: int = 12) -> tuple[int, bool]:
        """初回スフィア盤オープン時にスターターSPを付与する。(現在SP, 初回付与されたか)"""
        now = time.time()
        with self._lock:
            r = self._conn.execute(
                "SELECT sp, starter_claimed FROM pet_sphere_points WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            if r is None:
                self._conn.execute(
                    "INSERT INTO pet_sphere_points (guild_id, user_id, sp, starter_claimed, updated_at) VALUES (?, ?, ?, 1, ?)",
                    (guild_id, user_id, bonus, now),
                )
                self._conn.commit()
                return bonus, True
            if int(r[1]) == 0:
                new_sp = int(r[0]) + bonus
                self._conn.execute(
                    "UPDATE pet_sphere_points SET sp = ?, starter_claimed = 1, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                    (new_sp, now, guild_id, user_id),
                )
                self._conn.commit()
                return new_sp, True
            return int(r[0]), False

    def add_sp(self, guild_id: int, user_id: int, delta: int) -> int:
        if delta <= 0:
            return self.get_sp(guild_id, user_id)
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pet_sphere_points (guild_id, user_id, sp, starter_claimed, updated_at)
                VALUES (?, ?, ?, 0, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    sp = pet_sphere_points.sp + excluded.sp,
                    updated_at = excluded.updated_at
                """,
                (guild_id, user_id, int(delta), now),
            )
            r = self._conn.execute(
                "SELECT sp FROM pet_sphere_points WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            self._conn.commit()
        return int(r[0]) if r else int(delta)

    def spend_sp(self, guild_id: int, user_id: int, cost: int) -> tuple[bool, int]:
        if cost <= 0:
            return True, self.get_sp(guild_id, user_id)
        now = time.time()
        with self._lock:
            r = self._conn.execute(
                "SELECT sp FROM pet_sphere_points WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
            cur = int(r[0]) if r else 0
            if cur < cost:
                return False, cur
            rem = cur - cost
            self._conn.execute(
                "UPDATE pet_sphere_points SET sp = ?, updated_at = ? WHERE guild_id = ? AND user_id = ?",
                (rem, now, guild_id, user_id),
            )
            self._conn.commit()
        return True, rem

    def get_unlocked_sphere_nodes(self, guild_id: int, user_id: int, slot: int) -> set[str]:
        from utils.pet_sphere import normalize_unlocked

        with self._lock:
            rows = self._conn.execute(
                "SELECT node_id FROM pet_sphere_nodes WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, int(slot)),
            ).fetchall()
        return normalize_unlocked(str(r[0]) for r in rows)

    def unlock_sphere_node(self, guild_id: int, user_id: int, slot: int, node_id: str) -> tuple[bool, str, int]:
        """隣接条件・SP残高を検証しノードを解放する。(成功, メッセージ, 残SP)"""
        from utils.pet_sphere import SPHERE_ADJ, SPHERE_NODES

        node = SPHERE_NODES.get(node_id)
        if node is None:
            return False, "存在しないマスです。", self.get_sp(guild_id, user_id)
        unlocked = self.get_unlocked_sphere_nodes(guild_id, user_id, slot)
        if node_id in unlocked:
            return False, "すでに解放済みのマスです。", self.get_sp(guild_id, user_id)
        if not (SPHERE_ADJ.get(node_id, set()) & unlocked):
            return False, "解放済みのマスに隣接していないため解放できません。", self.get_sp(guild_id, user_id)

        ok, rem = self.spend_sp(guild_id, user_id, node.sp_cost)
        if not ok:
            return False, f"SPが足りません！（必要: {node.sp_cost} SP / 所持: {rem} SP）", rem

        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO pet_sphere_nodes (guild_id, user_id, slot, node_id, unlocked_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (guild_id, user_id, int(slot), node_id, now),
            )
            self._conn.commit()
        return True, f"**[{node.code}] {node.name}** を解放しました！（{node.desc}）", rem

    def reset_sphere_nodes(self, guild_id: int, user_id: int, slot: int) -> tuple[int, int]:
        """指定枠のスフィア盤を初期化し、使用したSPを全額返還する。(解除数, 返還SP)"""
        from utils.pet_sphere import SPHERE_NODES

        unlocked = self.get_unlocked_sphere_nodes(guild_id, user_id, slot)
        to_reset = [nid for nid in unlocked if nid != "origin" and nid in SPHERE_NODES]
        refund_sp = sum(SPHERE_NODES[nid].sp_cost for nid in to_reset)
        if not to_reset:
            return 0, 0
        with self._lock:
            self._conn.execute(
                "DELETE FROM pet_sphere_nodes WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (guild_id, user_id, int(slot)),
            )
            self._conn.commit()
        if refund_sp > 0:
            self.add_sp(guild_id, user_id, refund_sp)
        return len(to_reset), refund_sp


def grant_sphere_points(guild_id: int, user_id: int, delta: int, db_path: Path = ENDGAME_DB) -> int:
    """他Cog（PetCog等）から手軽に専用SPを付与するヘルパー。"""
    if delta <= 0:
        return 0
    store = PetEndgameStore(db_path)
    try:
        return store.add_sp(guild_id, user_id, delta)
    finally:
        store.close()


# ==============================================================================
# 無限バトルタワー戦闘ロジック
# ==============================================================================
_TOWER_MOB_NAMES = [
    ("星屑スライム", "🫧"), ("蒼炎ウルフ", "🐺"), ("翠葉グリフォン", "🦅"),
    ("雷鳴ナイト", "⚔️"), ("深淵ゴーレム", "🗿"), ("白銀のワイバーン", "🐉"),
]
_TOWER_BOSS_NAMES = [
    ("タワー守護者・アークナイト", "🛡️"),
    ("星界の覇竜・バハムート", "🐉"),
    ("終焉の熾天使・ルシファー", "👑"),
]


@dataclass
class TowerUnit:
    pet: Pet
    stats: CombatStats
    hp: int
    max_hp: int


@dataclass
class BattleTowerRun:
    guild_id: int
    user_id: int
    team: list[TowerUnit]
    floor: int = 1
    cleared_floors: int = 0
    active_idx: int = 0
    finished: bool = False
    logs: list[str] = field(default_factory=list)

    @property
    def alive_count(self) -> int:
        return sum(1 for u in self.team if u.hp > 0)

    def fight_current_floor(self) -> tuple[bool, list[str]]:
        """現在階層の敵と3匹リレーで戦う（すばやさ順＆5属性相性）。"""
        fl = self.floor
        is_mega = fl % 10 == 0
        is_mini = (fl % 5 == 0) and not is_mega
        if is_mega or is_mini:
            ename, eemoji = _TOWER_BOSS_NAMES[(fl // 5) % len(_TOWER_BOSS_NAMES)]
            tag = "👑【10F大ボス】" if is_mega else "🔥【5F中ボス】"
        else:
            ename, eemoji = _TOWER_MOB_NAMES[fl % len(_TOWER_MOB_NAMES)]
            tag = f"【{fl}F】"
        e_el = ELEMENT_KEYS[(fl * 2 + random.randint(0, 1)) % len(ELEMENT_KEYS)]
        scale = 1.0 + (fl - 1) * 0.14 + (0.28 if is_mega else (0.14 if is_mini else 0.0))
        e_hp = int(round(125 * scale))
        e_atk = int(round(26 * scale))
        e_def = int(round(12 * scale))
        e_spd = int(round(18 + fl * 1.4))

        logs = [f"{tag} {eemoji} **{ename}**（{element_label(e_el)} / HP {e_hp:,} / 速{e_spd}）が現れた！"]
        for t in range(1, 26):
            while self.active_idx < len(self.team) and self.team[self.active_idx].hp <= 0:
                self.active_idx += 1
            if self.active_idx >= len(self.team) or e_hp <= 0:
                break
            u = self.team[self.active_idx]
            p_first = u.stats.spd > e_spd or (u.stats.spd == e_spd and random.random() < 0.5)
            p_el_m = element_multiplier(u.stats.element, e_el)
            e_el_m = element_multiplier(e_el, u.stats.element)

            def _player_act() -> None:
                nonlocal e_hp
                use_sk = (t % 3 == 0) or (random.random() < 0.22)
                dmg, crit = _calc_damage(u.stats.atk, e_def, u.stats.crit_rate, multiplier=(1.55 if use_sk else 1.0) * p_el_m)
                e_hp = max(0, e_hp - dmg)
                if u.stats.lifesteal_rate > 0:
                    u.hp = min(u.max_hp, u.hp + max(5, int(round(dmg * u.stats.lifesteal_rate))))
                et = element_effectiveness_tag(p_el_m)
                ct = "💥" if crit else ""
                if e_hp <= 0 or t <= 2 or use_sk:
                    logs.append(f"T{t}: {u.stats.skill_emoji if use_sk else '⚔️'} **{u.pet.name}** → **{dmg}**{ct} {et}（敵残HP {e_hp}）")

            def _enemy_act() -> None:
                edmg, _ = _calc_damage(e_atk, u.stats.defense, 0.08, multiplier=e_el_m)
                u.hp = max(0, u.hp - edmg)
                if u.hp <= 0:
                    logs.append(f"💥 **{u.pet.name}** が倒れた！（敵残HP {e_hp}）")

            if p_first:
                _player_act()
                if e_hp > 0:
                    _enemy_act()
            else:
                _enemy_act()
                if u.hp > 0:
                    _player_act()

        if e_hp <= 0:
            self.cleared_floors = fl
            self.floor += 1
            # 階層クリアごとに生存メンバーを20%回復
            for u in self.team:
                if u.hp > 0:
                    u.hp = min(u.max_hp, u.hp + max(10, int(round(u.max_hp * 0.20))))
            logs.append(f"✅ **{fl}F 突破！**（生存ペットのHPが20%回復）")
            self.logs = logs[-8:]
            return True, self.logs

        self.finished = True
        logs.append(f"💀 **{fl}F で敗退…**（到達記録: **{self.cleared_floors}F**）")
        self.logs = logs[-8:]
        return False, self.logs

    def calc_rewards(self) -> tuple[int, int, int]:
        """(coins, food, xp) を返す。"""
        f = self.cleared_floors
        if f <= 0:
            return 50, 0, 1
        coins = f * 120 + (f // 5) * 350 + (f // 10) * 600
        food = min(15, 1 + f // 2)
        xp = min(20, 1 + f // 2)
        return coins, food, xp


def build_egg_hatch_traits(egg: PetEgg) -> tuple[str, bool, int]:
    """(nature, is_shiny, iv_bonus) を決定する。"""
    return (
        roll_nature(),
        roll_shiny(from_egg=True),
        roll_iv_bonus(from_egg=True, parent_a_iv=egg.parent_a_iv, parent_b_iv=egg.parent_b_iv),
    )
