"""りすモン・星界スフィア盤（全45マス）グラフ定義・効果集計・盤面PNGレンダラー。"""

from __future__ import annotations

import io
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw

from utils.fonts import FONT_JP, FONT_JP_BOLD, load_font
from utils.pets import DATA_DIR

SPHERE_DB = DATA_DIR / "pet_endgame.db"

ROUTE_META: dict[str, dict] = {
    "origin": {"name": "起源のコア", "emoji": "🌟", "color": (255, 215, 90)},
    "red": {"name": "紅蓮の路（攻撃）", "emoji": "🔴", "color": (239, 83, 80)},
    "blue": {"name": "守護の路（耐久）", "emoji": "🔵", "color": (66, 165, 245)},
    "green": {"name": "迅雷の路（素早さ）", "emoji": "🟢", "color": (102, 187, 106)},
    "purple": {"name": "星界の路（秘術）", "emoji": "🟣", "color": (171, 71, 188)},
    "lock": {"name": "外周ブリッジ（鍵）", "emoji": "🔒", "color": (255, 167, 38)},
}


@dataclass(frozen=True)
class SphereNode:
    id: str
    code: str          # 画像上の短縮ラベル (例: R1, B10, L1)
    name: str
    route: str         # origin / red / blue / green / purple / lock
    tier: str          # origin / normal / subkey / capstone / lock
    sp_cost: int
    coin_cost: int
    x: float           # キャンバス座標 (0.0〜1.0)
    y: float
    desc: str
    hp: int = 0
    atk: int = 0
    defense: int = 0
    spd: int = 0
    crit: float = 0.0
    hp_pct: float = 0.0
    atk_pct: float = 0.0
    def_pct: float = 0.0
    spd_pct: float = 0.0
    all_pct: float = 0.0
    lifesteal: float = 0.0
    barrier: float = 0.0
    regen: float = 0.0
    status_resist: float = 0.0


def _polar(cx: float, cy: float, radius: float, angle_deg: float) -> tuple[float, float]:
    rad = math.radians(angle_deg)
    return (cx + radius * math.cos(rad), cy + radius * math.sin(rad))


