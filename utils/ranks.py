"""チャット / VC ランクの経験値カーブと保存。

レベルが上がるほど次のレベルに必要な経験値が増える。最大レベルは100。
レベル n → n+1 に必要なXP: 5*n^2 + 50*n + 100

経験値は SQLite に即時コミットする。Botが落ちても、確定済みの記録は残る。
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RANKS_DB = DATA_DIR / "ranks.db"
RANKS_JSON = DATA_DIR / "ranks.json"

MAX_LEVEL = 100
CHAT_XP_MIN = 15
CHAT_XP_MAX = 25
CHAT_COOLDOWN_SEC = 60
VC_XP_PER_MINUTE = 10
MIN_MESSAGE_CHARS = 2
MIN_VC_HUMANS = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    chat_xp INTEGER NOT NULL DEFAULT 0,
    vc_xp INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS settings (
    guild_id INTEGER PRIMARY KEY,
    announce_channel_id INTEGER
);
"""


def xp_to_next(level: int) -> int:
    """現在レベルから次のレベルに上がるために必要なXP。"""
    if level < 0:
        level = 0
    if level >= MAX_LEVEL:
        return 0
    return 5 * level * level + 50 * level + 100


def total_xp_for_level(level: int) -> int:
    """そのレベルに到達するまでの累計XP。"""
    if level <= 0:
        return 0
    if level > MAX_LEVEL:
        level = MAX_LEVEL
    n = level
    return (5 * n * (n - 1) * (2 * n - 1)) // 6 + 25 * n * (n - 1) + 100 * n


def level_from_xp(xp: int) -> int:
    if xp <= 0:
        return 0
    level = 0
    while level < MAX_LEVEL and xp >= total_xp_for_level(level + 1):
        level += 1
    return level


def progress_in_level(xp: int) -> tuple[int, int, int]:
    """(現在レベル, このレベル内のXP, 次レベルまでの必要XP) を返す。"""
    level = level_from_xp(xp)
    if level >= MAX_LEVEL:
        return MAX_LEVEL, 0, 0
    into = max(0, xp - total_xp_for_level(level))
    return level, into, xp_to_next(level)


def letter_rank(level: int) -> str:
    """レベルに応じた文字ランク。"""
    if level >= 100:
        return "EX"
    if level >= 90:
        return "SSS"
    if level >= 75:
        return "SS"
    if level >= 60:
        return "S"
    if level >= 45:
        return "A"
    if level >= 30:
        return "B"
    if level >= 20:
        return "C"
    if level >= 10:
        return "D"
    if level >= 1:
        return "E"
    return "F"


