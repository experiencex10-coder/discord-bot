import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CONFIG_FILE = DATA_DIR / "config.json"

_CACHE: dict[str, Any] | None = None
_LOCK = threading.Lock()


def _load_all() -> dict[str, Any]:
    global _CACHE
    with _LOCK:
        if _CACHE is not None:
            return copy.deepcopy(_CACHE)
        if not CONFIG_FILE.exists():
            _CACHE = {}
            return {}
        try:
            with CONFIG_FILE.open("r", encoding="utf-8-sig") as f:
                data = json.load(f)
                _CACHE = data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            _CACHE = {}
        return copy.deepcopy(_CACHE)


def _save_all(data: dict[str, Any]) -> None:
    global _CACHE
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_file = CONFIG_FILE.with_suffix(".json.tmp")
    with tmp_file.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_file, CONFIG_FILE)
    with _LOCK:
        _CACHE = copy.deepcopy(data)


def get_guild_config(guild_id: int) -> dict[str, Any]:
    data = _load_all()
    return data.get(str(guild_id), {})


def update_guild_config(guild_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    guild_conf.update(updates)
    data[key] = guild_conf
    _save_all(data)
    return guild_conf


def add_temp_room(guild_id: int, channel_id: int, owner_id: int, room_type: str) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    temp_rooms = guild_conf.get("temp_rooms", {})
    temp_rooms[str(channel_id)] = {
        "owner_id": owner_id,
        "type": room_type,
    }
    guild_conf["temp_rooms"] = temp_rooms
    data[key] = guild_conf
    _save_all(data)


def get_temp_room(guild_id: int, channel_id: int) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    temp_rooms = guild_conf.get("temp_rooms", {})
    return temp_rooms.get(str(channel_id))


def remove_temp_room(guild_id: int, channel_id: int) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    temp_rooms = guild_conf.get("temp_rooms", {})
    if str(channel_id) in temp_rooms:
        del temp_rooms[str(channel_id)]
        guild_conf["temp_rooms"] = temp_rooms
        data[key] = guild_conf
        _save_all(data)


def save_room_panel(
    guild_id: int,
    panel_id: str,
    category_id: int | None,
    allowed_role_ids: list[int],
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("room_panels", {})
    panels[panel_id] = {
        "category_id": category_id,
        "allowed_role_ids": allowed_role_ids,
    }
    guild_conf["room_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_room_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("room_panels", {})
    return panels.get(panel_id)


def save_register_panel(
    guild_id: int,
    panel_id: str,
    temp_role_id: int,
    profile_channel_id: int | None,
    gender_role_ids: dict[str, int | None],
    gender_channel_ids: dict[str, int | None] | None = None,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("register_panels", {})
    panels[panel_id] = {
        "temp_role_id": temp_role_id,
        "profile_channel_id": profile_channel_id,
        "gender_role_ids": gender_role_ids,
        "gender_channel_ids": gender_channel_ids or {},
    }
    guild_conf["register_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_register_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("register_panels", {})
    return panels.get(panel_id)


def save_profile_edit_panel(
    guild_id: int,
    panel_id: str,
    profile_channel_id: int | None,
    gender_role_ids: dict[str, int | None],
    gender_channel_ids: dict[str, int | None] | None = None,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("profile_edit_panels", {})
    panels[panel_id] = {
        "profile_channel_id": profile_channel_id,
        "gender_role_ids": gender_role_ids,
        "gender_channel_ids": gender_channel_ids or {},
    }
    guild_conf["profile_edit_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_profile_edit_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("profile_edit_panels", {})
    return panels.get(panel_id)


def save_multi_role_panel(
    guild_id: int,
    panel_id: str,
    role_ids: list[int],
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("multi_role_panels", {})
    panels[panel_id] = {"role_ids": role_ids}
    guild_conf["multi_role_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_multi_role_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("multi_role_panels", {})
    return panels.get(panel_id)


def save_rule_panel(
    guild_id: int,
    panel_id: str,
    agreed_role_id: int,
    next_channel_id: int | None,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("rule_panels", {})
    panels[panel_id] = {
        "agreed_role_id": agreed_role_id,
        "next_channel_id": next_channel_id,
    }
    guild_conf["rule_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_rule_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("rule_panels", {})
    return panels.get(panel_id)


def save_ticket_panel(
    guild_id: int,
    panel_id: str,
    staff_role_id: int,
    category_id: int | None,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("ticket_panels", {})
    panels[panel_id] = {
        "staff_role_id": staff_role_id,
        "category_id": category_id,
    }
    guild_conf["ticket_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_ticket_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("ticket_panels", {})
    return panels.get(panel_id)


def save_chat_recruit_panel(
    guild_id: int,
    panel_id: str,
    day_role_id: int,
    night_role_id: int,
    channel_id: int | None = None,
    message_id: int | None = None,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("chat_recruit_panels", {})
    panels[panel_id] = {
        "day_role_id": day_role_id,
        "night_role_id": night_role_id,
        "channel_id": channel_id,
        "message_id": message_id,
    }
    guild_conf["chat_recruit_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_chat_recruit_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("chat_recruit_panels", {})
    return panels.get(panel_id)


def list_chat_recruit_panels(guild_id: int) -> dict[str, dict[str, Any]]:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("chat_recruit_panels", {})
    return panels if isinstance(panels, dict) else {}


def remove_chat_recruit_panels(guild_id: int, panel_ids: list[str]) -> None:
    if not panel_ids:
        return
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("chat_recruit_panels", {})
    if not isinstance(panels, dict):
        return
    for panel_id in panel_ids:
        panels.pop(panel_id, None)
    guild_conf["chat_recruit_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def update_chat_recruit_panel_message(
    guild_id: int,
    panel_id: str,
    channel_id: int,
    message_id: int,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("chat_recruit_panels", {})
    panel = panels.get(panel_id)
    if not isinstance(panel, dict):
        return
    panel["channel_id"] = channel_id
    panel["message_id"] = message_id
    panels[panel_id] = panel
    guild_conf["chat_recruit_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def save_vc_pull(guild_id: int, text_channel_id: int, voice_channel_id: int) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    guild_conf["vc_pull"] = {
        "text_channel_id": text_channel_id,
        "voice_channel_id": voice_channel_id,
    }
    data[key] = guild_conf
    _save_all(data)


def get_vc_pull(guild_id: int) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    rule = guild_conf.get("vc_pull")
    return rule if isinstance(rule, dict) else None


def clear_vc_pull(guild_id: int) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    if "vc_pull" in guild_conf:
        del guild_conf["vc_pull"]
        data[key] = guild_conf
        _save_all(data)


def save_vc_profile_channels(guild_id: int, channel_ids: list[int]) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    guild_conf["vc_profile_channel_ids"] = channel_ids[:4]
    data[key] = guild_conf
    _save_all(data)


def get_vc_profile_channels(guild_id: int) -> list[int]:
    guild_conf = get_guild_config(guild_id)
    raw = guild_conf.get("vc_profile_channel_ids", [])
    if not isinstance(raw, list):
        return []
    channel_ids: list[int] = []
    for item in raw:
        try:
            channel_ids.append(int(item))
        except (TypeError, ValueError):
            continue
    return channel_ids[:4]


def save_pair_role(guild_id: int, role_id: int) -> None:
    update_guild_config(guild_id, {"pair_role_id": int(role_id)})


def get_pair_role_id(guild_id: int) -> int | None:
    raw = get_guild_config(guild_id).get("pair_role_id")
    try:
        return int(raw) if raw else None
    except (TypeError, ValueError):
        return None


def save_pair_log_channel(guild_id: int, channel_id: int | None) -> None:
    update_guild_config(guild_id, {"pair_log_channel_id": int(channel_id) if channel_id else None})


def get_pair_log_channel_id(guild_id: int) -> int | None:
    raw = get_guild_config(guild_id).get("pair_log_channel_id")
    try:
        return int(raw) if raw else None
    except (TypeError, ValueError):
        return None


def clear_vc_profile_channels(guild_id: int) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    if "vc_profile_channel_ids" in guild_conf:
        del guild_conf["vc_profile_channel_ids"]
        data[key] = guild_conf
        _save_all(data)


def add_ticket(
    guild_id: int,
    channel_id: int,
    user_id: int,
    staff_role_id: int,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    tickets = guild_conf.get("tickets", {})
    tickets[str(channel_id)] = {
        "user_id": user_id,
        "staff_role_id": staff_role_id,
    }
    guild_conf["tickets"] = tickets
    data[key] = guild_conf
    _save_all(data)


def get_ticket(guild_id: int, channel_id: int) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    tickets = guild_conf.get("tickets", {})
    return tickets.get(str(channel_id))


def find_user_ticket(guild_id: int, user_id: int) -> int | None:
    guild_conf = get_guild_config(guild_id)
    tickets = guild_conf.get("tickets", {})
    for ch_id, info in tickets.items():
        if info.get("user_id") == user_id:
            return int(ch_id)
    return None


def remove_ticket(guild_id: int, channel_id: int) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    tickets = guild_conf.get("tickets", {})
    if str(channel_id) in tickets:
        del tickets[str(channel_id)]
        guild_conf["tickets"] = tickets
        data[key] = guild_conf
        _save_all(data)


def save_recruit_post_panel(
    guild_id: int,
    panel_id: str,
    *,
    female_recruit_channel_id: int,
    male_recruit_channel_id: int,
    male_role_id: int | None = None,
    female_role_id: int | None = None,
    day_role_id: int | None = None,
    night_role_id: int | None = None,
    other_channel_id: int | None = None,
    log_channel_id: int | None = None,
) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    panels = guild_conf.get("recruit_post_panels", {})
    if not isinstance(panels, dict):
        panels = {}
    panels[panel_id] = {
        "female_recruit_channel_id": int(female_recruit_channel_id),
        "male_recruit_channel_id": int(male_recruit_channel_id),
        "male_role_id": int(male_role_id) if male_role_id else None,
        "female_role_id": int(female_role_id) if female_role_id else None,
        "day_role_id": int(day_role_id) if day_role_id else None,
        "night_role_id": int(night_role_id) if night_role_id else None,
        "other_channel_id": int(other_channel_id) if other_channel_id else None,
        "log_channel_id": int(log_channel_id) if log_channel_id else None,
    }
    guild_conf["recruit_post_panels"] = panels
    data[key] = guild_conf
    _save_all(data)


def get_recruit_post_panel(guild_id: int, panel_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    panels = guild_conf.get("recruit_post_panels", {})
    if not isinstance(panels, dict):
        return None
    panel = panels.get(panel_id)
    return panel if isinstance(panel, dict) else None


def save_recruit_post_entry(guild_id: int, post_id: str, entry: dict[str, Any]) -> None:
    data = _load_all()
    key = str(guild_id)
    guild_conf = data.get(key, {})
    posts = guild_conf.get("recruit_posts", {})
    if not isinstance(posts, dict):
        posts = {}
    posts[post_id] = entry
    guild_conf["recruit_posts"] = posts
    data[key] = guild_conf
    _save_all(data)


def get_recruit_post_entry(guild_id: int, post_id: str) -> dict[str, Any] | None:
    guild_conf = get_guild_config(guild_id)
    posts = guild_conf.get("recruit_posts", {})
    if not isinstance(posts, dict):
        return None
    entry = posts.get(post_id)
    return entry if isinstance(entry, dict) else None