def _build_grid() -> tuple[dict[str, SphereNode], list[tuple[str, str]]]:
    """全45マスの星界スフィア盤を構築する（中央1 + 4方向×10 + 外周ロック4 = 45マス）。"""
    nodes: dict[str, SphereNode] = {}
    edges: list[tuple[str, str]] = []
    cx, cy = 0.50, 0.50

    def add(n: SphereNode) -> None:
        nodes[n.id] = n

    def link(a: str, b: str) -> None:
        edges.append((a, b))

    # 中央スタート（初期解放）
    add(SphereNode(
        id="origin", code="★", name="起源のコア", route="origin", tier="origin",
        sp_cost=0, coin_cost=0, x=cx, y=cy,
        desc="スフィア盤の始点（全能力+1%）", all_pct=0.01,
    ))

    # 4方向ルート定義: (route_key, prefix, base_angle_deg, spec)
    # 角度: 上=-90(紅蓮), 右=0(守護), 下=90(迅雷), 左=180(星界)
    route_specs = [
        ("red", "R", -90.0, [
            ("紅蓮の芽生え", "normal", 3, 0, "攻撃+5", {"atk": 5}),
            ("闘志の脈動", "normal", 4, 0, "攻撃+7 / HP+15", {"atk": 7, "hp": 15}),
            ("鋭牙の鍛錬", "normal", 5, 0, "攻撃+9", {"atk": 9}),
            ("会心の閃き", "normal", 5, 0, "会心+2% / 攻撃+4", {"crit": 0.02, "atk": 4}),
            ("紅蓮の核", "subkey", 8, 200, "攻撃+5% / HP+25", {"atk_pct": 0.05, "hp": 25}),
            ("猛火の連撃", "normal", 7, 0, "攻撃+12", {"atk": 12}),
            ("必殺の眼力", "normal", 7, 0, "会心+3% / 素早さ+4", {"crit": 0.03, "spd": 4}),
            ("烈火の刻印", "subkey", 10, 350, "攻撃+6% / 会心+2%", {"atk_pct": 0.06, "crit": 0.02}),
            ("戦神の息吹", "subkey", 10, 350, "攻撃+14 / HP+35", {"atk": 14, "hp": 35}),
            ("覇王の極意", "capstone", 16, 800, "攻撃+12%・会心+5%", {"atk_pct": 0.12, "crit": 0.05}),
        ]),
        ("blue", "B", 0.0, [
            ("守護の芽生え", "normal", 3, 0, "HP+25", {"hp": 25}),
            ("堅牢の脈動", "normal", 4, 0, "防御+6 / HP+20", {"defense": 6, "hp": 20}),
            ("鋼殻の鍛錬", "normal", 5, 0, "防御+9", {"defense": 9}),
            ("生命の泉", "normal", 5, 0, "HP+45", {"hp": 45}),
            ("守護の核", "subkey", 8, 200, "HP+6% / 防御+6%", {"hp_pct": 0.06, "def_pct": 0.06}),
            ("大地の鎧", "normal", 7, 0, "防御+12 / HP+30", {"defense": 12, "hp": 30}),
            ("聖盾の祈り", "normal", 7, 0, "開幕バリア+4% / 防御+6", {"barrier": 0.04, "defense": 6}),
            ("金剛の刻印", "subkey", 10, 350, "防御+8% / 異常耐性+6%", {"def_pct": 0.08, "status_resist": 0.06}),
            ("巨神の息吹", "subkey", 10, 350, "HP+75 / 防御+10", {"hp": 75, "defense": 10}),
            ("不落の聖壁", "capstone", 16, 800, "HP+14%・防御+10%・開幕バリア+8%", {"hp_pct": 0.14, "def_pct": 0.10, "barrier": 0.08}),
        ]),
        ("green", "G", 90.0, [
            ("疾風の芽生え", "normal", 3, 0, "素早さ+4", {"spd": 4}),
            ("軽快の脈動", "normal", 4, 0, "素早さ+5 / 攻撃+4", {"spd": 5, "atk": 4}),
            ("烈風の鍛錬", "normal", 5, 0, "素早さ+7", {"spd": 7}),
            ("見切りの勘", "normal", 5, 0, "会心+2% / 素早さ+4", {"crit": 0.02, "spd": 4}),
            ("迅雷の核", "subkey", 8, 200, "素早さ+6% / 攻撃+4%", {"spd_pct": 0.06, "atk_pct": 0.04}),
            ("電光の歩法", "normal", 7, 0, "素早さ+9", {"spd": 9}),
            ("急所突き", "normal", 7, 0, "会心+3% / 攻撃+8", {"crit": 0.03, "atk": 8}),
            ("蒼雷の刻印", "subkey", 10, 350, "素早さ+8% / 会心+2%", {"spd_pct": 0.08, "crit": 0.02}),
            ("風神の息吹", "subkey", 10, 350, "素早さ+10 / 攻撃+10", {"spd": 10, "atk": 10}),
            ("神速の領域", "capstone", 16, 800, "素早さ+14%・会心+4%・攻撃+6%", {"spd_pct": 0.14, "crit": 0.04, "atk_pct": 0.06}),
        ]),
        ("purple", "P", 180.0, [
            ("星界の芽生え", "normal", 3, 0, "HP+15 / 攻撃+3 / 防御+3", {"hp": 15, "atk": 3, "defense": 3}),
            ("魔力の脈動", "normal", 4, 0, "全能力+2%", {"all_pct": 0.02}),
            ("浄化の波動", "normal", 5, 0, "異常耐性+8% / HP+20", {"status_resist": 0.08, "hp": 20}),
            ("吸収の印", "normal", 5, 0, "吸血+2% / 攻撃+5", {"lifesteal": 0.02, "atk": 5}),
            ("星界の核", "subkey", 8, 200, "全能力+3% / 再生+2%", {"all_pct": 0.03, "regen": 0.02}),
            ("癒やしの光輪", "normal", 7, 0, "毎ターン再生+2% / HP+35", {"regen": 0.02, "hp": 35}),
            ("紅月の契約", "normal", 7, 0, "吸血+3% / 防御+6", {"lifesteal": 0.03, "defense": 6}),
            ("真理の刻印", "subkey", 10, 350, "全能力+4% / 異常耐性+8%", {"all_pct": 0.04, "status_resist": 0.08}),
            ("星霊の息吹", "subkey", 10, 350, "HP+40 / 攻撃+8 / 防御+8 / 素早さ+6", {"hp": 40, "atk": 8, "defense": 8, "spd": 6}),
            ("星界の共鳴", "capstone", 16, 800, "全能力+5%・吸血+5%・再生+3%・耐性+10%", {"all_pct": 0.05, "lifesteal": 0.05, "regen": 0.03, "status_resist": 0.10}),
        ]),
    ]

    # 各ルート10マスの極座標テンプレート (radius, angle_offset_deg)
    # 0: inner1, 1: inner2, 2: midA, 3: midB, 4: midCore,
    # 5: outerA, 6: outerB, 7: subKeyA, 8: subKeyB, 9: capstone
    coords_tpl = [
        (0.095, 0.0),
        (0.165, 0.0),
        (0.225, -16.0),
        (0.225, +16.0),
        (0.275, 0.0),
        (0.335, -19.0),
        (0.335, +19.0),
        (0.390, -13.0),
        (0.390, +13.0),
        (0.445, 0.0),
    ]

    for rkey, prefix, base_deg, defs in route_specs:
        ids = [f"{rkey}_{i+1}" for i in range(10)]
        for i, (name, tier, sp_c, coin_c, desc, kwargs) in enumerate(defs):
            rad, off = coords_tpl[i]
            px, py = _polar(cx, cy, rad, base_deg + off)
            add(SphereNode(
                id=ids[i],
                code=f"{prefix}{i+1}",
                name=name,
                route=rkey,
                tier=tier,
                sp_cost=sp_c,
                coin_cost=coin_c,
                x=px,
                y=py,
                desc=desc,
                **kwargs,
            ))
        # グラフ接続（分岐＆合流）
        link("origin", ids[0])
        link(ids[0], ids[1])
        link(ids[1], ids[2])
        link(ids[1], ids[3])
        link(ids[2], ids[4])
        link(ids[3], ids[4])
        link(ids[4], ids[5])
        link(ids[4], ids[6])
        link(ids[5], ids[7])
        link(ids[6], ids[8])
        link(ids[7], ids[9])
        link(ids[8], ids[9])

    # 外周ブリッジ（🔒ロックマス×4）：隣接ルートの外周ノード同士を接続
    lock_defs = [
        ("lock_ne", "L1", "紅蒼の星門", -45.0, "red_9", "blue_8",
         "HP+50 / 攻撃+12 / 防御+12 / 全能力+3%", {"hp": 50, "atk": 12, "defense": 12, "all_pct": 0.03}),
        ("lock_es", "L2", "蒼翠の星門", 45.0, "blue_9", "green_8",
         "HP+50 / 防御+12 / 素早さ+10 / 全能力+3%", {"hp": 50, "defense": 12, "spd": 10, "all_pct": 0.03}),
        ("lock_sw", "L3", "翠紫の星門", 135.0, "green_9", "purple_8",
         "攻撃+12 / 素早さ+10 / 会心+3% / 全能力+3%", {"atk": 12, "spd": 10, "crit": 0.03, "all_pct": 0.03}),
        ("lock_wn", "L4", "紫紅の星門", -135.0, "purple_9", "red_8",
         "攻撃+14 / 防御+10 / 異常耐性+10% / 全能力+3%", {"atk": 14, "defense": 10, "status_resist": 0.10, "all_pct": 0.03}),
    ]
    for lid, code, name, deg, na, nb, desc, kwargs in lock_defs:
        px, py = _polar(cx, cy, 0.405, deg)
        add(SphereNode(
            id=lid, code=code, name=name, route="lock", tier="lock",
            sp_cost=20, coin_cost=1000, x=px, y=py, desc=desc, **kwargs,
        ))
        link(na, lid)
        link(nb, lid)

    return nodes, edges


