"""ペア申請と成立したペアを保存する。"""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PAIR_FILE = DATA_DIR / "pairs.json"

_CACHE: dict[str, Any] | None = None
_LOCK = threading.Lock()


def _empty() -> dict[str, Any]:
    return {"next_request_id": 1, "guilds": {}}


def _read_unlocked() -> dict[str, Any]:
    global _CACHE
    if _CACHE is not None:
        return copy.deepcopy(_CACHE)
    if not PAIR_FILE.exists():
        _CACHE = _empty()
        return copy.deepcopy(_CACHE)
    try:
        with PAIR_FILE.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        data = _empty()
    if not isinstance(data, dict):
        data = _empty()
    data.setdefault("next_request_id", 1)
    data.setdefault("guilds", {})
    _CACHE = data
    return copy.deepcopy(_CACHE)


def _write_unlocked(data: dict[str, Any]) -> None:
    global _CACHE
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PAIR_FILE.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, PAIR_FILE)
    _CACHE = copy.deepcopy(data)


def _guild(data: dict[str, Any], guild_id: int) -> dict[str, Any]:
    guilds = data.setdefault("guilds", {})
    guild = guilds.setdefault(str(guild_id), {})
    guild.setdefault("pairs", {})
    guild.setdefault("requests", {})
    return guild


def get_partner(guild_id: int, user_id: int) -> int | None:
    with _LOCK:
        data = _read_unlocked()
        partner = _guild(data, guild_id)["pairs"].get(str(user_id))
    if partner is None:
        return None
    return int(partner)


def create_request(guild_id: int, from_id: int, to_id: int) -> int:
    with _LOCK:
        data = _read_unlocked()
        guild = _guild(data, guild_id)
        request_id = int(data.get("next_request_id", 1))
        data["next_request_id"] = request_id + 1
        guild["requests"][str(request_id)] = {
            "from_id": from_id,
            "to_id": to_id,
            "status": "pending",
        }
        _write_unlocked(data)
        return request_id


def get_request(guild_id: int, request_id: int) -> dict[str, Any] | None:
    with _LOCK:
        data = _read_unlocked()
        raw = _guild(data, guild_id)["requests"].get(str(request_id))
    if not isinstance(raw, dict):
        return None
    return {
        "id": request_id,
        "guild_id": guild_id,
        "from_id": int(raw["from_id"]),
        "to_id": int(raw["to_id"]),
        "status": str(raw.get("status") or ""),
    }


def find_pending(guild_id: int, from_id: int, to_id: int) -> int | None:
    with _LOCK:
        data = _read_unlocked()
        requests = _guild(data, guild_id)["requests"]
        for request_id, raw in requests.items():
            if not isinstance(raw, dict) or raw.get("status") != "pending":
                continue
            if int(raw.get("from_id", 0)) == from_id and int(raw.get("to_id", 0)) == to_id:
                return int(request_id)
    return None


def set_request_status(guild_id: int, request_id: int, status: str) -> None:
    with _LOCK:
        data = _read_unlocked()
        raw = _guild(data, guild_id)["requests"].get(str(request_id))
        if isinstance(raw, dict):
            raw["status"] = status
            _write_unlocked(data)


def save_pair(guild_id: int, user_a: int, user_b: int) -> None:
    with _LOCK:
        data = _read_unlocked()
        pairs = _guild(data, guild_id)["pairs"]
        pairs[str(user_a)] = user_b
        pairs[str(user_b)] = user_a
        _write_unlocked(data)


def clear_pair(guild_id: int, user_id: int) -> int | None:
    with _LOCK:
        data = _read_unlocked()
        pairs = _guild(data, guild_id)["pairs"]
        partner = pairs.pop(str(user_id), None)
        if partner is not None:
            pairs.pop(str(partner), None)
            _write_unlocked(data)
            return int(partner)
    return None
