"""仮メンバー登録のプロフィールと、VCインチャへ出した投稿を保存する。"""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PROFILE_FILE = DATA_DIR / "member_profiles.json"

GENDER_LABELS: dict[str, str] = {
    "male": "男性",
    "female": "女性",
    "other": "その他・非公開",
}

_CACHE: dict[str, Any] | None = None
_LOCK = threading.Lock()


def _empty() -> dict[str, Any]:
    return {"profiles": {}, "posts": {}}


def _read_unlocked() -> dict[str, Any]:
    global _CACHE
    if _CACHE is not None:
        return copy.deepcopy(_CACHE)
    if not PROFILE_FILE.exists():
        _CACHE = _empty()
        return copy.deepcopy(_CACHE)
    try:
        with PROFILE_FILE.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        data = _empty()
    if not isinstance(data, dict):
        data = _empty()
    data.setdefault("profiles", {})
    data.setdefault("posts", {})
    _CACHE = data
    return copy.deepcopy(_CACHE)


def _write_unlocked(data: dict[str, Any]) -> None:
    global _CACHE
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_file = PROFILE_FILE.with_suffix(".json.tmp")
    with tmp_file.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_file, PROFILE_FILE)
    _CACHE = copy.deepcopy(data)


def _load_all() -> dict[str, Any]:
    with _LOCK:
        return _read_unlocked()


def _save_all(data: dict[str, Any]) -> None:
    with _LOCK:
        _write_unlocked(data)


def _update(mutator) -> Any:
    with _LOCK:
        data = _read_unlocked()
        result = mutator(data)
        _write_unlocked(data)
        return result


def save_member_profile(
    guild_id: int,
    user_id: int,
    *,
    nickname: str,
    gender_key: str,
    age: str,
    hobbies: str,
    active_time: str,
    bio: str,
) -> None:
    def mutate(data: dict[str, Any]) -> None:
        guild_profiles = data["profiles"].setdefault(str(guild_id), {})
        guild_profiles[str(user_id)] = {
            "nickname": nickname,
            "gender_key": gender_key,
            "age": age,
            "hobbies": hobbies,
            "active_time": active_time,
            "bio": bio,
        }

    _update(mutate)


def get_member_profile(guild_id: int, user_id: int) -> dict[str, Any] | None:
    data = _load_all()
    guild_profiles = data.get("profiles", {}).get(str(guild_id), {})
    profile = guild_profiles.get(str(user_id))
    return profile if isinstance(profile, dict) else None


def _post_key(channel_id: int, user_id: int) -> str:
    return f"{channel_id}:{user_id}"


def save_vc_profile_post(
    guild_id: int,
    channel_id: int,
    user_id: int,
    message_id: int,
) -> None:
    def mutate(data: dict[str, Any]) -> None:
        guild_posts = data["posts"].setdefault(str(guild_id), {})
        guild_posts[_post_key(channel_id, user_id)] = {
            "channel_id": channel_id,
            "user_id": user_id,
            "message_id": message_id,
        }

    _update(mutate)


def get_vc_profile_post(
    guild_id: int,
    channel_id: int,
    user_id: int,
) -> dict[str, Any] | None:
    data = _load_all()
    guild_posts = data.get("posts", {}).get(str(guild_id), {})
    post = guild_posts.get(_post_key(channel_id, user_id))
    return post if isinstance(post, dict) else None


def pop_vc_profile_post(
    guild_id: int,
    channel_id: int,
    user_id: int,
) -> dict[str, Any] | None:
    def mutate(data: dict[str, Any]) -> dict[str, Any] | None:
        guild_posts = data.get("posts", {}).get(str(guild_id), {})
        post = guild_posts.pop(_post_key(channel_id, user_id), None)
        data.setdefault("posts", {})[str(guild_id)] = guild_posts
        return post if isinstance(post, dict) else None

    return _update(mutate)


def list_vc_profile_posts(guild_id: int) -> list[dict[str, Any]]:
    data = _load_all()
    guild_posts = data.get("posts", {}).get(str(guild_id), {})
    if not isinstance(guild_posts, dict):
        return []
    return [post for post in guild_posts.values() if isinstance(post, dict)]


def clear_vc_profile_posts_for_channel(guild_id: int, channel_id: int) -> None:
    def mutate(data: dict[str, Any]) -> None:
        guild_posts = data.get("posts", {}).get(str(guild_id), {})
        if not isinstance(guild_posts, dict):
            return
        kept = {
            key: post
            for key, post in guild_posts.items()
            if not (isinstance(post, dict) and int(post.get("channel_id") or 0) == channel_id)
        }
        data.setdefault("posts", {})[str(guild_id)] = kept

    _update(mutate)