SPHERE_NODES, SPHERE_EDGES = _build_grid()
TOTAL_SPHERE_NODES = len(SPHERE_NODES)  # 45

# 隣接リスト
SPHERE_ADJ: dict[str, set[str]] = {nid: set() for nid in SPHERE_NODES}
for _a, _b in SPHERE_EDGES:
    SPHERE_ADJ[_a].add(_b)
    SPHERE_ADJ[_b].add(_a)


def normalize_unlocked(unlocked: Iterable[str] | None) -> set[str]:
    res = {"origin"}
    if unlocked:
        for nid in unlocked:
            if nid in SPHERE_NODES:
                res.add(nid)
    return res


def get_unlockable_nodes(unlocked: Iterable[str] | None) -> list[SphereNode]:
    """現在解放済みノードに隣接する未解放ノード一覧を返す。"""
    u = normalize_unlocked(unlocked)
    cand: set[str] = set()
    for nid in u:
        for nb in SPHERE_ADJ.get(nid, ()):
            if nb not in u:
                cand.add(nb)
    route_order = {"red": 0, "blue": 1, "green": 2, "purple": 3, "lock": 4}
    return sorted(
        (SPHERE_NODES[cid] for cid in cand),
        key=lambda n: (route_order.get(n.route, 9), n.sp_cost, n.code),
    )


