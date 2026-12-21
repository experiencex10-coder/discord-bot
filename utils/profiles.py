"""メンバーの登録プロフィールを UTF-8 JSON で保存・参照する。"""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PROFILES_FILE = DATA_DIR / "profiles.json"

_CACHE: dict[str, Any] | None = None
_LOCK = threading.Lock()


def _load_all() -> dict[str, Any]:
    global _CACHE
    with _LOCK:
        if _CACHE is not None:
            return copy.deepcopy(_CACHE)
        if not PROFILES_FILE.exists():
            _CACHE = {}
            return {}
        try:
            with PROFILES_FILE.open("r", encoding="utf-8-sig") as f:
                data = json.load(f)
                _CACHE = data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            _CACHE = {}
        return copy.deepcopy(_CACHE)


def _save_all(data: dict[str, Any]) -> None:
    global _CACHE
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_file = PROFILES_FILE.with_suffix(".json.tmp")
    with tmp_file.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_file, PROFILES_FILE)
    with _LOCK:
        _CACHE = copy.deepcopy(data)


def save_member_profile(
    guild_id: int,
    user_id: int,
    *,
    nickname: str,
    gender_key: str,
    age: str = "",
    hobbies: str = "",
    active_time: str = "",
    bio: str = "",
    jump_url: str = "",
) -> None:
    data = _load_all()
    g_key = str(guild_id)
    guild_bucket = data.get(g_key, {})
    if not isinstance(guild_bucket, dict):
        guild_bucket = {}
    guild_bucket[str(user_id)] = {
        "nickname": nickname,
        "gender_key": gender_key,
        "age": age,
        "hobbies": hobbies,
        "active_time": active_time,
        "bio": bio,
        "jump_url": jump_url,
    }
    data[g_key] = guild_bucket
    _save_all(data)


def get_member_profile(guild_id: int, user_id: int) -> dict[str, Any] | None:
    data = _load_all()
    guild_bucket = data.get(str(guild_id))
    if not isinstance(guild_bucket, dict):
        return None
    profile = guild_bucket.get(str(user_id))
    return profile if isinstance(profile, dict) else None
