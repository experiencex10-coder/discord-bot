"""りすモン RPGコマンドバトル（ソロ専用＆最大4人協力マルチ対応）エンジン＆画面レンダラー。"""

from __future__ import annotations

import io
import math
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageSequence

from utils.pet_adventure import compute_combat_stats
from utils.pet_jobs import ALL_JOBS, SPECIES_DEFAULT_JOB
from utils.pets import Pet

BATTLE_ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "battle"
MOTIONS_DIR = BATTLE_ASSET_DIR / "motions"
BASE_SCENE_FILE = BATTLE_ASSET_DIR / "final_boss_scene.jpg"
from utils.fonts import FONT_JP_BOLD as FONT_BOLD_PATH, load_font

W, H = 1280, 720
NAVY = (15, 20, 52)

# 初期4ジョブ＋上級8ジョブを共通利用
RPG_JOBS: dict[str, dict[str, object]] = ALL_JOBS

# さくせん定義
RPG_TACTICS: dict[str, dict[str, str]] = {
    "aggressive": {"name": "ガンガンいこうぜ", "desc": "MPがあれば積極的に攻撃魔法を使う"},
    "careful": {"name": "いのちだいじに", "desc": "HPが減ったら回復・防御を優先する"},
    "save_mp": {"name": "まほうせつやく", "desc": "通常攻撃を中心に戦う"},
    "guard": {"name": "ぼうぎょ専念", "desc": "被ダメージを半減しMPを回復する"},
}

# バトル支給どうぐ（全プレイヤー所持）
RPG_SUPPLIES: dict[str, dict[str, object]] = {
    "herb": {"name": "特上やくそう", "kind": "heal_self", "power": 0.48, "init_qty": 2, "desc": "自分のHPを約48%回復"},
    "holy_water": {"name": "まほうのせいすい", "kind": "mp_self", "power": 0.50, "init_qty": 2, "desc": "自分のMPを50%回復"},
    "elixir_all": {"name": "せかいじゅのしずく", "kind": "heal_all", "power": 0.55, "init_qty": 1, "desc": "パーティ全員のHPを回復"},
}

# ボス定義（ソロ用・協力マルチ用）
RPG_BOSSES: dict[str, dict[str, object]] = {
    "solo_trial": {
        "mode": "solo",
        "badge": "ソロボス",
        "name": "始まりを刻む者（幻影）",
        "level_text": "Lv.50",
        "max_hp": 2200,
        "atk": 48,
        "reward_xp": 8,
        "reward_food": 3,
        "drop_items": ("star_shard", "energy_berry", "moon_charm"),
        "intro": ("始まりを刻む者（幻影） が あらわれた！", "ソロ試練の幕が上がる…… コマンドを選べ！"),
    },
    "solo_ex": {
        "mode": "solo",
        "badge": "ソロ極ボス",
        "name": "始まりを刻む者（真）",
        "level_text": "Lv.80",
        "max_hp": 4600,
        "atk": 76,
        "reward_xp": 14,
        "reward_food": 5,
        "drop_items": ("star_crystal", "golden_treat", "starlight_crest"),
        "intro": ("始まりを刻む者（真） が 立ちはだかった！", "極限のソロバトル―― 全力で挑め！"),
    },
    "coop_final": {
        "mode": "coop",
        "badge": "ラスボス",
        "name": "始まりを刻む者",
        "level_text": "Lv.???",
        "max_hp": 9600,
        "atk": 72,
        "reward_xp": 12,
        "reward_food": 4,
        "drop_items": ("star_crystal", "golden_treat", "starlight_crest"),
        "intro": ("始まりを刻む者 が あらわれた！", "これが―― りすモンの世界の 最後の戦い……！"),
    },
    "coop_abyss": {
        "mode": "coop",
        "badge": "絶・ラスボス",
        "name": "始まりを刻む者・終焉",
        "level_text": "Lv.999",
        "max_hp": 18500,
        "atk": 108,
        "reward_xp": 20,
        "reward_food": 6,
        "drop_items": ("legend_crown", "star_crystal", "golden_treat"),
        "intro": ("始まりを刻む者・終焉 が 降臨した！", "仲間と力を合わせ、世界の命運を掴め！"),
    },
}

BOSS_SKILLS = (
    ("カレイドスコープ・フォース", 1.10, True),
    ("星屑の終焉・エクリプスノヴァ", 0.94, True),
    ("時空断絶・クロノスブレイド", 1.32, False),
    ("創世の審判・ジェネシスレイ", 1.08, False),
)


@dataclass
class RpgPartyMember:
    user_id: int
    owner_name: str
    pet_name: str
    species: str
    level: int
    job_key: str
    hp: int
    max_hp: int
    mp: int
    max_mp: int
    atk: int
    defense: int
    crit_rate: float
    tactic: str = "aggressive"
    supplies: dict[str, int] = field(default_factory=dict)
    pending_action: tuple[str, str] | None = None
    guarding: bool = False
    total_damage: int = 0
    # 特殊効果スキル
    barrier: int = 0
    lifesteal_rate: float = 0.0
    regen_ratio: float = 0.0
    reflect_rate: float = 0.0
    poison_chance: float = 0.0
    burn_chance: float = 0.0
    stun_chance: float = 0.0
    spd: int = 20
    element: str = "fire"

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def job_name(self) -> str:
        return str(RPG_JOBS.get(self.job_key, RPG_JOBS["hero"])["name"])

    @property
    def portrait_species(self) -> str:
        if self.species in ("dog", "cat", "owl", "fox"):
            return self.species
        return {"hero": "dog", "warrior": "cat", "priest": "owl", "mage": "fox"}.get(self.job_key, "dog")


