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

MAX_LEVEL = 50
NAME_MAX = 16
STAT_MAX = 100.0

SPECIES: dict[str, dict[str, str]] = {
    "slime": {"name": "スライム", "emoji": "🟢", "flavor": "ぷにぷにと寄り添う旅の相棒"},
    "fox": {"name": "キツネ", "emoji": "🦊", "flavor": "森の匂いを知っている賢い相棒"},
    "owl": {"name": "フクロウ", "emoji": "🦉", "flavor": "夜道を静かに見守る知恵者"},
    "dragon": {"name": "子ドラゴン", "emoji": "🐉", "flavor": "まだ小さな炎の守り手"},
    "rabbit": {"name": "ウサギ", "emoji": "🐰", "flavor": "草原を跳ねるやさしい相棒"},
    "cat": {"name": "ネコ", "emoji": "🐱", "flavor": "気ままについてくる冒険の連れ"},
}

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
    "feed": "ごはん",
    "play": "あそぶ",
    "rest": "やすむ",
    "clean": "お手入れ",
}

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
    PRIMARY KEY (guild_id, user_id)
);
"""


def clamp(value: float) -> float:
    return max(0.0, min(STAT_MAX, float(value)))


def xp_to_next(level: int) -> int:
    if level >= MAX_LEVEL:
        return 0
    return 30 + max(1, level) * 12


def level_progress(xp: int) -> tuple[int, int, int]:
    """(レベル, このレベル内のXP, 次までの必要XP)。開始は Lv.1。"""
    remaining = max(0, int(xp))
    level = 1
    while level < MAX_LEVEL:
        need = xp_to_next(level)
        if remaining < need:
            return level, remaining, need
        remaining -= need
        level += 1
    return MAX_LEVEL, 0, 0


def growth_stage(level: int) -> str:
    if level >= 50:
        return "でんせつ"
    if level >= 30:
        return "ベテラン"
    if level >= 15:
        return "おとな"
    if level >= 5:
        return "わかもの"
    return "こども"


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

    @property
    def level(self) -> int:
        return level_progress(self.xp)[0]

    @property
    def species_info(self) -> dict[str, str]:
        return SPECIES.get(self.species, SPECIES["slime"])


@dataclass(frozen=True)
class CareResult:
    ok: bool
    message: str
    pet: Pet | None
    leveled_from: int = 0
    leveled_to: int = 0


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
            f"{ACTION_LABELS[action]}は、あと {wait} 待つ必要があります。",
            pet,
        )

    if action == "play" and pet.energy < 20:
        return CareResult(False, f"{pet.name} はつかれていて、いまは遊べません。先に休ませてあげてください。", pet)
    if action == "play" and pet.hunger < 10:
        return CareResult(False, f"{pet.name} はおなかがすいていて、いまは遊べません。先にごはんをあげてください。", pet)

    old_level = pet.level
    hunger, happiness, energy, cleanliness = pet.hunger, pet.happiness, pet.energy, pet.cleanliness
    gained = 0
    flavor = ""

    if action == "feed":
        hunger = clamp(hunger + 40)
        happiness = clamp(happiness + 4)
        cleanliness = clamp(cleanliness - 3)
        gained = 10
        flavor = f"{pet.name} はごはんをぺろりと平らげました。"
        pet = replace(pet, last_feed=now)
    elif action == "play":
        happiness = clamp(happiness + 35)
        energy = clamp(energy - 20)
        hunger = clamp(hunger - 10)
        cleanliness = clamp(cleanliness - 8)
        gained = 14
        flavor = f"{pet.name} は楽しそうに遊びました。"
        pet = replace(pet, last_play=now)
    elif action == "rest":
        energy = clamp(energy + 45)
        hunger = clamp(hunger - 5)
        gained = 8
        flavor = f"{pet.name} はゆっくり休みました。"
        pet = replace(pet, last_rest=now)
    else:
        cleanliness = clamp(cleanliness + 45)
        happiness = clamp(happiness + 6)
        gained = 10
        flavor = f"{pet.name} はきれいになりました。"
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
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _row_to_pet(self, row: sqlite3.Row | tuple) -> Pet:
        return Pet(
            guild_id=int(row[0]),
            user_id=int(row[1]),
            name=str(row[2]),
            species=str(row[3]),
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
        )

    def _fetch(self, guild_id: int, user_id: int) -> Pet | None:
        row = self._conn.execute(
            """
            SELECT guild_id, user_id, name, species, hunger, happiness, energy, cleanliness,
                   xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean
            FROM pets
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_pet(row)

    def _write(self, pet: Pet) -> None:
        self._conn.execute(
            """
            INSERT INTO pets (
                guild_id, user_id, name, species, hunger, happiness, energy, cleanliness,
                xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                last_clean = excluded.last_clean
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
            ),
        )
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

    def adopt(self, guild_id: int, user_id: int, name: str, species: str) -> Pet | None:
        if species not in SPECIES:
            return None
        cleaned = normalize_name(name)
        if cleaned is None:
            return None
        now = time.time()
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
        )
        with self._lock:
            if self._fetch(guild_id, user_id) is not None:
                return None
            self._write(pet)
        return pet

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

    def release(self, guild_id: int, user_id: int) -> Pet | None:
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return None
            self._conn.execute(
                "DELETE FROM pets WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            )
            self._conn.commit()
            return pet

    def care(self, guild_id: int, user_id: int, action: str) -> CareResult:
        with self._lock:
            pet = self._fetch(guild_id, user_id)
            if pet is None:
                return CareResult(False, "まだペットがいません。`/pet adopt` で迎えてください。", None)
            result = apply_care(pet, action)
            if result.pet is not None:
                self._write(result.pet)
            return result
