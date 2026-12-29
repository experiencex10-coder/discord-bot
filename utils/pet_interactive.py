"""りすモン：リアルタイム読み合いPvP・インタラクティブ階層ダンジョン・素材クラフトロジック。"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from utils.pet_adventure import (
    DUNGEONS,
    ITEMS,
    CombatStats,
    compute_combat_stats,
)
from utils.pets import Pet

# ==============================================================================
# 1. リアルタイム読み合いコマンド対戦（PvP）
# ==============================================================================
PVP_MOVES: dict[str, dict[str, str]] = {
    "attack": {"name": "たたかう", "emoji": "⚔️", "hint": "SP+35 / かいひに強い・ぼうぎょに弱い"},
    "special": {"name": "ひっさつ", "emoji": "✨", "hint": "SP50消費 / ぼうぎょ貫通・かいひに弱い"},
    "guard": {"name": "ぼうぎょ", "emoji": "🛡️", "hint": "SP+25 / 支援技発動＆反撃・ひっさつに弱い"},
    "evade": {"name": "かいひ", "emoji": "💨", "hint": "SP+20 / ひっさつを完全回避＆反撃・たたかうに弱い"},
}

DUNGEON_BOSS_SKILLS: tuple[str, ...] = (
    "カレイドスコープ・フォース",
    "星屑の終焉・エクリプスノヴァ",
    "時空断絶・クロノスブレイド",
    "創世の審判・ジェネシスレイ",
)


@dataclass
class PvpFighter:
    user_id: int
    owner_name: str
    pet: Pet
    stats: CombatStats
    hp: int
    max_hp: int
    sp: int = 25
    pending_move: str | None = None
    barrier: int = 0
    poison_turns: int = 0
    burn_turns: int = 0
    stunned: bool = False
    stun_cd: int = 0


@dataclass
class InteractivePvpSession:
    guild_id: int
    challenger: PvpFighter
    opponent: PvpFighter
    battle_time: bool = False
    turn: int = 0
    finished: bool = False
    winner_id: int | None = None
    last_logs: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    @classmethod
    def create(
        cls,
        guild_id: int,
        challenger_id: int,
        challenger_name: str,
        pet_a: Pet,
        equip_a: str | None,
        opponent_id: int,
        opponent_name: str,
        pet_b: Pet,
        equip_b: str | None,
        *,
        battle_time: bool = False,
        job_a: str | None = None,
        job_lv_a: int = 1,
        job_b: str | None = None,
        job_lv_b: int = 1,
        equipped_skills_a: dict[str, int] | list[str] | None = None,
        equipped_skills_b: dict[str, int] | list[str] | None = None,
    ) -> InteractivePvpSession:
        sa = compute_combat_stats(
            pet_a, equipped_key=equip_a, job_key=job_a, job_level=job_lv_a, equipped_skills=equipped_skills_a
        )
        sb = compute_combat_stats(
            pet_b, equipped_key=equip_b, job_key=job_b, job_level=job_lv_b, equipped_skills=equipped_skills_b
        )
        hp_a = int(round(sa.max_hp * 1.45))
        hp_b = int(round(sb.max_hp * 1.45))
        bar_a = int(round(hp_a * sa.barrier_ratio))
        bar_b = int(round(hp_b * sb.barrier_ratio))
        fa = PvpFighter(challenger_id, challenger_name, pet_a, sa, hp_a, hp_a, barrier=bar_a)
        fb = PvpFighter(opponent_id, opponent_name, pet_b, sb, hp_b, hp_b, barrier=bar_b)
        init_logs = ["⚔️ コマンド読み合いバトル開始！両者コマンドを選んでください！"]
        if bar_a > 0:
            init_logs.append(f"🔰 {pet_a.name} は開幕バリア（耐久 {bar_a}）を展開！")
        if bar_b > 0:
            init_logs.append(f"🔰 {pet_b.name} は開幕バリア（耐久 {bar_b}）を展開！")
        return cls(
            guild_id=guild_id,
            challenger=fa,
            opponent=fb,
            battle_time=battle_time,
            last_logs=init_logs,
        )

    def fighter_for(self, user_id: int) -> PvpFighter | None:
        if user_id == self.challenger.user_id:
            return self.challenger
        if user_id == self.opponent.user_id:
            return self.opponent
        return None

    def both_ready(self) -> bool:
        return self.challenger.pending_move is not None and self.opponent.pending_move is not None

    def _base_dmg(self, atk_f: PvpFighter, def_f: PvpFighter, mult: float) -> tuple[int, bool]:
        crit = random.random() < atk_f.stats.crit_rate
        atk_val = atk_f.stats.atk * (0.82 if atk_f.burn_turns > 0 else 1.0)
        raw = (atk_val * 1.35 * mult - def_f.stats.defense * 0.42) * random.uniform(0.92, 1.12)
        if crit:
            raw *= 1.45
        return max(10, int(round(raw))), crit

    def _apply_hit_effects(self, atk_f: PvpFighter, def_f: PvpFighter, dmg: int) -> str:
        """バリア吸収・吸血・反射・状態異常付与を適用して短い注釈文字列を返す。"""
        notes: list[str] = []
        hp_dmg = dmg
        if def_f.barrier > 0:
            ab = min(def_f.barrier, hp_dmg)
            def_f.barrier -= ab
            hp_dmg -= ab
            notes.append(f"🔰障壁-{ab}")
        def_f.hp = max(0, def_f.hp - hp_dmg)

        if atk_f.stats.lifesteal_rate > 0 and dmg > 0:
            drain = max(6, int(round(dmg * atk_f.stats.lifesteal_rate)))
            atk_f.hp = min(atk_f.max_hp, atk_f.hp + drain)
            notes.append(f"🩸吸血+{drain}")
        if def_f.stats.reflect_rate > 0 and dmg > 0 and def_f.hp > 0:
            ref = max(5, int(round(dmg * def_f.stats.reflect_rate)))
            atk_f.hp = max(0, atk_f.hp - ref)
            notes.append(f"🪞反射-{ref}")
        if def_f.hp > 0:
            res = def_f.stats.status_resist
            if atk_f.stats.poison_chance > 0 and def_f.poison_turns <= 0 and random.random() < atk_f.stats.poison_chance * (1.0 - res):
                def_f.poison_turns = 3
                notes.append("☠️猛毒")
            if atk_f.stats.burn_chance > 0 and def_f.burn_turns <= 0 and random.random() < atk_f.stats.burn_chance * (1.0 - res):
                def_f.burn_turns = 3
                notes.append("🔥火傷")
            if atk_f.stats.stun_chance > 0 and not def_f.stunned and def_f.stun_cd <= 0 and random.random() < atk_f.stats.stun_chance * (1.0 - res):
                def_f.stunned = True
                def_f.stun_cd = 2
                notes.append("⚡スタン")
        return f"（{' / '.join(notes)}）" if notes else ""

    def resolve_turn(self) -> list[str]:
        self.turn += 1
        a, b = self.challenger, self.opponent
        ma = a.pending_move or "attack"
        mb = b.pending_move or "attack"
        a.pending_move = None
        b.pending_move = None

        # SP不足のひっさつは自動的にたたかうへフォールバック
        if ma == "special" and a.sp < 50:
            ma = "attack"
        if mb == "special" and b.sp < 50:
            mb = "attack"

        logs: list[str] = [
            f"【ターン {self.turn}】 {a.pet.name}: {PVP_MOVES[ma]['emoji']}**{PVP_MOVES[ma]['name']}**  vs  "
            f"{b.pet.name}: {PVP_MOVES[mb]['emoji']}**{PVP_MOVES[mb]['name']}**"
        ]

        # SP消費・回復
        for f, mv in ((a, ma), (b, mb)):
            if mv == "special":
                f.sp = max(0, f.sp - 50)
            elif mv == "attack":
                f.sp = min(100, f.sp + 35)
            elif mv == "guard":
                f.sp = min(100, f.sp + 25)
            elif mv == "evade":
                f.sp = min(100, f.sp + 20)

        # 行動順（素早さ優先）
        order = [(a, ma, b, mb), (b, mb, a, ma)]
        if b.stats.spd > a.stats.spd or (b.stats.spd == a.stats.spd and random.random() < 0.5):
            order.reverse()

        for atk_f, atk_m, def_f, def_m in order:
            if atk_f.hp <= 0 or def_f.hp <= 0:
                break
            if atk_f.stunned:
                atk_f.stunned = False
                logs.append(f"⚡ **{atk_f.pet.name}** はスタンして動けない！")
                continue

            if atk_m == "attack":
                if def_m == "guard":
                    dmg, _ = self._base_dmg(atk_f, def_f, 0.30)
                    counter, _ = self._base_dmg(def_f, atk_f, 0.72)
                    def_f.hp = max(0, def_f.hp - dmg)
                    atk_f.hp = max(0, atk_f.hp - counter)
                    sup = def_f.stats.support_skill_name
                    heal_bonus = max(8, int(round(def_f.max_hp * 0.06)))
                    def_f.hp = min(def_f.max_hp, def_f.hp + heal_bonus)
                    logs.append(
                        f"🛡️ **読み勝ち！** {def_f.pet.name} の『**{sup}**』で攻撃を弾き（-{dmg}/回復+{heal_bonus}）、反撃で **{counter}** ダメージ！"
                    )
                elif def_m == "evade":
                    dmg, crit = self._base_dmg(atk_f, def_f, 1.35)
                    note = self._apply_hit_effects(atk_f, def_f, dmg)
                    tag = "💥会心！" if crit else "🎯回避狩り！"
                    logs.append(f"⚔️ {tag} {atk_f.pet.name} の攻撃が回避を捉え **{dmg}** ダメージ！{note}")
                else:
                    dmg, crit = self._base_dmg(atk_f, def_f, 1.0)
                    note = self._apply_hit_effects(atk_f, def_f, dmg)
                    tag = "💥会心！" if crit else ""
                    logs.append(f"⚔️ {atk_f.pet.name} の攻撃！ {tag}**{dmg}** ダメージ！{note}")

            elif atk_m == "special":
                sk_name = atk_f.stats.skill_name
                sk_emoji = atk_f.stats.skill_emoji
                if def_m == "evade":
                    counter, _ = self._base_dmg(def_f, atk_f, 0.95)
                    atk_f.hp = max(0, atk_f.hp - counter)
                    logs.append(
                        f"💨 **見切り成功！** {def_f.pet.name} は『{sk_name}』を完全回避し、カウンターで **{counter}** ダメージ！"
                    )
                elif def_m == "guard":
                    dmg, crit = self._base_dmg(atk_f, def_f, 1.75)
                    note = self._apply_hit_effects(atk_f, def_f, dmg)
                    logs.append(
                        f"{sk_emoji} **防御貫通！** {atk_f.pet.name} の『{sk_name}』がガードを粉砕し **{dmg}** 大ダメージ！{note}"
                    )
                else:
                    dmg, crit = self._base_dmg(atk_f, def_f, 1.55)
                    note = self._apply_hit_effects(atk_f, def_f, dmg)
                    tag = "💥会心！" if crit else ""
                    logs.append(f"{sk_emoji} {atk_f.pet.name} の必殺技『{sk_name}』！ {tag}**{dmg}** 大ダメージ！{note}")

        if ma in ("guard", "evade") and mb in ("guard", "evade"):
            extra = []
            for f, mv in ((a, ma), (b, mb)):
                if mv == "guard":
                    heal = max(10, int(round(f.max_hp * 0.08)))
                    f.hp = min(f.max_hp, f.hp + heal)
                    extra.append(f"{f.pet.name}は『{f.stats.support_skill_name}』（HP+{heal}）")
            if extra:
                logs.append("✨ " + " ／ ".join(extra) + " を発動し、SPを溜めた！")
            else:
                logs.append("👀 お互いに様子をうかがい、必殺ゲージ（SP）を溜めた！")

        # ターン終了時：リジェネ＆毒・火傷
        for f in (a, b):
            if f.hp <= 0:
                continue
            if f.stun_cd > 0:
                f.stun_cd -= 1
            if f.stats.regen_ratio > 0 and f.hp < f.max_hp:
                rh = max(6, int(round(f.max_hp * f.stats.regen_ratio)))
                f.hp = min(f.max_hp, f.hp + rh)
                logs.append(f"💚 {f.pet.name} のリジェネ（HP+{rh}）")
            if f.poison_turns > 0:
                f.poison_turns -= 1
                pd = max(8, int(round(f.max_hp * 0.055)))
                f.hp = max(0, f.hp - pd)
                logs.append(f"☠️ {f.pet.name} は猛毒で **{pd}** ダメージ！")
            if f.burn_turns > 0 and f.hp > 0:
                f.burn_turns -= 1
                bd = max(6, int(round(f.max_hp * 0.045)))
                f.hp = max(0, f.hp - bd)
                logs.append(f"🔥 {f.pet.name} は火傷で **{bd}** ダメージ！")

        # 決着判定
        if a.hp <= 0 and b.hp <= 0:
            self.finished = True
            self.winner_id = a.user_id if a.stats.spd >= b.stats.spd else b.user_id
        elif b.hp <= 0:
            self.finished = True
            self.winner_id = a.user_id
        elif a.hp <= 0:
            self.finished = True
            self.winner_id = b.user_id
        elif self.turn >= 15:
            self.finished = True
            ra = a.hp / max(1, a.max_hp)
            rb = b.hp / max(1, b.max_hp)
            self.winner_id = a.user_id if ra >= rb else b.user_id
            logs.append("⏱️ 15ターン経過！残りHP割合で判定決着！")

        self.last_logs = logs
        return logs


# ==============================================================================
# 2. インタラクティブ階層ダンジョン探索
# ==============================================================================
@dataclass
class DungeonBranch:
    key: str
    label: str
    emoji: str
    kind: str  # "battle_normal", "battle_elite", "treasure", "spring", "altar"
    desc: str


@dataclass
class DungeonEnemy:
    name: str
    emoji: str
    hp: int
    max_hp: int
    atk: int
    defense: int
    is_boss: bool = False
    is_elite: bool = False
    poison_turns: int = 0
    burn_turns: int = 0
    stunned: bool = False
    stun_cd: int = 0


@dataclass
class DungeonExploreSession:
    guild_id: int
    user_id: int
    pet: Pet
    stats: CombatStats
    dungeon_key: str
    battle_time: bool
    hp: int
    max_hp: int
    sp: int = 35
    atk_buff: float = 1.0
    barrier: int = 0
    floor: int = 1  # 1 -> 2 -> 3 (Boss)
    state: str = "choose_path"  # "choose_path", "combat", "cleared", "defeated", "fled"
    branches: list[DungeonBranch] = field(default_factory=list)
    enemy: DungeonEnemy | None = None
    logs: list[str] = field(default_factory=list)
    bonus_xp: int = 0
    bonus_food: int = 0
    bonus_drops: list[tuple[str, int]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    @property
    def dungeon_info(self) -> dict:
        return DUNGEONS[self.dungeon_key]

    @classmethod
    def create(
        cls,
        guild_id: int,
        user_id: int,
        pet: Pet,
        dungeon_key: str,
        *,
        equipped_key: str | None = None,
        battle_time: bool = False,
        job_key: str | None = None,
        job_level: int = 1,
        equipped_skills: dict[str, int] | list[str] | None = None,
    ) -> DungeonExploreSession:
        stats = compute_combat_stats(
            pet, equipped_key=equipped_key, job_key=job_key, job_level=job_level, equipped_skills=equipped_skills
        )
        max_hp = int(round(stats.max_hp * 1.4))
        init_barrier = int(round(max_hp * stats.barrier_ratio))
        s = cls(
            guild_id=guild_id,
            user_id=user_id,
            pet=pet,
            stats=stats,
            dungeon_key=dungeon_key,
            battle_time=battle_time,
            hp=max_hp,
            max_hp=max_hp,
            barrier=init_barrier,
        )
        s.roll_branches()
        s.logs = [f"🧭 {s.dungeon_info['name']} の探索を開始した！ 進む道を選んでください。"]
        if init_barrier > 0:
            s.logs.append(f"🔰 開幕スキルにより障壁バリア（耐久 {init_barrier}）を展開！")
        return s

    def roll_branches(self) -> None:
        if self.floor >= 3:
            self.branches = []
            self._spawn_boss()
            return
        pool = [
            DungeonBranch("normal", "魔物の気配がする道", "⚔️", "battle_normal", "標準の敵と戦闘・素材獲得"),
            DungeonBranch("elite", "強敵の気配がする道", "🔥", "battle_elite", "強敵戦・素材+1＆成長ボーナス"),
            DungeonBranch("treasure", "輝く宝箱の部屋", "🎁", "treasure", "素材や育成アイテムを発見"),
            DungeonBranch("spring", "癒やしの泉", "⛲", "spring", "HP回復＋SPチャージ＋攻撃UP"),
            DungeonBranch("altar", "謎の古代祭壇", "🔮", "altar", "強力な祝福か軽い罠（素材付き）"),
        ]
        # 1つは必ず戦闘系、もう1つはイベント系にする（探索の楽しさを保証）
        b1 = random.choice(pool[:2])
        b2 = random.choice(pool[2:])
        pair = [b1, b2]
        random.shuffle(pair)
        self.branches = pair
        self.state = "choose_path"

    def _spawn_wave_enemy(self, *, elite: bool) -> None:
        waves = self.dungeon_info["waves"]
        idx = min(len(waves) - 1, max(0, self.floor - 1))
        name, emoji, hp, atk, defense = waves[idx]
        mult = 1.25 if elite else 1.0
        ehp = int(round(hp * mult))
        self.enemy = DungeonEnemy(
            name=f"【強敵】{name}" if elite else name,
            emoji=emoji,
            hp=ehp,
            max_hp=ehp,
            atk=int(round(atk * mult)),
            defense=int(round(defense * mult)),
            is_boss=False,
            is_elite=elite,
        )
        self.state = "combat"

    def _spawn_boss(self) -> None:
        name, emoji, hp, atk, defense = self.dungeon_info["boss"]
        self.enemy = DungeonEnemy(
            name=name,
            emoji=emoji,
            hp=hp,
            max_hp=hp,
            atk=atk,
            defense=defense,
            is_boss=True,
        )
        self.state = "combat"
        self.logs = [f"🚨 **最深部（3F）に到達！** ボス {emoji} **{name}** が立ちはだかった！"]

    def choose_branch(self, idx: int) -> None:
        if self.state != "choose_path" or not (0 <= idx < len(self.branches)):
            return
        br = self.branches[idx]
        mat = str(self.dungeon_info["material"])
        mat_name = ITEMS[mat]["name"] if mat in ITEMS else mat

        if br.kind in ("battle_normal", "battle_elite"):
            self._spawn_wave_enemy(elite=(br.kind == "battle_elite"))
            assert self.enemy is not None
            self.logs = [f"⚔️ **{self.floor}F**：{self.enemy.emoji} **{self.enemy.name}** が現れた！"]
            return

        if br.kind == "treasure":
            if random.random() < 0.72:
                qty = 2 if self.battle_time else 1
                self.bonus_drops.append((mat, qty))
                extra = ""
                if random.random() < 0.45:
                    item_k = random.choice(("premium_food", "energy_drink"))
                    self.bonus_drops.append((item_k, 1))
                    extra = f" ＆ {ITEMS[item_k]['emoji']}**{ITEMS[item_k]['name']}**"
                self.logs = [f"🎁 **{self.floor}F 宝箱**：{ITEMS[mat]['emoji']}**{mat_name}** ×{qty}{extra} を手に入れた！"]
                self.floor += 1
                self.roll_branches()
            else:
                self._spawn_wave_enemy(elite=False)
                assert self.enemy is not None
                self.enemy.name = f"宝箱ミミック（{self.enemy.name}）"
                self.logs = [f"📦 **罠！宝箱は魔物だった！** {self.enemy.emoji} **{self.enemy.name}** と戦闘！"]
            return

        if br.kind == "spring":
            heal = int(round(self.max_hp * 0.45))
            self.hp = min(self.max_hp, self.hp + heal)
            self.sp = min(100, self.sp + 40)
            self.atk_buff = min(1.6, self.atk_buff + 0.15)
            self.logs = [f"⛲ **{self.floor}F 癒やしの泉**：HP+{heal}・SP+40・攻撃力+15%の祝福を受けた！"]
            self.floor += 1
            self.roll_branches()
            return

        # altar
        if random.random() < 0.65:
            self.atk_buff = min(1.6, self.atk_buff + 0.25)
            self.bonus_xp += 1
            self.logs = [f"🔮 **{self.floor}F 古代祭壇**：星の祝福が降り注いだ！攻撃力+25%＆成長ボーナス+1！"]
        else:
            trap = max(12, int(round(self.max_hp * 0.14)))
            self.hp = max(1, self.hp - trap)
            self.bonus_drops.append((mat, 2))
            self.logs = [
                f"🔮 **{self.floor}F 古代祭壇**：罠で **{trap}** ダメージ受けたが、{ITEMS[mat]['emoji']}**{mat_name}** ×2 を回収！"
            ]
        self.floor += 1
        self.roll_branches()

    def combat_action(self, action: str) -> None:
        if self.state != "combat" or self.enemy is None:
            return
        enemy = self.enemy
        logs: list[str] = []
        guarding = False

        if action == "special" and self.sp < 50:
            action = "attack"

        dealt = 0
        if action == "attack":
            crit = random.random() < self.stats.crit_rate
            raw = (self.stats.atk * 1.32 * self.atk_buff - enemy.defense * 0.38) * random.uniform(0.92, 1.12)
            if crit:
                raw *= 1.5
            dmg = max(12, int(round(raw)))
            dealt = dmg
            enemy.hp = max(0, enemy.hp - dmg)
            self.sp = min(100, self.sp + 35)
            tag = "💥会心！" if crit else ""
            logs.append(f"⚔️ **{self.pet.name}** の攻撃！ {tag}**{dmg}** ダメージ！")
        elif action == "special":
            self.sp = max(0, self.sp - 50)
            raw = (self.stats.atk * 2.15 * self.atk_buff - enemy.defense * 0.25) * random.uniform(0.96, 1.15)
            dmg = max(25, int(round(raw)))
            dealt = dmg
            enemy.hp = max(0, enemy.hp - dmg)
            logs.append(f"{self.stats.skill_emoji} 必殺技『**{self.stats.skill_name}**』！ **{dmg}** の大ダメージ！")
        elif action == "guard":
            guarding = True
            self.sp = min(100, self.sp + 35)
            sup = self.stats.support_skill_name
            heal = max(12, int(round(self.max_hp * 0.14)))
            self.hp = min(self.max_hp, self.hp + heal)
            buff_note = ""
            if "アルカナブースト" in sup:
                self.atk_buff = min(1.8, self.atk_buff + 0.12)
                buff_note = "・攻撃力+12%"
            logs.append(f"🛡️ **{self.pet.name}** の『**{sup}**』！（被ダメ半減・HP+{heal}・SP+35{buff_note}）")

        # 攻撃ヒット時の特殊効果（吸血・状態異常付与）
        if dealt > 0:
            fx_notes: list[str] = []
            if self.stats.lifesteal_rate > 0:
                drain = max(6, int(round(dealt * self.stats.lifesteal_rate)))
                self.hp = min(self.max_hp, self.hp + drain)
                fx_notes.append(f"🩸吸血+{drain}")
            if enemy.hp > 0:
                if self.stats.poison_chance > 0 and enemy.poison_turns <= 0 and random.random() < self.stats.poison_chance:
                    enemy.poison_turns = 3
                    fx_notes.append("☠️猛毒付与")
                if self.stats.burn_chance > 0 and enemy.burn_turns <= 0 and random.random() < self.stats.burn_chance:
                    enemy.burn_turns = 3
                    fx_notes.append("🔥火傷付与")
                if self.stats.stun_chance > 0 and not enemy.stunned and enemy.stun_cd <= 0 and random.random() < self.stats.stun_chance:
                    enemy.stunned = True
                    enemy.stun_cd = 2
                    fx_notes.append("⚡スタン付与")
            if fx_notes:
                logs[-1] += f"（{' / '.join(fx_notes)}）"

        # 敵撃破判定
        if enemy.hp <= 0:
            mat = str(self.dungeon_info["material"])
            if enemy.is_boss:
                self.state = "cleared"
                logs.append(f"🏆 ボス {enemy.emoji} **{enemy.name}** を撃破！ダンジョン制覇！")
                self.logs = logs
                return
            if enemy.is_elite:
                self.bonus_drops.append((mat, 2))
                self.bonus_xp += 1
                logs.append(f"✨ {enemy.name} を撃破！（強敵ボーナス：素材×2＆成長+1）")
            else:
                self.bonus_drops.append((mat, 1))
                logs.append(f"✨ {enemy.name} を撃破！（素材×1 獲得）")
            self.enemy = None
            self.floor += 1
            self.roll_branches()
            self.logs = logs + self.logs
            return

        # 敵の反撃
        if enemy.stunned:
            enemy.stunned = False
            logs.append(f"⚡ **{enemy.name}** はスタンして動けない！")
        else:
            eff_eatk = enemy.atk * (0.82 if enemy.burn_turns > 0 else 1.0)
            raw_e = (eff_eatk * 1.12 - self.stats.defense * 0.42) * random.uniform(0.88, 1.14)
            if guarding:
                raw_e *= 0.45
            edmg = max(8, int(round(raw_e)))
            hp_dmg = edmg
            def_notes: list[str] = []
            if self.barrier > 0:
                ab = min(self.barrier, hp_dmg)
                self.barrier -= ab
                hp_dmg -= ab
                def_notes.append(f"🔰障壁吸収-{ab}")
            self.hp = max(0, self.hp - hp_dmg)
            if self.stats.reflect_rate > 0 and edmg > 0:
                ref = max(6, int(round(edmg * self.stats.reflect_rate)))
                enemy.hp = max(0, enemy.hp - ref)
                def_notes.append(f"🪞反射{ref}")
            dnote = f"（{' / '.join(def_notes)}）" if def_notes else ""
            if enemy.is_boss:
                boss_skill = random.choice(DUNGEON_BOSS_SKILLS)
                logs.append(f"👑 **{enemy.name}** の『**{boss_skill}**』！ **{edmg}** ダメージ！{dnote}")
            else:
                logs.append(f"{enemy.emoji} **{enemy.name}** の反撃！ **{edmg}** ダメージ！{dnote}")

        # ターン終了時：リジェネ＆敵の毒・火傷
        if enemy.stun_cd > 0:
            enemy.stun_cd -= 1
        if self.hp > 0 and self.stats.regen_ratio > 0 and self.hp < self.max_hp:
            rh = max(6, int(round(self.max_hp * self.stats.regen_ratio)))
            self.hp = min(self.max_hp, self.hp + rh)
            logs.append(f"💚 **{self.pet.name}** の自動回復（HP+{rh}）")
        if enemy.hp > 0 and enemy.poison_turns > 0:
            enemy.poison_turns -= 1
            pd = max(8, int(round(enemy.max_hp * 0.06)))
            enemy.hp = max(0, enemy.hp - pd)
            logs.append(f"☠️ **{enemy.name}** は猛毒で **{pd}** ダメージ！")
        if enemy.hp > 0 and enemy.burn_turns > 0:
            enemy.burn_turns -= 1
            bd = max(6, int(round(enemy.max_hp * 0.05)))
            enemy.hp = max(0, enemy.hp - bd)
            logs.append(f"🔥 **{enemy.name}** は火傷で **{bd}** ダメージ！")

        # 反射や継続ダメージで敵撃破した場合
        if enemy.hp <= 0 and self.hp > 0:
            mat = str(self.dungeon_info["material"])
            if enemy.is_boss:
                self.state = "cleared"
                logs.append(f"🏆 ボス {enemy.emoji} **{enemy.name}** を撃破！ダンジョン制覇！")
                self.logs = logs
                return
            self.bonus_drops.append((mat, 2 if enemy.is_elite else 1))
            logs.append(f"✨ {enemy.name} を撃破！")
            self.enemy = None
            self.floor += 1
            self.roll_branches()
            self.logs = logs + self.logs
            return

        if self.hp <= 0:
            self.state = "defeated"
            logs.append(f"💀 **{self.pet.name}** は力尽きた… ダンジョンから撤退した。")
        self.logs = logs

    def finalize_rewards(self) -> tuple[int, int, list[tuple[str, int]]]:
        from utils.pet_skills import DUNGEON_SKILL_BOOKS

        info = self.dungeon_info
        drops = list(self.bonus_drops)
        mat = str(info["material"])

        if self.state == "cleared":
            xp = int(info["reward_xp"]) + self.bonus_xp + (2 if self.battle_time else 0)
            food = int(info["reward_food"]) + self.bonus_food + (1 if self.battle_time else 0)
            drops.append((mat, 2 if self.battle_time else 1))
            eq_chance = float(info["equip_chance"]) + (0.10 if self.battle_time else 0.0)
            if random.random() < eq_chance:
                drops.append((str(info["equip"]), 1))
            if random.random() < 0.50:
                drops.append((random.choice(("premium_food", "energy_drink")), 1))
            # ダンジョン限定「スキル書」ドロップ
            sb_entry = DUNGEON_SKILL_BOOKS.get(self.dungeon_key)
            if sb_entry:
                book_key, base_chance = sb_entry
                if random.random() < base_chance * (1.5 if self.battle_time else 1.0):
                    drops.append((book_key, 1))
        else:
            xp = max(1, self.bonus_xp + (1 if self.floor >= 2 else 0))
            food = 1 + self.bonus_food

        # 同一アイテムを集約
        merged: dict[str, int] = {}
        for k, q in drops:
            merged[k] = merged.get(k, 0) + q
        return xp, food, list(merged.items())


# ==============================================================================
# 3. ダンジョン素材クラフト
# ==============================================================================
CRAFT_RECIPES: dict[str, dict[str, object]] = {
    "premium_food": {
        "result_item": "premium_food",
        "result_qty": 1,
        "materials": {"forest_crystal": 2},
    },
    "energy_drink": {
        "result_item": "energy_drink",
        "result_qty": 1,
        "materials": {"forest_crystal": 2},
    },
    "forest_collar": {
        "result_item": "forest_collar",
        "result_qty": 1,
        "materials": {"forest_crystal": 4},
    },
    "ancient_armor": {
        "result_item": "ancient_armor",
        "result_qty": 1,
        "materials": {"ancient_gear": 4, "forest_crystal": 2},
    },
    "flame_claw": {
        "result_item": "flame_claw",
        "result_qty": 1,
        "materials": {"flame_stone": 4, "ancient_gear": 2},
    },
    "star_wings": {
        "result_item": "star_wings",
        "result_qty": 1,
        "materials": {"star_shard": 5, "flame_stone": 2},
    },
    "frost_brooch": {
        "result_item": "frost_brooch",
        "result_qty": 1,
        "materials": {"ice_crystal": 4},
    },
    "ocean_trident": {
        "result_item": "ocean_trident",
        "result_qty": 1,
        "materials": {"sea_pearl": 4, "ice_crystal": 2},
    },
    "sakura_kimono": {
        "result_item": "sakura_kimono",
        "result_qty": 1,
        "materials": {"sakura_petal": 4, "sea_pearl": 2},
    },
    "thunder_blade": {
        "result_item": "thunder_blade",
        "result_qty": 1,
        "materials": {"thunder_orb": 5, "sakura_petal": 2},
    },
    "chronos_cloak": {
        "result_item": "chronos_cloak",
        "result_qty": 1,
        "materials": {"moon_sand": 5, "thunder_orb": 2},
    },
    "celestial_regalia": {
        "result_item": "celestial_regalia",
        "result_qty": 1,
        "materials": {"celestial_core": 6, "moon_sand": 3},
    },
}


def can_craft(inventory: dict[str, int], recipe_key: str) -> bool:
    rec = CRAFT_RECIPES.get(recipe_key)
    if not rec:
        return False
    mats: dict[str, int] = rec["materials"]  # type: ignore[assignment]
    return all(inventory.get(k, 0) >= qty for k, qty in mats.items())


def format_recipe_cost(recipe_key: str, inventory: dict[str, int]) -> str:
    rec = CRAFT_RECIPES[recipe_key]
    mats: dict[str, int] = rec["materials"]  # type: ignore[assignment]
    parts = []
    for k, need in mats.items():
        info = ITEMS.get(k)
        have = inventory.get(k, 0)
        label = f"{info['emoji']}{info['name']}" if info else k
        parts.append(f"{label} {have}/{need}")
    return " ＋ ".join(parts)