def build_party_member(
    user_id: int,
    owner_name: str,
    pet: Pet,
    *,
    equip_key: str | None = None,
    job_key: str | None = None,
    job_level: int = 1,
    equipped_skills: dict[str, int] | list[str] | None = None,
) -> RpgPartyMember:
    jkey = job_key if job_key in RPG_JOBS else SPECIES_DEFAULT_JOB.get(pet.species, "hero")
    job = RPG_JOBS[jkey]
    stats = compute_combat_stats(
        pet, equipped_key=equip_key, job_key=jkey, job_level=job_level, equipped_skills=equipped_skills
    )
    max_hp = int(round((stats.max_hp * 2.1 + pet.level * 2.4) * float(job["hp_mult"])))
    max_mp = int(round(int(job["mp_base"]) + pet.level * 1.4))
    atk = int(round((stats.atk * 2.8 + pet.level * 1.8) * float(job["atk_mult"])))
    defense = int(round((stats.defense * 1.6 + pet.level * 0.9) * float(job["def_mult"])))
    supplies = {k: int(v["init_qty"]) for k, v in RPG_SUPPLIES.items()}
    return RpgPartyMember(
        user_id=user_id,
        owner_name=owner_name,
        pet_name=pet.name,
        species=pet.species,
        level=pet.level,
        job_key=jkey,
        hp=max_hp,
        max_hp=max_hp,
        mp=max_mp,
        max_mp=max_mp,
        atk=atk,
        defense=defense,
        crit_rate=stats.crit_rate,
        supplies=supplies,
        barrier=int(round(max_hp * stats.barrier_ratio)),
        lifesteal_rate=stats.lifesteal_rate,
        regen_ratio=stats.regen_ratio,
        reflect_rate=stats.reflect_rate,
        poison_chance=stats.poison_chance,
        burn_chance=stats.burn_chance,
        stun_chance=stats.stun_chance,
        spd=stats.spd,
        element=stats.element,
    )


@dataclass
class TurnOutcome:
    messages: tuple[str, str]
    log_lines: list[str]
    boss_hp_before: int
    boss_hp_after: int
    total_player_dmg: int
    top_attacker_idx: int | None
    phase: str  # "active", "victory", "defeat", "fled"
    motion_kind: str = "attack"  # "attack", "boss_skill", "heal_buff", "static"