def total_level(chat_level: int, vc_level: int) -> int:
    """チャットとVCの平均レベル。"""
    if chat_level <= 0 and vc_level <= 0:
        return 0
    return min(MAX_LEVEL, (chat_level + vc_level + 1) // 2)


@dataclass(frozen=True)
class UserStats:
    chat_xp: int
    vc_xp: int
    message_count: int
    vc_minutes: int


def apply_xp(old_xp: int, amount: int) -> tuple[int, int, int]:
    """XP加算後の (新しい累計XP, 加算前レベル, 加算後レベル)。100で止まる。"""
    cap = total_xp_for_level(MAX_LEVEL)
    old_xp = max(0, min(int(old_xp), cap))
    old_level = level_from_xp(old_xp)
    if amount <= 0 or old_xp >= cap:
        return old_xp, old_level, old_level
    new_xp = min(cap, old_xp + int(amount))
    return new_xp, old_level, level_from_xp(new_xp)


class RankStore:
    """経験値を SQLite に保存する。書き込みは毎回コミットする。"""

    def __init__(self, path: Path = RANKS_DB) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()
        self._ensure_columns()
        self._import_json_if_needed()
        self._backfill_counts()

    def _ensure_columns(self) -> None:
        cols = {row[1] for row in self._conn.execute("PRAGMA table_info(users)")}
        if "message_count" not in cols:
            self._conn.execute(
                "ALTER TABLE users ADD COLUMN message_count INTEGER NOT NULL DEFAULT 0"
            )
        if "vc_minutes" not in cols:
            self._conn.execute(
                "ALTER TABLE users ADD COLUMN vc_minutes INTEGER NOT NULL DEFAULT 0"
            )
        self._conn.commit()

    def _backfill_counts(self) -> None:
        # 以前の経験値しか無い記録は、カード表示用に概算を入れる。
        self._conn.execute(
            """
            UPDATE users
            SET message_count = CAST((chat_xp + 19) / 20 AS INTEGER)
            WHERE message_count = 0 AND chat_xp > 0
            """
        )
        self._conn.execute(
            """
            UPDATE users
            SET vc_minutes = vc_xp / ?
            WHERE vc_minutes = 0 AND vc_xp > 0
            """,
            (VC_XP_PER_MINUTE,),
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _profile_row(self, guild_id: int, user_id: int) -> UserStats:
        row = self._conn.execute(
            """
            SELECT chat_xp, vc_xp, message_count, vc_minutes
            FROM users
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        ).fetchone()
        if row is None:
            return UserStats(0, 0, 0, 0)
        return UserStats(int(row[0]), int(row[1]), int(row[2]), int(row[3]))

    def _write_xp(
        self,
        guild_id: int,
        user_id: int,
        chat_xp: int,
        vc_xp: int,
        message_count: int = 0,
        vc_minutes: int = 0,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO users (guild_id, user_id, chat_xp, vc_xp, message_count, vc_minutes)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
                chat_xp = excluded.chat_xp,
                vc_xp = excluded.vc_xp,
                message_count = excluded.message_count,
                vc_minutes = excluded.vc_minutes
            """,
            (guild_id, user_id, chat_xp, vc_xp, message_count, vc_minutes),
        )

    def _add(self, guild_id: int, user_id: int, kind: str, amount: int) -> tuple[int, int, int]:
        stats = self._profile_row(guild_id, user_id)
        chat_xp, vc_xp = stats.chat_xp, stats.vc_xp
        messages, minutes = stats.message_count, stats.vc_minutes
        if kind == "chat":
            chat_xp, old_level, new_level = apply_xp(chat_xp, amount)
            if amount > 0:
                messages += 1
            stored = chat_xp
        else:
            vc_xp, old_level, new_level = apply_xp(vc_xp, amount)
            if amount > 0:
                minutes += 1
            stored = vc_xp
        if chat_xp or vc_xp or messages or minutes:
            self._write_xp(guild_id, user_id, chat_xp, vc_xp, messages, minutes)
        return stored, old_level, new_level

    def add_xp(self, guild_id: int, user_id: int, kind: str, amount: int) -> tuple[int, int, int]:
        with self._lock:
            try:
                result = self._add(guild_id, user_id, kind, amount)
                self._conn.commit()
                return result
            except Exception:
                self._conn.rollback()
                raise

    def add_vc_batch(
        self, entries: list[tuple[int, int]]
    ) -> list[tuple[int, int, int]]:
        """(guild_id, user_id) にVCの1分分をまとめて加算し、上がった人だけ返す。"""
        leveled: list[tuple[int, int, int]] = []
        with self._lock:
            try:
                for guild_id, user_id in entries:
                    _xp, old_level, new_level = self._add(
                        guild_id, user_id, "vc", VC_XP_PER_MINUTE
                    )
                    if new_level > old_level:
                        leveled.append((guild_id, user_id, new_level))
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return leveled

    def get_xp(self, guild_id: int, user_id: int) -> tuple[int, int]:
        stats = self.get_profile(guild_id, user_id)
        return stats.chat_xp, stats.vc_xp

    def get_profile(self, guild_id: int, user_id: int) -> UserStats:
        with self._lock:
            return self._profile_row(guild_id, user_id)

    def top(self, guild_id: int, kind: str, limit: int = 10) -> list[tuple[int, int]]:
        column = "chat_xp" if kind == "chat" else "vc_xp"
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT user_id, {column}
                FROM users
                WHERE guild_id = ? AND {column} > 0
                ORDER BY {column} DESC, user_id ASC
                LIMIT ?
                """,
                (guild_id, limit),
            ).fetchall()
        return [(int(user_id), int(xp)) for user_id, xp in rows]

    def get_announce_channel_id(self, guild_id: int) -> int | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT announce_channel_id FROM settings WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
        if row is None or row[0] is None:
            return None
        return int(row[0])

    def set_announce_channel_id(self, guild_id: int, channel_id: int | None) -> None:
        with self._lock:
            try:
                self._conn.execute(
                    """
                    INSERT INTO settings (guild_id, announce_channel_id)
                    VALUES (?, ?)
                    ON CONFLICT(guild_id) DO UPDATE SET
                        announce_channel_id = excluded.announce_channel_id
                    """,
                    (guild_id, channel_id),
                )
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def _import_json_if_needed(self) -> None:
        if not RANKS_JSON.exists():
            return
        existing = self._conn.execute("SELECT COUNT(*) FROM users").fetchone()
        if existing and int(existing[0]) > 0:
            return
        try:
            with RANKS_JSON.open("r", encoding="utf-8-sig") as f:
                data: Any = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            logger.exception("ranks.json を読み込めなかったため、移行をスキップしました")
            return
        if not isinstance(data, dict):
            return

        guilds = data.get("guilds", {})
        if not isinstance(guilds, dict):
            return
        cap = total_xp_for_level(MAX_LEVEL)
        for guild_key, bucket in guilds.items():
            if not isinstance(bucket, dict):
                continue
            try:
                guild_id = int(guild_key)
            except (TypeError, ValueError):
                continue
            announce = bucket.get("announce_channel_id")
            if announce:
                self._conn.execute(
                    """
                    INSERT INTO settings (guild_id, announce_channel_id)
                    VALUES (?, ?)
                    ON CONFLICT(guild_id) DO UPDATE SET
                        announce_channel_id = excluded.announce_channel_id
                    """,
                    (guild_id, int(announce)),
                )
            users = bucket.get("users", {})
            if not isinstance(users, dict):
                continue
            for user_key, info in users.items():
                if not isinstance(info, dict):
                    continue
                try:
                    user_id = int(user_key)
                except (TypeError, ValueError):
                    continue
                chat_xp = min(cap, max(0, int(info.get("chat_xp", 0) or 0)))
                vc_xp = min(cap, max(0, int(info.get("vc_xp", 0) or 0)))
                if chat_xp or vc_xp:
                    self._write_xp(guild_id, user_id, chat_xp, vc_xp)
        self._conn.commit()
        imported = RANKS_JSON.with_name("ranks.json.imported")
        try:
            RANKS_JSON.replace(imported)
        except OSError:
            logger.warning("移行後の ranks.json を退避できませんでした")
        logger.info("ranks.json の記録を ranks.db に移行しました")
