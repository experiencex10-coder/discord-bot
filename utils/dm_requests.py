"""DM申請の保存。Botが落ちても、未処理の申請は残る。"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "dm_requests.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    from_id INTEGER NOT NULL,
    to_id INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    channel_id INTEGER
);
"""


@dataclass(frozen=True)
class DmRequest:
    id: int
    guild_id: int
    from_id: int
    to_id: int
    note: str
    status: str
    channel_id: int | None


class DmRequestStore:
    def __init__(self, path: Path = DB_PATH) -> None:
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

    def _row(self, row: sqlite3.Row | tuple | None) -> DmRequest | None:
        if row is None:
            return None
        channel_id = row[6]
        return DmRequest(
            id=int(row[0]),
            guild_id=int(row[1]),
            from_id=int(row[2]),
            to_id=int(row[3]),
            note=str(row[4] or ""),
            status=str(row[5]),
            channel_id=int(channel_id) if channel_id is not None else None,
        )

    def create(self, guild_id: int, from_id: int, to_id: int, note: str) -> DmRequest:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO requests (guild_id, from_id, to_id, note, status)
                VALUES (?, ?, ?, ?, 'pending')
                """,
                (guild_id, from_id, to_id, note),
            )
            self._conn.commit()
            request_id = int(cur.lastrowid)
        found = self.get(request_id)
        assert found is not None
        return found

    def get(self, request_id: int) -> DmRequest | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, guild_id, from_id, to_id, note, status, channel_id
                FROM requests WHERE id = ?
                """,
                (request_id,),
            ).fetchone()
        return self._row(row)

    def find_pending(self, guild_id: int, from_id: int, to_id: int) -> DmRequest | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, guild_id, from_id, to_id, note, status, channel_id
                FROM requests
                WHERE guild_id = ? AND from_id = ? AND to_id = ? AND status = 'pending'
                ORDER BY id DESC LIMIT 1
                """,
                (guild_id, from_id, to_id),
            ).fetchone()
        return self._row(row)

    def find_by_channel(self, channel_id: int) -> DmRequest | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, guild_id, from_id, to_id, note, status, channel_id
                FROM requests WHERE channel_id = ? AND status = 'approved'
                """,
                (channel_id,),
            ).fetchone()
        return self._row(row)

    def set_status(self, request_id: int, status: str, channel_id: int | None = None) -> None:
        with self._lock:
            if channel_id is None:
                self._conn.execute(
                    "UPDATE requests SET status = ? WHERE id = ?",
                    (status, request_id),
                )
            else:
                self._conn.execute(
                    "UPDATE requests SET status = ?, channel_id = ? WHERE id = ?",
                    (status, channel_id, request_id),
                )
            self._conn.commit()