@dataclass
class RpgBattleSession:
    guild_id: int
    channel_id: int
    leader_id: int
    mode: str  # "solo" | "coop"
    boss_key: str
    boss_hp: int
    boss_max_hp: int
    party: list[RpgPartyMember] = field(default_factory=list)
    phase: str = "lobby"  # "lobby", "active", "victory", "defeat", "fled"
    turn: int = 0
    selected_cmd: int = 0
    buff_atk_turns: int = 0
    buff_def_turns: int = 0
    boss_poison_turns: int = 0
    boss_burn_turns: int = 0
    boss_stunned: bool = False
    boss_stun_cd: int = 0
    last_messages: tuple[str, str] = ("", "")
    created_at: float = field(default_factory=time.time)
    message_id: int | None = None

    @property
    def boss_info(self) -> dict[str, object]:
        return RPG_BOSSES[self.boss_key]

    def get_member(self, user_id: int) -> RpgPartyMember | None:
        for m in self.party:
            if m.user_id == user_id:
                return m
        return None

    def all_alive_ready(self) -> bool:
        alive = [m for m in self.party if m.alive]
        return bool(alive) and all(m.pending_action is not None for m in alive)

    def _auto_action_for(self, m: RpgPartyMember) -> tuple[str, str]:
        spells: list[dict[str, object]] = list(RPG_JOBS[m.job_key]["spells"])  # type: ignore[arg-type]
        if m.tactic == "guard":
            return ("guard", "")
        if m.tactic == "careful":
            if m.hp < m.max_hp * 0.5:
                for sp in spells:
                    if sp["kind"] in ("heal_self", "heal_all") and m.mp >= int(sp["mp"]):
                        return ("magic", str(sp["key"]))
                if m.supplies.get("herb", 0) > 0:
                    return ("item", "herb")
                return ("guard", "")
        if m.tactic == "aggressive":
            for sp in spells:
                if sp["kind"] == "dmg" and m.mp >= int(sp["mp"]):
                    return ("magic", str(sp["key"]))
        return ("attack", "")

    def _apply_boss_hit_effects(self, m: RpgPartyMember, dmg: int) -> str:
        notes: list[str] = []
        if m.lifesteal_rate > 0 and dmg > 0 and m.alive:
            drain = max(10, int(round(dmg * m.lifesteal_rate)))
            m.hp = min(m.max_hp, m.hp + drain)
            notes.append(f"吸血+{drain}")
        if self.boss_hp > 0:
            if m.poison_chance > 0 and self.boss_poison_turns <= 0 and random.random() < m.poison_chance:
                self.boss_poison_turns = 3
                notes.append("猛毒")
            if m.burn_chance > 0 and self.boss_burn_turns <= 0 and random.random() < m.burn_chance:
                self.boss_burn_turns = 3
                notes.append("火傷")
            if m.stun_chance > 0 and not self.boss_stunned and self.boss_stun_cd <= 0 and random.random() < m.stun_chance * 0.7:
                self.boss_stunned = True
                self.boss_stun_cd = 3
                notes.append("スタン")
        return f"（{' / '.join(notes)}）" if notes else ""

    def resolve_turn(self) -> TurnOutcome:
        self.turn += 1
        boss = self.boss_info
        boss_hp_before = self.boss_hp
        log_lines: list[str] = []
        total_player_dmg = 0
        top_dmg = -1
        top_attacker_idx: int | None = None
        last_hero_line = ""
        used_heal_or_buff = False

        for m in self.party:
            m.guarding = False

        # 1. パーティ側の行動（すばやさが速い順＆属性相性適用）
        from utils.pet_elements import BOSS_ELEMENTS, element_multiplier
        boss_el = BOSS_ELEMENTS.get(self.boss_key, "dark")
        party_order = sorted(
            enumerate(self.party),
            key=lambda pair: (pair[1].spd, random.random()),
            reverse=True,
        )
        for idx, m in party_order:
            if not m.alive:
                m.pending_action = None
                continue
            action = m.pending_action or self._auto_action_for(m)
            m.pending_action = None
            kind, detail = action

            el_m = element_multiplier(m.element, boss_el)
            atk_mult = (1.30 if self.buff_atk_turns > 0 else 1.0) * el_m

            if kind == "guard":
                used_heal_or_buff = True
                m.guarding = True
                mp_gain = min(m.max_mp - m.mp, max(10, int(m.max_mp * 0.12)))
                m.mp += mp_gain
                line = f"{m.pet_name} は みをまもっている！（MP+{mp_gain}）"
                log_lines.append(line)
                last_hero_line = line
                continue

            if kind == "attack":
                crit = random.random() < m.crit_rate
                dmg = int(round(m.atk * atk_mult * random.uniform(0.92, 1.12) * (1.55 if crit else 1.0)))
                dmg = max(12, dmg)
                self.boss_hp = max(0, self.boss_hp - dmg)
                m.total_damage += dmg
                total_player_dmg += dmg
                mp_gain = min(m.max_mp - m.mp, 8)
                m.mp += mp_gain
                if dmg > top_dmg:
                    top_dmg = dmg
                    top_attacker_idx = idx
                tag = "かいしんの いちげき！ " if crit else ""
                fx = self._apply_boss_hit_effects(m, dmg)
                line = f"{m.pet_name} の こうげき！ {tag}{dmg:,} ダメージ！{fx}"
                log_lines.append(line)
                last_hero_line = line

            elif kind == "magic":
                spells: list[dict[str, object]] = list(RPG_JOBS[m.job_key]["spells"])  # type: ignore[arg-type]
                sp = next((s for s in spells if s["key"] == detail), spells[0])
                cost = int(sp["mp"])
                if m.mp < cost:
                    dmg = max(10, int(round(m.atk * atk_mult * 0.9)))
                    self.boss_hp = max(0, self.boss_hp - dmg)
                    m.total_damage += dmg
                    total_player_dmg += dmg
                    if dmg > top_dmg:
                        top_dmg = dmg
                        top_attacker_idx = idx
                    line = f"{m.pet_name} は MP不足のため通常攻撃！ {dmg:,} ダメージ！"
                    log_lines.append(line)
                    last_hero_line = line
                else:
                    m.mp -= cost
                    sp_kind = str(sp["kind"])
                    sp_name = str(sp["name"])
                    if sp_kind == "dmg":
                        crit = random.random() < (m.crit_rate + 0.08)
                        dmg = int(round(m.atk * atk_mult * float(sp["power"]) * random.uniform(0.95, 1.14) * (1.45 if crit else 1.0)))
                        self.boss_hp = max(0, self.boss_hp - dmg)
                        m.total_damage += dmg
                        total_player_dmg += dmg
                        if dmg > top_dmg:
                            top_dmg = dmg
                            top_attacker_idx = idx
                        fx = self._apply_boss_hit_effects(m, dmg)
                        line = f"{m.pet_name} の『{sp_name}』！ {dmg:,} の大ダメージ！{fx}"
                    elif sp_kind == "heal_self":
                        used_heal_or_buff = True
                        heal = max(30, int(round(m.max_hp * float(sp["power"]))))
                        m.hp = min(m.max_hp, m.hp + heal)
                        line = f"{m.pet_name} は『{sp_name}』を唱え HPが {heal} 回復！"
                    elif sp_kind == "heal_all":
                        used_heal_or_buff = True
                        healed = 0
                        for ally in self.party:
                            if ally.alive:
                                h = max(30, int(round(ally.max_hp * float(sp["power"]))))
                                ally.hp = min(ally.max_hp, ally.hp + h)
                                healed = max(healed, h)
                        line = f"{m.pet_name} の『{sp_name}』！ 味方全員のHPが大きく回復！"
                    elif sp_kind == "buff_def":
                        used_heal_or_buff = True
                        self.buff_def_turns = max(self.buff_def_turns, 2)
                        m.guarding = True
                        line = f"{m.pet_name} の『{sp_name}』！ 味方全体の防御力が上がった！"
                    else:
                        used_heal_or_buff = True
                        self.buff_atk_turns = max(self.buff_atk_turns, 2)
                        line = f"{m.pet_name} の『{sp_name}』！ 味方全体の攻撃力が上がった！"
                    log_lines.append(line)
                    last_hero_line = line

            elif kind == "item":
                item = RPG_SUPPLIES.get(detail)
                if item and m.supplies.get(detail, 0) > 0:
                    m.supplies[detail] -= 1
                    ikind = str(item["kind"])
                    iname = str(item["name"])
                    if ikind == "heal_self":
                        heal = max(40, int(round(m.max_hp * float(item["power"]))))
                        m.hp = min(m.max_hp, m.hp + heal)
                        line = f"{m.pet_name} は {iname} を使った！ HPが {heal} 回復！"
                    elif ikind == "mp_self":
                        gain = max(30, int(round(m.max_mp * float(item["power"]))))
                        m.mp = min(m.max_mp, m.mp + gain)
                        line = f"{m.pet_name} は {iname} を使った！ MPが {gain} 回復！"
                    else:
                        for ally in self.party:
                            if ally.alive:
                                ally.hp = min(ally.max_hp, ally.hp + int(round(ally.max_hp * float(item["power"]))))
                        line = f"{m.pet_name} は {iname} を使った！ 全員のHPが回復！"
                else:
                    line = f"{m.pet_name} は どうぐを使い切っていた！"
                log_lines.append(line)
                last_hero_line = line

            if self.boss_hp <= 0:
                break

        # 勝利判定
        if self.boss_hp <= 0:
            self.phase = "victory"
            msg1 = last_hero_line or f"{boss['name']} に とどめを さした！"
            msg2 = f"✨ {boss['name']} を たおした！ 勝利報酬を獲得！"
            self.last_messages = (msg1, msg2)
            return TurnOutcome(
                messages=self.last_messages,
                log_lines=log_lines,
                boss_hp_before=boss_hp_before,
                boss_hp_after=0,
                total_player_dmg=total_player_dmg,
                top_attacker_idx=top_attacker_idx,
                phase=self.phase,
            )

        # 2. ボスの反撃（スタン中は行動不能／火傷で火力低下／バリア吸収＆反射対応）
        skill_name, mult, is_aoe = random.choice(BOSS_SKILLS)
        boss_atk = int(round(int(boss["atk"]) * (0.85 if self.boss_burn_turns > 0 else 1.0)))
        alive_members = [m for m in self.party if m.alive]
        boss_line = ""
        if self.boss_stunned:
            self.boss_stunned = False
            boss_line = f"{boss['name']} は スタンして うごけない！"
            log_lines.append(boss_line)
        elif alive_members:
            targets = alive_members if is_aoe else [random.choice(alive_members)]
            damages: list[int] = []
            reflected_total = 0
            for t in targets:
                b_el_m = element_multiplier(boss_el, t.element)
                raw = boss_atk * mult * b_el_m * random.uniform(0.88, 1.15) - t.defense * 0.28
                if self.buff_def_turns > 0:
                    raw *= 0.65
                if t.guarding:
                    raw *= 0.50
                dmg = max(10, int(round(raw)))
                hp_dmg = dmg
                if t.barrier > 0:
                    ab = min(t.barrier, hp_dmg)
                    t.barrier -= ab
                    hp_dmg -= ab
                t.hp = max(0, t.hp - hp_dmg)
                damages.append(dmg)
                if t.reflect_rate > 0 and dmg > 0 and self.boss_hp > 0:
                    ref = max(8, int(round(dmg * t.reflect_rate)))
                    self.boss_hp = max(0, self.boss_hp - ref)
                    t.total_damage += ref
                    reflected_total += ref
            ref_tag = f"（反射 {reflected_total}）" if reflected_total > 0 else ""
            if is_aoe and len(targets) > 1:
                avg_d = sum(damages) // len(damages)
                boss_line = f"{boss['name']} の『{skill_name}』！ 全員に 約{avg_d} ダメージ！{ref_tag}"
            else:
                t0 = targets[0]
                ko = " （戦闘不能！）" if not t0.alive else ""
                boss_line = f"{boss['name']} の『{skill_name}』！ {t0.pet_name} に {damages[0]} ダメージ！{ko}{ref_tag}"
            log_lines.append(boss_line)

        # ターン終了時：リジェネ＆ボスの毒・火傷
        if self.boss_stun_cd > 0:
            self.boss_stun_cd -= 1
        for m in self.party:
            if m.alive and m.regen_ratio > 0 and m.hp < m.max_hp:
                rh = max(12, int(round(m.max_hp * m.regen_ratio)))
                m.hp = min(m.max_hp, m.hp + rh)
        if self.boss_hp > 0 and self.boss_poison_turns > 0:
            self.boss_poison_turns -= 1
            pd = max(25, int(round(self.boss_max_hp * 0.03)))
            self.boss_hp = max(0, self.boss_hp - pd)
            log_lines.append(f"猛毒ダメージ！ {boss['name']} に {pd:,} ダメージ！")
        if self.boss_hp > 0 and self.boss_burn_turns > 0:
            self.boss_burn_turns -= 1
            bd = max(20, int(round(self.boss_max_hp * 0.025)))
            self.boss_hp = max(0, self.boss_hp - bd)
            log_lines.append(f"火傷ダメージ！ {boss['name']} に {bd:,} ダメージ！")

        if self.boss_hp <= 0:
            self.phase = "victory"
            msg1 = boss_line or last_hero_line or f"{boss['name']} に とどめを さした！"
            msg2 = f"✨ {boss['name']} を たおした！ 勝利報酬を獲得！"
            self.last_messages = (msg1, msg2)
            return TurnOutcome(
                messages=self.last_messages,
                log_lines=log_lines,
                boss_hp_before=boss_hp_before,
                boss_hp_after=0,
                total_player_dmg=total_player_dmg,
                top_attacker_idx=top_attacker_idx,
                phase=self.phase,
            )

        if self.buff_atk_turns > 0:
            self.buff_atk_turns -= 1
        if self.buff_def_turns > 0:
            self.buff_def_turns -= 1

        # 全滅判定
        if not any(m.alive for m in self.party):
            self.phase = "defeat"
            msg1 = boss_line or f"{boss['name']} の 猛攻！"
            msg2 = "パーティは ぜんめつしてしまった…… また挑戦しよう！"
        else:
            msg1 = last_hero_line or f"ターン {self.turn} の攻防！"
            msg2 = boss_line or "次のコマンドを選んでください！"

        self.last_messages = (msg1, msg2)
        if used_heal_or_buff and total_player_dmg <= 0:
            motion_kind = "heal_buff"
        elif is_aoe and (self.phase == "defeat" or random.random() < 0.55):
            motion_kind = "boss_skill"
        elif total_player_dmg > 0:
            motion_kind = "attack"
        else:
            motion_kind = "heal_buff" if used_heal_or_buff else "boss_skill"

        return TurnOutcome(
            messages=self.last_messages,
            log_lines=log_lines,
            boss_hp_before=boss_hp_before,
            boss_hp_after=self.boss_hp,
            total_player_dmg=total_player_dmg,
            top_attacker_idx=top_attacker_idx,
            phase=self.phase,
            motion_kind=motion_kind,
        )