@dataclass(frozen=True)
class SphereBonusSummary:
    unlocked_count: int
    total_count: int
    completed: bool
    hp: int
    atk: int
    defense: int
    spd: int
    crit: float
    hp_pct: float
    atk_pct: float
    def_pct: float
    spd_pct: float
    all_pct: float
    lifesteal: float
    barrier: float
    regen: float
    status_resist: float


def summarize_sphere_bonuses(unlocked: Iterable[str] | None) -> SphereBonusSummary:
    u = normalize_unlocked(unlocked)
    hp = atk = defense = spd = 0
    crit = hp_pct = atk_pct = def_pct = spd_pct = all_pct = 0.0
    lifesteal = barrier = regen = status_resist = 0.0
    for nid in u:
        n = SPHERE_NODES[nid]
        hp += n.hp
        atk += n.atk
        defense += n.defense
        spd += n.spd
        crit += n.crit
        hp_pct += n.hp_pct
        atk_pct += n.atk_pct
        def_pct += n.def_pct
        spd_pct += n.spd_pct
        all_pct += n.all_pct
        lifesteal += n.lifesteal
        barrier += n.barrier
        regen += n.regen
        status_resist += n.status_resist
    completed = len(u) >= TOTAL_SPHERE_NODES
    if completed:
        all_pct += 0.10  # 全45マス制覇ボーナス
    return SphereBonusSummary(
        unlocked_count=len(u),
        total_count=TOTAL_SPHERE_NODES,
        completed=completed,
        hp=hp, atk=atk, defense=defense, spd=spd, crit=crit,
        hp_pct=hp_pct, atk_pct=atk_pct, def_pct=def_pct, spd_pct=spd_pct, all_pct=all_pct,
        lifesteal=lifesteal, barrier=barrier, regen=regen, status_resist=status_resist,
    )


def lookup_pet_sphere_nodes(guild_id: int, user_id: int, slot: int, db_path: Path = SPHERE_DB) -> set[str]:
    """戦闘計算から安全・高速にペットのスフィア解放状態を読み出す。"""
    if not db_path.exists():
        return {"origin"}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        try:
            rows = conn.execute(
                "SELECT node_id FROM pet_sphere_nodes WHERE guild_id = ? AND user_id = ? AND slot = ?",
                (int(guild_id), int(user_id), int(slot)),
            ).fetchall()
            return normalize_unlocked(str(r[0]) for r in rows)
        finally:
            conn.close()
    except sqlite3.Error:
        return {"origin"}


