"""ルール違反メンバーへの注意・警告履歴＆ログチャンネル設定の永続化ストア。"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
WARNINGS_DB = DATA_DIR / "warnings.db"

WARN_LEVELS: dict[str, dict[str, object]] = {
    "caution": {
        "name": "注意",
        "emoji": "🟡",
        "color": 0xF1C40F,
        "dm_title": "🟡 サーバー運営からのご注意",
        "dm_footer": "引き続き気持ちよく交流できるよう、サーバーのルールをご確認ください。",
    },
    "warning": {
        "name": "警告",
        "emoji": "🔴",
        "color": 0xE74C3C,
        "dm_title": "🔴 サーバー運営からの正式な警告",
        "dm_footer": "ルール違反が繰り返される場合、運営の判断により利用制限等の措置を行う場合があります。",
    },
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    level TEXT NOT NULL DEFAULT 'warning',
    reason TEXT NOT NULL,
    created_at REAL NOT NULL,
    dm_sent INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_warnings_guild_user ON warnings (guild_id, user_id, active);
CREATE TABLE IF NOT EXISTS warning_settings (
    guild_id INTEGER PRIMARY KEY,
    log_channel_id INTEGER
);
"""


@dataclass(frozen=True)
class WarningCase:
    id: int
    guild_id: int
    user_id: int
    moderator_id: int
    level: str
    reason: str
    created_at: float
    dm_sent: bool
    active: bool


class WarningStore:
    def __init__(self, path: Path = WARNINGS_DB) -> None:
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

    def set_log_channel(self, guild_id: int, channel_id: int | None) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO warning_settings (guild_id, log_channel_id) VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET log_channel_id = excluded.log_channel_id
                """,
                (guild_id, channel_id),
            )
            self._conn.commit()

    def get_log_channel(self, guild_id: int) -> int | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT log_channel_id FROM warning_settings WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
        return int(row[0]) if (row and row[0] is not None) else None

    def add_case(
        self,
        guild_id: int,
        user_id: int,
        moderator_id: int,
        level: str,
        reason: str,
        *,
        dm_sent: bool = False,
    ) -> WarningCase:
        lvl = level if level in WARN_LEVELS else "warning"
        now = time.time()
        clean_reason = reason.strip()[:500]
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO warnings (guild_id, user_id, moderator_id, level, reason, created_at, dm_sent, active)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (guild_id, user_id, moderator_id, lvl, clean_reason, now, 1 if dm_sent else 0),
            )
            self._conn.commit()
            cid = int(cur.lastrowid)
        return WarningCase(cid, guild_id, user_id, moderator_id, lvl, clean_reason, now, dm_sent, True)

    def get_counts(self, guild_id: int, user_id: int) -> tuple[int, int]:
        """有効な (注意回数, 警告回数) を返す。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT level, COUNT(*) FROM warnings WHERE guild_id = ? AND user_id = ? AND active = 1 GROUP BY level",
                (guild_id, user_id),
            ).fetchall()
        counts = {str(lvl): int(cnt) for lvl, cnt in rows}
        return counts.get("caution", 0), counts.get("warning", 0)

    def list_history(self, guild_id: int, user_id: int, *, include_inactive: bool = False, limit: int = 20) -> list[WarningCase]:
        cond = "" if include_inactive else "AND active = 1"
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT id, guild_id, user_id, moderator_id, level, reason, created_at, dm_sent, active
                FROM warnings
                WHERE guild_id = ? AND user_id = ? {cond}
                ORDER BY id DESC LIMIT ?
                """,
                (guild_id, user_id, limit),
            ).fetchall()
        return [
            WarningCase(int(r[0]), int(r[1]), int(r[2]), int(r[3]), str(r[4]), str(r[5]), float(r[6]), bool(r[7]), bool(r[8]))
            for r in rows
        ]

    def deactivate_case(self, guild_id: int, case_id: int) -> WarningCase | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, guild_id, user_id, moderator_id, level, reason, created_at, dm_sent, active
                FROM warnings WHERE guild_id = ? AND id = ? AND active = 1
                """,
                (guild_id, case_id),
            ).fetchone()
            if row is None:
                return None
            self._conn.execute("UPDATE warnings SET active = 0 WHERE id = ?", (case_id,))
            self._conn.commit()
        return WarningCase(int(row[0]), int(row[1]), int(row[2]), int(row[3]), str(row[4]), str(row[5]), float(row[6]), bool(row[7]), False)

    def clear_user(self, guild_id: int, user_id: int) -> int:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE warnings SET active = 0 WHERE guild_id = ? AND user_id = ? AND active = 1",
                (guild_id, user_id),
            )
            self._conn.commit()
            return int(cur.rowcount)

    def list_flagged_users(self, guild_id: int, limit: int = 20) -> list[tuple[int, int, int]]:
        """(user_id, caution_count, warning_count) を警告回数降順で返す。"""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    user_id,
                    SUM(CASE WHEN level = 'caution' THEN 1 ELSE 0 END) AS c_cnt,
                    SUM(CASE WHEN level = 'warning' THEN 1 ELSE 0 END) AS w_cnt
                FROM warnings
                WHERE guild_id = ? AND active = 1
                GROUP BY user_id
                ORDER BY w_cnt DESC, c_cnt DESC
                LIMIT ?
                """,
                (guild_id, limit),
            ).fetchall()
        return [(int(u), int(c), int(w)) for u, c, w in rows]