# ==============================================================================
# RPG画面レンダラー（添付スクショ準拠デザイン・メモリキャッシュ付き）
# ==============================================================================
_CACHED_BASE: Image.Image | None = None
_CACHED_PORTRAITS: dict[str, Image.Image] | None = None
_CACHED_MOTIONS: dict[str, list[Image.Image]] = {}
_FONT_CACHE: dict[int, ImageFont.FreeTypeFont] = {}


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return load_font(FONT_BOLD_PATH, size)


def _get_base_assets() -> tuple[Image.Image, dict[str, Image.Image]]:
    global _CACHED_BASE, _CACHED_PORTRAITS
    if _CACHED_BASE is not None and _CACHED_PORTRAITS is not None:
        return _CACHED_BASE, _CACHED_PORTRAITS

    if BASE_SCENE_FILE.exists():
        base = Image.open(BASE_SCENE_FILE).convert("RGBA").resize((W, H), Image.Resampling.LANCZOS)
        portraits = {
            "dog": base.crop((32, 524, 86, 578)),
            "cat": base.crop((284, 524, 338, 578)),
            "owl": base.crop((534, 524, 588, 578)),
            "fox": base.crop((784, 524, 838, 578)),
        }
    else:
        base = Image.new("RGBA", (W, H), (16, 20, 52, 255))
        blank = Image.new("RGBA", (54, 54), (36, 44, 88, 255))
        portraits = {"dog": blank, "cat": blank, "owl": blank, "fox": blank}

    _CACHED_BASE = base
    _CACHED_PORTRAITS = portraits
    return base, portraits


