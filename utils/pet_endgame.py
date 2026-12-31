"""無限バトルタワー・サーバートーナメント大会・タマゴ＆配合（ブリーディング）エンジン＆DB。"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from utils.pet_adventure import CombatStats, _calc_damage, compute_combat_stats
from utils.pet_elements import ELEMENT_KEYS, element_effectiveness_tag, element_label, element_multiplier
from utils.pet_traits import roll_iv_bonus, roll_nature, roll_shiny
from utils.pets import DATA_DIR, Pet

ENDGAME_DB = DATA_DIR / "pet_endgame.db"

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
"""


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