def render_sphere_board_png(
    pet_name: str,
    unlocked: Iterable[str] | None,
    *,
    sp_balance: int = 0,
    cp: int = 0,
) -> bytes:
    """全45マスの星界スフィア盤を星座風のPNG画像として描画する。"""
    u = normalize_unlocked(unlocked)
    unlockable_ids = {n.id for n in get_unlockable_nodes(u)}

    W, H = 1080, 960
    board_size = 820
    ox = (W - board_size) // 2
    oy = 78

    img = Image.new("RGBA", (W, H), (10, 14, 28, 255))
    draw = ImageDraw.Draw(img)

    # 背景の同心円ガイド＆星空ドット
    cx = ox + board_size // 2
    cy = oy + board_size // 2
    for rr in (int(board_size * 0.165), int(board_size * 0.275), int(board_size * 0.39), int(board_size * 0.445)):
        draw.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=(35, 48, 82, 140), width=2)

    # 装飾用の星点
    for i in range(65):
        sx = (i * 173 + 41) % W
        sy = (i * 97 + 67) % H
        sr = 1 if i % 3 else 2
        draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(150, 180, 255, 90))

    f_title = load_font(FONT_JP_BOLD, 28)
    f_sub = load_font(FONT_JP, 18)
    f_route = load_font(FONT_JP_BOLD, 20)
    f_code = load_font(FONT_JP_BOLD, 15)
    f_legend = load_font(FONT_JP, 16)

    # ヘッダー
    title = f"星界スフィア盤 — {pet_name}（{len(u)} / {TOTAL_SPHERE_NODES}マス）"
    draw.text((34, 20), title, fill=(245, 232, 180, 255), font=f_title)
    sub = f"所持SP: {sp_balance:,}  |  総合CP: {cp:,}" + ("  |  ★全マス制覇ボーナス発動中！(+10%)" if len(u) >= TOTAL_SPHERE_NODES else "")
    draw.text((36, 56), sub, fill=(180, 210, 250, 255), font=f_sub)

    # ルート見出し
    draw.text((cx - 82, oy - 12), "紅蓮の路 (攻撃)", fill=(255, 130, 130, 255), font=f_route)
    draw.text((ox + board_size - 110, cy - 12), "守護の路\n(耐久)", fill=(120, 200, 255, 255), font=f_route)
    draw.text((cx - 88, oy + board_size - 10), "迅雷の路 (素早さ)", fill=(135, 235, 145, 255), font=f_route)
    draw.text((22, cy - 12), "星界の路\n(秘術)", fill=(215, 145, 245, 255), font=f_route)

    def _xy(n: SphereNode) -> tuple[int, int]:
        return (int(ox + n.x * board_size), int(oy + n.y * board_size))

    # エッジ描画
    for a_id, b_id in SPHERE_EDGES:
        na, nb = SPHERE_NODES[a_id], SPHERE_NODES[b_id]
        xa, ya = _xy(na)
        xb, yb = _xy(nb)
        both_u = (a_id in u) and (b_id in u)
        one_u = (a_id in u) or (b_id in u)
        if both_u:
            draw.line((xa, ya, xb, yb), fill=(255, 215, 95, 255), width=5)
        elif one_u:
            draw.line((xa, ya, xb, yb), fill=(95, 215, 255, 200), width=3)
        else:
            draw.line((xa, ya, xb, yb), fill=(62, 74, 108, 170), width=2)

    # ノード描画
    for nid, n in SPHERE_NODES.items():
        x, y = _xy(n)
        base_r = {"origin": 24, "capstone": 23, "lock": 21, "subkey": 18, "normal": 15}.get(n.tier, 15)
        rcol = ROUTE_META[n.route]["color"]

        if nid in u:
            # 解放済み: 金色発光＋ルート色コア
            draw.ellipse((x - base_r - 5, y - base_r - 5, x + base_r + 5, y + base_r + 5), fill=(255, 215, 90, 85))
            draw.ellipse((x - base_r, y - base_r, x + base_r, y + base_r), fill=(*rcol, 255), outline=(255, 235, 140, 255), width=3)
            txt_col = (255, 255, 255, 255)
        elif nid in unlockable_ids:
            # 解放可能: シアン枠ハイライト
            draw.ellipse((x - base_r - 4, y - base_r - 4, x + base_r + 4, y + base_r + 4), fill=(70, 215, 255, 70))
            draw.ellipse((x - base_r, y - base_r, x + base_r, y + base_r), fill=(24, 42, 72, 255), outline=(90, 230, 255, 255), width=3)
            txt_col = (180, 245, 255, 255)
        else:
            # 未解放
            fill_c = (48, 36, 26, 255) if n.tier == "lock" else (24, 30, 50, 255)
            out_c = (195, 140, 60, 210) if n.tier == "lock" else (85, 98, 130, 200)
            draw.ellipse((x - base_r, y - base_r, x + base_r, y + base_r), fill=fill_c, outline=out_c, width=2)
            txt_col = (155, 165, 195, 230)

        bbox = draw.textbbox((0, 0), n.code, font=f_code)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((x - tw / 2, y - th / 2 - 1), n.code, fill=txt_col, font=f_code)

    # 凡例フッター
    fy = H - 36
    draw.ellipse((36, fy + 2, 52, fy + 18), fill=(239, 83, 80, 255), outline=(255, 235, 140, 255), width=2)
    draw.text((60, fy), "解放済み", fill=(235, 235, 245, 255), font=f_legend)

    draw.ellipse((158, fy + 2, 174, fy + 18), fill=(24, 42, 72, 255), outline=(90, 230, 255, 255), width=2)
    draw.text((182, fy), "解放可能（隣接マス）", fill=(160, 235, 255, 255), font=f_legend)

    draw.ellipse((372, fy + 2, 388, fy + 18), fill=(48, 36, 26, 255), outline=(195, 140, 60, 220), width=2)
    draw.text((396, fy), "L1〜L4: 外周ブリッジ（鍵マス）", fill=(255, 205, 130, 255), font=f_legend)

    draw.text((670, fy), "R10/B10/G10/P10: 各ルート最終大ノード", fill=(220, 205, 255, 255), font=f_legend)

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG")
    return out.getvalue()
