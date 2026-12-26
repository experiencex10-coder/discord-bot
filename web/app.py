"""マイルームホームページのサーバー。Botと同じ SQLite を使う。"""

from __future__ import annotations

import os
import secrets
from functools import wraps
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode

import requests
from flask import Flask, jsonify, redirect, request, send_file, send_from_directory, session, url_for

from utils.homepage import homepage_url, read_enter_token
from utils.myroom import (
    CATEGORIES,
    COINS_PER_MINUTE,
    FLOORS,
    GACHA_COST,
    GACHA_COST_10,
    GACHA_RATES,
    ITEMS,
    LAYOUTS,
    NAME_MAX,
    THEME_LOOKS,
    THEMES,
    VISIBILITY,
    WALLPAPERS,
    RoomStore,
    can_use_floor,
    can_use_wallpaper,
    shop_items,
    slot_limit,
)
from utils.pairs import get_partner
from utils.pet_image import render_pet_image
from utils.pets import ACCESSORIES, ACCESSORY_SLOTS, SPECIAL_SPECIES, SPECIES, PetStore, evolution_stage, growth_stage

ROOT = Path(__file__).resolve().parent.parent
PET_DIR = ROOT / "assets" / "pets"
DISCORD_API = "https://discord.com/api/v10"


def _guild_id() -> int:
    raw = os.getenv("GUILD_ID", "").strip()
    return int(raw) if raw.isdigit() else 0


def _homepage_url() -> str:
    return homepage_url()


def _preview_enabled() -> bool:
    return os.getenv("HOMEPAGE_PREVIEW", "").strip() == "1"


def _client_id() -> str:
    configured = os.getenv("DISCORD_CLIENT_ID", "").strip()
    if configured:
        return configured
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        return ""
    try:
        response = requests.get(
            f"{DISCORD_API}/oauth2/applications/@me",
            headers={"Authorization": f"Bot {token}"},
            timeout=10,
        )
        if response.ok:
            return str(response.json().get("id") or "")
    except requests.RequestException:
        return ""
    return ""