def _draw_bar(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    ratio: float,
    color_hi: tuple[int, int, int],
    color_lo: tuple[int, int, int],
) -> None:
    x0, y0, x1, y1 = box
    r = max(0.0, min(1.0, ratio))
    draw.rounded_rectangle((x0, y0, x1, y1), radius=3, fill=(10, 14, 34, 255), outline=(232, 202, 128, 255), width=2)
    ix0, iy0, ix1, iy1 = x0 + 2, y0 + 2, x1 - 2, y1 - 2
    if r > 0 and ix1 > ix0:
        fw = max(2, int((ix1 - ix0) * r))
        draw.rounded_rectangle((ix0, iy0, ix0 + fw, iy1), radius=2, fill=(*color_lo, 255))
        mid_y = iy0 + max(1, (iy1 - iy0) // 2)
        draw.rounded_rectangle((ix0, iy0, ix0 + fw, mid_y), radius=2, fill=(*color_hi, 255))


def _render_frame(
    session: RpgBattleSession,
    *,
    boss_hp_override: int | None = None,
    hit_effect: float = 0.0,
    damage_text: str | None = None,
    attacker_idx: int | None = None,
    messages_override: tuple[str, str] | None = None,
) -> Image.Image:
    base, portraits = _get_base_assets()
    img = base.copy()
    boss = session.boss_info
    boss_hp = session.boss_hp if boss_hp_override is None else boss_hp_override
    solo = session.mode == "solo"

    # 被弾シェイク＆斬撃エフェクト
    if hit_effect > 0:
        boss_box = (480, 12, 1140, 390)
        boss_crop = img.crop(boss_box)
        if 0.15 < hit_effect < 0.6:
            white = Image.new("RGBA", boss_crop.size, (255, 245, 220, 115))
            boss_crop = Image.alpha_composite(boss_crop, white)
        shake = int(math.sin(hit_effect * math.pi * 6) * 10)
        img.paste(boss_crop, (boss_box[0] + shake, boss_box[1]))

        fx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fx)
        bx, by = 830, 210
        prog = min(1.0, hit_effect)
        x1, y1 = bx - 140, by - 105
        x2, y2 = int(x1 + 280 * prog), int(y1 + 215 * prog)
        fd.line((x1, y1, x2, y2), fill=(255, 236, 138, 245), width=16)
        fd.line((x1, y1, x2, y2), fill=(255, 255, 255, 255), width=7)
        rr = int(35 + 125 * prog)
        al = int(235 * (1.0 - prog * 0.7))
        fd.ellipse((bx - rr, by - rr, bx + rr, by + rr), outline=(255, 224, 132, al), width=6)
        img.alpha_composite(fx.filter(ImageFilter.GaussianBlur(2)))
        img.alpha_composite(fx)

        if damage_text:
            d_txt = ImageDraw.Draw(img)
            dy = int(170 - 44 * prog)
            f_dmg = _font(56)
            d_txt.text((bx + 4, dy + 4), damage_text, font=f_dmg, fill=(18, 8, 30, 245), anchor="mm")
            d_txt.text((bx, dy), damage_text, font=f_dmg, fill=(255, 236, 92, 255), anchor="mm")

    # ソロ時は先頭ヒーローに柔らかな黄金オーラ
    if solo:
        aura = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ad = ImageDraw.Draw(aura)
        ad.ellipse((24, 278, 260, 504), outline=(255, 228, 128, 190), width=5)
        img.alpha_composite(aura.filter(ImageFilter.GaussianBlur(4)))

    # 攻撃中キャラのハイライト
    char_centers = [(140, 395), (345, 405), (560, 410), (795, 415)]
    if attacker_idx is not None and 0 <= attacker_idx < 4 and hit_effect > 0:
        cx, cy = char_centers[attacker_idx]
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse((cx - 95, cy - 85, cx + 95, cy + 85), outline=(255, 232, 132, 210), width=6)
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(4)))

    d = ImageDraw.Draw(img)

    # 1. 左上ボスHUD
    d.rectangle((124, 18, 286, 44), fill=(*NAVY, 255))
    d.text((205, 31), str(boss["badge"]), font=_font(20), fill=(255, 244, 198, 255), anchor="mm")
    d.rectangle((42, 48, 434, 86), fill=(*NAVY, 255))
    d.rectangle((106, 86, 434, 118), fill=(*NAVY, 255))
    d.text((88, 68), str(boss["name"]), font=_font(21), fill=(255, 255, 255, 255), anchor="lm")
    d.text((422, 68), str(boss["level_text"]), font=_font(19), fill=(255, 236, 162, 255), anchor="rm")
    d.text((112, 101), "HP", font=_font(17), fill=(255, 232, 138, 255), anchor="lm")
    hp_ratio = boss_hp / max(1, session.boss_max_hp)
    hp_hi = (98, 242, 132) if hp_ratio > 0.35 else (255, 118, 98)
    hp_lo = (36, 178, 82) if hp_ratio > 0.35 else (204, 42, 42)
    _draw_bar(d, (148, 92, 424, 110), hp_ratio, hp_hi, hp_lo)

    # 右上モード表示バッジ
    if solo:
        mode_text = f"ソロ専用 / T.{max(1, session.turn)}"
    elif session.phase == "lobby":
        mode_text = f"募集中 ({len(session.party)}/4人)"
    else:
        mode_text = f"協力マルチ ({len(session.party)}/4人) T.{max(1, session.turn)}"
    d.rounded_rectangle((1000, 16, 1260, 52), radius=7, fill=(12, 16, 44, 238), outline=(244, 212, 124, 255), width=3)
    d.text((1130, 34), mode_text, font=_font(16), fill=(255, 244, 196, 255), anchor="mm")

    # 2. コマンドメニューカーソル
    d.rectangle((1036, 378, 1066, 574), fill=(*NAVY, 255))
    cmd_ys = (398, 436, 474, 512, 550)
    cy = cmd_ys[max(0, min(4, session.selected_cmd))]
    hl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hl)
    hd.rounded_rectangle((1034, cy - 16, 1254, cy + 17), radius=5, fill=(92, 122, 224, 82), outline=(255, 232, 132, 180), width=2)
    img.alpha_composite(hl)
    d = ImageDraw.Draw(img)
    d.polygon([(1042, cy - 9), (1042, cy + 9), (1059, cy)], fill=(255, 244, 176, 255))

    # 3. パーティ4枠ステータスカード
    card_boxes = [
        (30, 520, 260, 582),
        (282, 520, 512, 582),
        (532, 520, 762, 582),
        (782, 520, 1012, 582),
    ]
    for i, (x0, y0, x1, y1) in enumerate(card_boxes):
        member = session.party[i] if i < len(session.party) else None
        d.rectangle((x0, y0, x1, y1), fill=(*NAVY, 255))
        if member is None:
            empty_txt = "― 空き枠 ―" if not solo else "― ソロ挑戦中 ―"
            d.text(((x0 + x1) // 2, (y0 + y1) // 2), empty_txt, font=_font(15), fill=(116, 130, 172, 255), anchor="mm")
            continue

        port = portraits.get(member.portrait_species, portraits["dog"]).resize((50, 50), Image.Resampling.LANCZOS)
        img.paste(port, (x0 + 3, y0 + 6))
        d = ImageDraw.Draw(img)

        tx = x0 + 58
        short_name = member.pet_name[:6]
        title = f"{short_name}({member.job_name})"
        name_col = (255, 255, 255, 255) if member.alive else (160, 100, 105, 255)
        d.text((tx, y0 + 13), title, font=_font(13), fill=name_col, anchor="lm")
        d.text((x1 - 4, y0 + 13), f"Lv.{member.level}", font=_font(13), fill=(255, 236, 162, 255), anchor="rm")

        # HP
        d.text((tx, y0 + 33), "HP", font=_font(12), fill=(154, 245, 174, 255), anchor="lm")
        m_hp_r = member.hp / max(1, member.max_hp)
        m_hi = (98, 242, 132) if m_hp_r > 0.35 else (255, 118, 98)
        m_lo = (34, 176, 82) if m_hp_r > 0.35 else (204, 42, 42)
        _draw_bar(d, (tx + 22, y0 + 27, x1 - 4, y0 + 39), m_hp_r, m_hi, m_lo)

        # MP
        d.text((tx, y0 + 52), "MP", font=_font(12), fill=(138, 212, 255, 255), anchor="lm")
        _draw_bar(d, (tx + 22, y0 + 46, x1 - 58, y0 + 58), member.mp / max(1, member.max_mp), (102, 206, 255), (36, 128, 224))
        d.text((x1 - 4, y0 + 52), f"{member.mp}/{member.max_mp}", font=_font(11), fill=(230, 244, 255, 255), anchor="rm")

    # 4. 下部メッセージウィンドウ
    msgs = messages_override or session.last_messages
    d.rectangle((56, 610, 1170, 680), fill=(*NAVY, 255))
    d.text((74, 631), msgs[0][:44], font=_font(22), fill=(255, 255, 255, 255), anchor="lm")
    d.text((74, 664), msgs[1][:44], font=_font(22), fill=(255, 246, 212, 255), anchor="lm")

    return img


def render_rpg_battle_png(session: RpgBattleSession) -> bytes:
    """現在のRPGバトル画面をPNGバイト列で返す（高速圧縮）。"""
    img = _render_frame(session).resize((960, 540), Image.Resampling.BILINEAR).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


def _get_motion_frames(kind: str) -> list[Image.Image] | None:
    """assets/battle/motions/{kind}.gif のフレームをキャッシュ読み込みする（欠損時はNone）。"""
    if kind in _CACHED_MOTIONS:
        return _CACHED_MOTIONS[kind]
    path = MOTIONS_DIR / f"{kind}.gif"
    if not path.exists():
        return None
    try:
        with Image.open(path) as gif:
            frames = [fr.convert("RGBA") for fr in ImageSequence.Iterator(gif)]
        if frames:
            _CACHED_MOTIONS[kind] = frames
            return frames
    except Exception:
        return None
    return None


def _draw_rpg_box(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], radius: int = 5) -> None:
    d.rounded_rectangle(box, radius=radius, fill=(*NAVY, 245), outline=(244, 212, 124, 255), width=2)


def _overlay_motion_hud(
    frame: Image.Image,
    portraits: dict[str, Image.Image],
    session: RpgBattleSession,
    *,
    boss_hp: int,
    messages: tuple[str, str],
) -> Image.Image:
    """720x405 モーションフレームの上にリアルタイムのボスHP・パーティHP/MP・メッセージ欄を合成する。"""
    img = frame.copy()
    mw, mh = img.size
    sx_r, sy_r = mw / 1280.0, mh / 720.0
    sx = lambda v: int(round(v * sx_r))
    sy = lambda v: int(round(v * sy_r))
    d = ImageDraw.Draw(img)
    boss = session.boss_info
    solo = session.mode == "solo"

    # 1. 左上ボスHUD
    _draw_rpg_box(d, (sx(28), sy(34), sx(448), sy(128)), radius=6)
    _draw_rpg_box(d, (sx(118), sy(12), sx(292), sy(46)), radius=4)
    d.text((sx(205), sy(29)), str(boss["badge"]), font=_font(12), fill=(255, 244, 198, 255), anchor="mm")
    d.text((sx(54), sy(68)), str(boss["name"]), font=_font(12), fill=(255, 255, 255, 255), anchor="lm")
    d.text((sx(432), sy(68)), str(boss["level_text"]), font=_font(11), fill=(255, 236, 162, 255), anchor="rm")
    d.text((sx(54), sy(102)), "HP", font=_font(10), fill=(255, 232, 138, 255), anchor="lm")
    r_b = boss_hp / max(1, session.boss_max_hp)
    b_hi = (98, 242, 132) if r_b > 0.35 else (255, 118, 98)
    b_lo = (36, 178, 82) if r_b > 0.35 else (204, 42, 42)
    _draw_bar(d, (sx(90), sy(94), sx(430), sy(110)), r_b, b_hi, b_lo)

    # 2. パーティ4枠ステータスカード
    card_xs = (26, 278, 528, 778)
    for i in range(4):
        x0, y0, x1, y1 = sx(card_xs[i]), sy(514), sx(card_xs[i] + 236), sy(586)
        _draw_rpg_box(d, (x0, y0, x1, y1), radius=4)
        member = session.party[i] if i < len(session.party) else None
        if member is None:
            empty_txt = "― 空き枠 ―" if not solo else "― ソロ ―"
            d.text(((x0 + x1) // 2, (y0 + y1) // 2), empty_txt, font=_font(9), fill=(116, 130, 172, 255), anchor="mm")
            continue

        port = portraits.get(member.portrait_species, portraits["dog"]).resize((sx(48), sy(48)), Image.Resampling.BILINEAR)
        img.paste(port, (x0 + 3, y0 + 5))
        d = ImageDraw.Draw(img)
        tx = x0 + sx(56)
        short_name = member.pet_name[:5]
        name_col = (255, 255, 255, 255) if member.alive else (160, 100, 105, 255)
        d.text((tx, y0 + sy(16)), f"{short_name}({member.job_name})", font=_font(8), fill=name_col, anchor="lm")
        d.text((x1 - 4, y0 + sy(16)), f"Lv.{member.level}", font=_font(8), fill=(255, 236, 162, 255), anchor="rm")
        d.text((tx, y0 + sy(36)), "HP", font=_font(7), fill=(154, 245, 174, 255), anchor="lm")
        m_r = member.hp / max(1, member.max_hp)
        m_hi = (98, 242, 132) if m_r > 0.35 else (255, 118, 98)
        m_lo = (34, 176, 82) if m_r > 0.35 else (204, 42, 42)
        _draw_bar(d, (tx + 14, y0 + sy(31), x1 - 4, y0 + sy(41)), m_r, m_hi, m_lo)
        d.text((tx, y0 + sy(55)), "MP", font=_font(7), fill=(138, 212, 255, 255), anchor="lm")
        _draw_bar(d, (tx + 14, y0 + sy(50), x1 - 36, y0 + sy(60)), member.mp / max(1, member.max_mp), (102, 206, 255), (36, 128, 224))
        d.text((x1 - 4, y0 + sy(55)), f"{member.mp}/{member.max_mp}", font=_font(7), fill=(230, 244, 255, 255), anchor="rm")

    # 3. 下部メッセージウィンドウ
    _draw_rpg_box(d, (sx(34), sy(598), sx(1246), sy(694)), radius=6)
    d.text((sx(64), sy(630)), messages[0][:40], font=_font(13), fill=(255, 255, 255, 255), anchor="lm")
    d.text((sx(64), sy(664)), messages[1][:40], font=_font(13), fill=(255, 246, 212, 255), anchor="lm")
    d.polygon([(sx(1206), sy(668)), (sx(1224), sy(668)), (sx(1215), sy(682))], fill=(255, 226, 126, 255))

    return img.convert("P", palette=Image.Palette.ADAPTIVE, colors=128)


def render_rpg_turn_gif(session: RpgBattleSession, outcome: TurnOutcome) -> bytes:
    """行動に応じたバトルモーションGIF＋リアルタイムRPG UIを生成する（安全フォールバック付き）。"""
    try:
        motion_frames = _get_motion_frames(outcome.motion_kind)
        if motion_frames:
            _, portraits = _get_base_assets()
            hp0 = outcome.boss_hp_before
            hp1 = outcome.boss_hp_after
            total = len(motion_frames)
            out_frames: list[Image.Image] = []
            for idx, base_fr in enumerate(motion_frames):
                prog = min(1.0, max(0.0, (idx - 2) / max(1, total - 4)))
                cur_hp = int(round(hp0 + (hp1 - hp0) * prog))
                out_frames.append(
                    _overlay_motion_hud(
                        base_fr,
                        portraits,
                        session,
                        boss_hp=cur_hp,
                        messages=outcome.messages,
                    )
                )
            buf = io.BytesIO()
            out_frames[0].save(
                buf,
                format="GIF",
                save_all=True,
                append_images=out_frames[1:],
                duration=150,
                loop=0,
            )
            return buf.getvalue()
    except Exception:
        pass

    # フォールバック（モーション素材がない場合は従来の静止画ベースGIF）
    if outcome.total_player_dmg <= 0:
        return render_rpg_battle_png(session)

    frames: list[Image.Image] = []
    hp0 = outcome.boss_hp_before
    hp1 = outcome.boss_hp_after
    hp_mid = hp1 + (hp0 - hp1) // 2
    hp_steps = (hp0, hp0, hp_mid, hp1, hp1, hp1)
    fx_steps = (0.0, 0.25, 0.55, 0.85, 0.0, 0.0)
    dmg_label = f"-{outcome.total_player_dmg:,}!"

    for i in range(6):
        fr = _render_frame(
            session,
            boss_hp_override=hp_steps[i],
            hit_effect=fx_steps[i],
            damage_text=dmg_label if 1 <= i <= 3 else None,
            attacker_idx=outcome.top_attacker_idx if 1 <= i <= 3 else None,
            messages_override=outcome.messages,
        )
        fr_small = fr.resize((854, 480), Image.Resampling.BILINEAR).convert("P", palette=Image.Palette.ADAPTIVE, colors=128)
        frames.append(fr_small)

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=[180, 120, 120, 140, 260, 650],
        loop=0,
    )
    return buf.getvalue()
