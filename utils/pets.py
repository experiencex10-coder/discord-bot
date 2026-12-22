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
VC_SECONDS_PER_FOOD = 30 * 60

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
    food INTEGER NOT NULL DEFAULT 5,
    vc_seconds REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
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

    @property
    def level(self) -> int:
        return level_progress(self.xp)[0]

    @property
    def species_info(self) -> dict[str, str]:
        return SPECIES.get(self.species) or LEGACY_SPECIES.get(self.species) or SPECIES["dog"]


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
        energy = clamp(energy - 8)
        hunger = clamp(hunger - 4)
        gained = 0
        flavor = f"{pet.name} を愛でました。うれしそうです。"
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
            food=int(row[15]) if len(row) > 15 else FOOD_START,
            vc_seconds=float(row[16]) if len(row) > 16 else 0.0,
        )

    def _fetch(self, guild_id: int, user_id: int) -> Pet | None:
        row = self._conn.execute(
            """
            SELECT guild_id, user_id, name, species, hunger, happiness, energy, cleanliness,
                   xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                   food, vc_seconds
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
                xp, created_at, updated_at, last_feed, last_play, last_rest, last_clean,
                food, vc_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                vc_seconds = excluded.vc_seconds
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
            food=FOOD_START,
            vc_seconds=0.0,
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
                       food, vc_seconds
                FROM pets
                """
            ).fetchall()
        return [self._row_to_pet(row) for row in rows]