def create_app() -> Flask:
    app = Flask(
        __name__,
        template_folder=str(Path(__file__).resolve().parent / "templates"),
        static_folder=str(Path(__file__).resolve().parent / "static"),
    )
    app.secret_key = os.getenv("HOMEPAGE_SECRET", "").strip() or secrets.token_hex(16)
    store = RoomStore()
    pets = PetStore()

    def current_user() -> dict | None:
        user = session.get("user")
        return user if isinstance(user, dict) and user.get("id") else None

    def login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if current_user() is None:
                return jsonify({"ok": False, "error": "ログインしてください。"}), 401
            return fn(*args, **kwargs)

        return wrapper

    def ensure_user_room(user: dict):
        guild_id = _guild_id()
        user_id = int(user["id"])
        name = f"{user.get('name') or 'ゲスト'}の部屋"
        return store.ensure_room(guild_id, user_id, name)

    def pet_payload(user_id: int) -> dict | None:
        pet = pets.get(_guild_id(), user_id)
        if pet is None:
            return None
        stage = evolution_stage(pet.level)
        species = pet.species if (pet.species in SPECIES or pet.species in SPECIAL_SPECIES) else "dog"
        worn = ",".join(pet.equipped)
        return {
            "name": pet.name,
            "species": species,
            "species_name": SPECIES[species]["name"],
            "level": pet.level,
            "form": growth_stage(pet.level, species),
            "equipped": list(pet.equipped),
            "image": f"/pet-look/{user_id}.png?v={pet.level}-{worn}",
        }

    def room_payload(user_id: int, viewer_id: int | None = None) -> dict:
        guild_id = _guild_id()
        room = store.get_room(guild_id, user_id)
        if room is None:
            room = store.ensure_room(guild_id, user_id, "マイルーム")
        pet = pet_payload(user_id) if room.pet_placed and room.level >= 4 else None
        return {
            "user_id": str(user_id),
            "name": room.name,
            "theme": room.theme,
            "theme_name": THEMES.get(room.theme, room.theme),
            "wallpaper": room.wallpaper,
            "wallpaper_name": WALLPAPERS.get(room.wallpaper, {}).get("name", room.wallpaper),
            "floor": room.floor,
            "floor_name": FLOORS.get(room.floor, {}).get("name", room.floor),
            "visibility": room.visibility,
            "visibility_name": VISIBILITY.get(room.visibility, room.visibility),
            "coins": room.coins,
            "level": room.level,
            "xp": room.room_xp,
            "slot_limit": slot_limit(room.level),
            "likes": store.like_count(guild_id, user_id),
            "visits": store.visit_count(guild_id, user_id),
            "placed": store.placed_items(guild_id, user_id),
            "inventory": store.inventory(guild_id, user_id),
            "accessories": pets.accessory_bag(guild_id, user_id),
            "pet": pet,
            "pet_owned": pet_payload(user_id),
            "pet_placed": room.pet_placed,
            "comments": [
                {"user_id": str(visitor_id), "body": body}
                for visitor_id, body in store.recent_comments(guild_id, user_id)
            ],
            "mine": viewer_id == user_id,
        }

    def can_visit(owner_id: int, visitor_id: int) -> bool:
        room = store.get_room(_guild_id(), owner_id)
        if room is None:
            return True
        if owner_id == visitor_id:
            return True
        if room.visibility == "public":
            return True
        if room.visibility == "private":
            return False
        if room.visibility == "pair":
            return get_partner(_guild_id(), owner_id) == visitor_id
        if room.visibility == "invite":
            return store.is_invited(_guild_id(), owner_id, visitor_id)
        return False

    def member_in_guild(user_id: int) -> bool:
        token = os.getenv("DISCORD_TOKEN", "").strip()
        guild_id = _guild_id()
        if not token or not guild_id:
            return True
        try:
            response = requests.get(
                f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}",
                headers={"Authorization": f"Bot {token}"},
                timeout=10,
            )
        except requests.RequestException:
            return False
        return response.status_code == 200

    @app.get("/")
    def index():
        return send_from_directory(app.template_folder, "index.html")

    @app.get("/pets/<path:filename>")
    def pet_file(filename: str):
        return send_from_directory(PET_DIR, filename)

    @app.get("/bgm/<path:filename>")
    def bgm_file(filename: str):
        return send_from_directory(ROOT / "assets" / "bgm", filename)

    @app.get("/pet-look/<user_id>.png")
    @login_required
    def pet_look(user_id: str):
        user = current_user()
        assert user is not None
        try:
            owner_id = int(user_id)
        except ValueError:
            return jsonify({"ok": False, "error": "ペットが見つかりません。"}), 404
        viewer_id = int(user["id"])
        if owner_id != viewer_id and not can_visit(owner_id, viewer_id):
            partner_ok = False
            try:
                from utils.pairs import get_partner as _partner
                partner_ok = _partner(_guild_id(), viewer_id) == owner_id
            except Exception:
                partner_ok = False
            if not partner_ok:
                return jsonify({"ok": False, "error": "このペットはいま見られません。"}), 403
        pet = pets.get(_guild_id(), owner_id)
        if pet is None:
            return jsonify({"ok": False, "error": "ペットがいません。"}), 404
        species = pet.species if (pet.species in SPECIES or pet.species in SPECIAL_SPECIES) else "dog"
        image = render_pet_image(species, pet.level, pet.equipped)
        return send_file(BytesIO(image), mimetype="image/png")

    @app.get("/auth/enter")
    def auth_enter():
        user_id = read_enter_token(request.args.get("token", ""))
        if user_id is None:
            return redirect("/?login=failed")
        if not member_in_guild(user_id):
            return redirect("/?login=guild")
        name = "ゲスト"
        avatar = ""
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if token:
            try:
                user_res = requests.get(
                    f"{DISCORD_API}/users/{user_id}",
                    headers={"Authorization": f"Bot {token}"},
                    timeout=10,
                )
                if user_res.ok:
                    info = user_res.json()
                    name = info.get("global_name") or info.get("username") or name
                    avatar_hash = info.get("avatar")
                    if avatar_hash:
                        avatar = f"https://cdn.discordapp.com/avatars/{user_id}/{avatar_hash}.png"
            except (requests.RequestException, ValueError):
                pass
        session["user"] = {"id": str(user_id), "name": name, "avatar": avatar}
        ensure_user_room(session["user"])
        return redirect("/")

    @app.get("/auth/login")
    def auth_login():
        client_id = _client_id()
        secret = os.getenv("DISCORD_CLIENT_SECRET", "").strip()
        if not client_id or not secret:
            return redirect("/?login=setup")
        params = {
            "client_id": client_id,
            "redirect_uri": f"{_homepage_url()}/auth/callback",
            "response_type": "code",
            "scope": "identify",
        }
        return redirect(f"https://discord.com/oauth2/authorize?{urlencode(params)}")

    @app.get("/auth/callback")
    def auth_callback():
        code = request.args.get("code", "")
        client_id = _client_id()
        secret = os.getenv("DISCORD_CLIENT_SECRET", "").strip()
        if not code or not client_id or not secret:
            return redirect("/?login=failed")
        try:
            token_res = requests.post(
                f"{DISCORD_API}/oauth2/token",
                data={
                    "client_id": client_id,
                    "client_secret": secret,
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": f"{_homepage_url()}/auth/callback",
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10,
            )
            token_res.raise_for_status()
            access = token_res.json().get("access_token")
            user_res = requests.get(
                f"{DISCORD_API}/users/@me",
                headers={"Authorization": f"Bearer {access}"},
                timeout=10,
            )
            user_res.raise_for_status()
            info = user_res.json()
        except (requests.RequestException, ValueError):
            return redirect("/?login=failed")
        user_id = int(info["id"])
        if not member_in_guild(user_id):
            return redirect("/?login=guild")
        avatar = info.get("avatar")
        session["user"] = {
            "id": str(user_id),
            "name": info.get("global_name") or info.get("username") or "ゲスト",
            "avatar": (
                f"https://cdn.discordapp.com/avatars/{user_id}/{avatar}.png"
                if avatar
                else ""
            ),
        }
        ensure_user_room(session["user"])
        return redirect("/")

    @app.post("/auth/preview")
    def auth_preview():
        if not _preview_enabled():
            return jsonify({"ok": False, "error": "プレビューは使えません。"}), 403
        session["user"] = {"id": "1", "name": "プレビュー", "avatar": ""}
        room = ensure_user_room(session["user"])
        if room.coins < 1000:
            store.add_vc_rewards(_guild_id(), 1, 60 * 120, "プレビューの部屋")
        return jsonify({"ok": True})

    @app.post("/auth/start")
    def auth_start():
        ticket, code = store.create_homepage_login()
        return jsonify({"ok": True, "ticket": ticket, "code": code})

    @app.get("/api/login-status")
    def login_status():
        ticket = request.args.get("ticket", "").strip()
        if not ticket:
            return jsonify({"ok": False, "error": "ログイン番号がありません。"}), 400
        user_id = store.homepage_login_user(ticket)
        if user_id is None:
            return jsonify({"ok": True, "ready": False})
        if not member_in_guild(user_id):
            return jsonify({"ok": False, "error": "このサーバーのメンバーだけが入れます。"}), 403
        name = "ゲスト"
        avatar = ""
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if token:
            try:
                user_res = requests.get(
                    f"{DISCORD_API}/users/{user_id}",
                    headers={"Authorization": f"Bot {token}"},
                    timeout=10,
                )
                if user_res.ok:
                    info = user_res.json()
                    name = info.get("global_name") or info.get("username") or name
                    avatar_hash = info.get("avatar")
                    if avatar_hash:
                        avatar = f"https://cdn.discordapp.com/avatars/{user_id}/{avatar_hash}.png"
            except (requests.RequestException, ValueError):
                pass
        session["user"] = {"id": str(user_id), "name": name, "avatar": avatar}
        ensure_user_room(session["user"])
        return jsonify({"ok": True, "ready": True})

    @app.post("/auth/logout")
    def auth_logout():
        session.clear()
        return jsonify({"ok": True})

    @app.get("/api/bootstrap")
    def bootstrap():
        user = current_user()
        secret_ready = bool(_client_id() and os.getenv("DISCORD_CLIENT_SECRET", "").strip())
        payload = {
            "ok": True,
            "login_ready": secret_ready,
            "preview": _preview_enabled(),
            "coins_per_minute": COINS_PER_MINUTE,
            "gacha_cost": GACHA_COST,
            "gacha_cost_10": GACHA_COST_10,
            "gacha_rates": GACHA_RATES,
            "items": ITEMS,
            "shop_items": shop_items(),
            "themes": THEMES,
            "wallpapers": WALLPAPERS,
            "floors": FLOORS,
            "categories": CATEGORIES,
            "layouts": {key: {"name": info["name"]} for key, info in LAYOUTS.items()},
            "accessories": ACCESSORIES,
            "accessory_slots": ACCESSORY_SLOTS,
            "visibility": VISIBILITY,
            "user": user,
        }
        if user:
            payload["room"] = room_payload(int(user["id"]), int(user["id"]))
        return jsonify(payload)

    @app.get("/api/room")
    @login_required
    def api_room():
        user = current_user()
        assert user is not None
        ensure_user_room(user)
        return jsonify({"ok": True, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/buy")
    @login_required
    def api_buy():
        user = current_user()
        assert user is not None
        item_id = str((request.json or {}).get("item_id", ""))
        ok, message = store.buy(_guild_id(), int(user["id"]), item_id)
        return jsonify({"ok": ok, "message": message, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/gacha")
    @login_required
    def api_gacha():
        user = current_user()
        assert user is not None
        count = int((request.json or {}).get("count", 1))
        ok, message, won = store.gacha(_guild_id(), int(user["id"]), count)
        return jsonify(
            {
                "ok": ok,
                "message": message,
                "won": won,
                "room": room_payload(int(user["id"]), int(user["id"])),
            }
        )

    @app.post("/api/layout")
    @login_required
    def api_layout():
        user = current_user()
        assert user is not None
        layout = (request.json or {}).get("items") or []
        ok, message = store.save_layout(_guild_id(), int(user["id"]), list(layout))
        return jsonify({"ok": ok, "message": message, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/theme")
    @login_required
    def api_theme():
        user = current_user()
        assert user is not None
        room = ensure_user_room(user)
        theme = str((request.json or {}).get("theme", ""))
        if theme not in THEMES:
            return jsonify({"ok": False, "error": "そのテーマはありません。"})
        if room.level < 3 and theme != "natural":
            return jsonify({"ok": False, "error": "テーマ変更は部屋レベル3から使えます。"})
        wallpaper, floor = THEME_LOOKS[theme]
        ok_wall, wall_msg = can_use_wallpaper(room.level, wallpaper)
        ok_floor, floor_msg = can_use_floor(room.level, floor)
        if not ok_wall:
            return jsonify({"ok": False, "error": wall_msg})
        if not ok_floor:
            return jsonify({"ok": False, "error": floor_msg})
        store.update_room(_guild_id(), int(user["id"]), theme=theme, wallpaper=wallpaper, floor=floor)
        return jsonify({"ok": True, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/look")
    @login_required
    def api_look():
        user = current_user()
        assert user is not None
        room = ensure_user_room(user)
        payload = request.json or {}
        updates: dict[str, str] = {}
        if "wallpaper" in payload:
            wallpaper = str(payload.get("wallpaper", ""))
            ok, message = can_use_wallpaper(room.level, wallpaper)
            if not ok:
                return jsonify({"ok": False, "error": message})
            updates["wallpaper"] = wallpaper
        if "floor" in payload:
            floor = str(payload.get("floor", ""))
            ok, message = can_use_floor(room.level, floor)
            if not ok:
                return jsonify({"ok": False, "error": message})
            updates["floor"] = floor
        if not updates:
            return jsonify({"ok": False, "error": "変える内装がありません。"})
        store.update_room(_guild_id(), int(user["id"]), **updates)
        return jsonify({"ok": True, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/preset")
    @login_required
    def api_preset():
        user = current_user()
        assert user is not None
        layout_id = str((request.json or {}).get("layout", ""))
        ok, message = store.apply_layout(_guild_id(), int(user["id"]), layout_id)
        return jsonify({"ok": ok, "message": message, "error": None if ok else message, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/name")
    @login_required
    def api_name():
        user = current_user()
        assert user is not None
        name = str((request.json or {}).get("name", "")).strip()[:NAME_MAX] or "マイルーム"
        store.update_room(_guild_id(), int(user["id"]), name=name)
        return jsonify({"ok": True, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/visibility")
    @login_required
    def api_visibility():
        user = current_user()
        assert user is not None
        visibility = str((request.json or {}).get("visibility", ""))
        if visibility not in VISIBILITY:
            return jsonify({"ok": False, "error": "その公開範囲はありません。"})
        store.update_room(_guild_id(), int(user["id"]), visibility=visibility)
        return jsonify({"ok": True, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/pet")
    @login_required
    def api_pet():
        user = current_user()
        assert user is not None
        room = ensure_user_room(user)
        if room.level < 4:
            return jsonify({"ok": False, "error": "ペット配置は部屋レベル4から使えます。"})
        if pets.get(_guild_id(), int(user["id"])) is None:
            return jsonify({"ok": False, "error": "先にペットを迎えてください。"})
        placed = bool((request.json or {}).get("placed"))
        store.update_room(_guild_id(), int(user["id"]), pet_placed=int(placed))
        return jsonify({"ok": True, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/pet/accessory/buy")
    @login_required
    def api_pet_accessory_buy():
        user = current_user()
        assert user is not None
        ensure_user_room(user)
        item_id = str((request.json or {}).get("item_id", ""))
        item = ACCESSORIES.get(item_id)
        if item is None:
            return jsonify({"ok": False, "error": "その装飾品はありません。"})
        if pets.get(_guild_id(), int(user["id"])) is None:
            return jsonify({"ok": False, "error": "先にペットを迎えてください。"})
        if pets.accessory_bag(_guild_id(), int(user["id"])).get(item_id, 0) > 0:
            return jsonify({"ok": False, "error": f"{item['name']} はもう持っています。"})
        price = int(item["price"])
        ok, message = store.spend_coins(_guild_id(), int(user["id"]), price)
        if not ok:
            return jsonify({"ok": False, "error": message, "room": room_payload(int(user["id"]), int(user["id"]))})
        added, add_message = pets.add_accessory(_guild_id(), int(user["id"]), item_id)
        if not added:
            store.refund_coins(_guild_id(), int(user["id"]), price)
            return jsonify({"ok": False, "error": add_message, "room": room_payload(int(user["id"]), int(user["id"]))})
        return jsonify({"ok": True, "message": add_message, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/pet/accessory/equip")
    @login_required
    def api_pet_accessory_equip():
        user = current_user()
        assert user is not None
        item_id = str((request.json or {}).get("item_id", ""))
        ok, message = pets.equip_accessory(_guild_id(), int(user["id"]), item_id)
        return jsonify({"ok": ok, "message": message, "error": None if ok else message, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.post("/api/pet/accessory/unequip")
    @login_required
    def api_pet_accessory_unequip():
        user = current_user()
        assert user is not None
        slot = str((request.json or {}).get("slot", ""))
        ok, message = pets.unequip_slot(_guild_id(), int(user["id"]), slot)
        return jsonify({"ok": ok, "message": message, "error": None if ok else message, "room": room_payload(int(user["id"]), int(user["id"]))})

    @app.get("/api/community")
    @login_required
    def api_community():
        user = current_user()
        assert user is not None
        visitor_id = int(user["id"])
        rooms = []
        for room in store.list_rooms(_guild_id()):
            if room.user_id == visitor_id:
                continue
            if not can_visit(room.user_id, visitor_id):
                continue
            rooms.append(
                {
                    "user_id": str(room.user_id),
                    "name": room.name,
                    "theme": room.theme,
                    "wallpaper": room.wallpaper,
                    "floor": room.floor,
                    "level": room.level,
                    "likes": store.like_count(_guild_id(), room.user_id),
                    "visits": store.visit_count(_guild_id(), room.user_id),
                }
            )
        return jsonify({"ok": True, "rooms": rooms})

    @app.get("/api/visit/<user_id>")
    @login_required
    def api_visit(user_id: str):
        user = current_user()
        assert user is not None
        owner_id = int(user_id)
        visitor_id = int(user["id"])
        if not can_visit(owner_id, visitor_id):
            return jsonify({"ok": False, "error": "この部屋はいま訪問できません。"}), 403
        store.ensure_room(_guild_id(), owner_id, "マイルーム")
        store.add_visit(_guild_id(), owner_id, visitor_id)
        return jsonify({"ok": True, "room": room_payload(owner_id, visitor_id)})

    @app.post("/api/gift")
    @login_required
    def api_gift():
        user = current_user()
        assert user is not None
        payload = request.json or {}
        try:
            target_id = int(payload.get("user_id", 0))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "プレゼントする人を選んでください。"})
        item_id = str(payload.get("item_id", ""))
        visitor_id = int(user["id"])
        if target_id <= 0:
            return jsonify({"ok": False, "error": "プレゼントする人を選んでください。"})
        if not _preview_enabled() and not member_in_guild(target_id):
            return jsonify({"ok": False, "error": "その人はこのサーバーにいません。"})
        ok, message = store.gift_item(_guild_id(), visitor_id, target_id, item_id)
        result = {"ok": ok, "message": message, "error": None if ok else message, "room": room_payload(visitor_id, visitor_id)}
        if store.get_room(_guild_id(), target_id) is not None:
            result["target"] = room_payload(target_id, visitor_id)
        return jsonify(result)

    @app.post("/api/like/<user_id>")
    @login_required
    def api_like(user_id: str):
        user = current_user()
        assert user is not None
        owner_id = int(user_id)
        if not can_visit(owner_id, int(user["id"])):
            return jsonify({"ok": False, "error": "この部屋はいま訪問できません。"}), 403
        ok, message = store.add_like(_guild_id(), owner_id, int(user["id"]))
        return jsonify({"ok": ok, "message": message, "room": room_payload(owner_id, int(user["id"]))})

    @app.post("/api/comment/<user_id>")
    @login_required
    def api_comment(user_id: str):
        user = current_user()
        assert user is not None
        owner_id = int(user_id)
        if not can_visit(owner_id, int(user["id"])):
            return jsonify({"ok": False, "error": "この部屋はいま訪問できません。"}), 403
        body = str((request.json or {}).get("body", ""))
        store.add_comment(_guild_id(), owner_id, int(user["id"]), body)
        return jsonify({"ok": True, "room": room_payload(owner_id, int(user["id"]))})

    @app.get("/api/pair")
    @login_required
    def api_pair():
        user = current_user()
        assert user is not None
        partner_id = get_partner(_guild_id(), int(user["id"]))
        if partner_id is None:
            return jsonify({"ok": False, "error": "ペアになるとペアルームが作れます。"})
        name, theme = store.ensure_pair_room(_guild_id(), int(user["id"]), partner_id)
        return jsonify(
            {
                "ok": True,
                "pair": {
                    "name": name,
                    "theme": theme,
                    "wallpaper": THEME_LOOKS.get(theme, THEME_LOOKS["pink"])[0],
                    "floor": THEME_LOOKS.get(theme, THEME_LOOKS["pink"])[1],
                    "partner_id": str(partner_id),
                    "placed": store.pair_placed_items(_guild_id(), int(user["id"]), partner_id),
                    "inventory": store.inventory(_guild_id(), int(user["id"])),
                    "pet": pet_payload(int(user["id"])),
                    "partner_pet": pet_payload(partner_id),
                },
            }
        )

    @app.post("/api/pair/place")
    @login_required
    def api_pair_place():
        user = current_user()
        assert user is not None
        partner_id = get_partner(_guild_id(), int(user["id"]))
        if partner_id is None:
            return jsonify({"ok": False, "error": "いまはペアがいません。"})
        data = request.json or {}
        ok, message, _slot = store.pair_place_free(
            _guild_id(),
            int(user["id"]),
            partner_id,
            str(data.get("item_id", "")),
            float(data.get("x", 50)),
            float(data.get("y", 68)),
        )
        return jsonify({"ok": ok, "message": message})

    @app.post("/api/pair/move")
    @login_required
    def api_pair_move():
        user = current_user()
        assert user is not None
        partner_id = get_partner(_guild_id(), int(user["id"]))
        if partner_id is None:
            return jsonify({"ok": False, "error": "いまはペアがいません。"})
        data = request.json or {}
        ok, message = store.pair_move_placed(
            _guild_id(),
            int(user["id"]),
            partner_id,
            str(data.get("slot", "")),
            float(data.get("x", 50)),
            float(data.get("y", 68)),
        )
        return jsonify({"ok": ok, "message": message})

    @app.post("/api/pair/unplace")
    @login_required
    def api_pair_unplace():
        user = current_user()
        assert user is not None
        partner_id = get_partner(_guild_id(), int(user["id"]))
        if partner_id is None:
            return jsonify({"ok": False, "error": "いまはペアがいません。"})
        ok, message = store.pair_unplace(
            _guild_id(),
            int(user["id"]),
            partner_id,
            str((request.json or {}).get("slot", "")),
        )
        return jsonify({"ok": ok, "message": message})

    return app
