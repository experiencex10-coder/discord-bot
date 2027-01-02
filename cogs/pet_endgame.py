"""無限バトルタワー（/tower）・サーバートーナメント大会（/tournament）・タマゴ＆配合（/egg）。"""

from __future__ import annotations

import asyncio
import io
import logging
import random
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.myroom import RoomStore
from utils.pet_adventure import ITEMS, combat_power, compute_combat_stats, hp_bar, simulate_team_pvp_battle
from utils.pet_elements import element_label
from utils.pet_endgame import (
    AWAKEN_COSTS,
    AWAKEN_MAX,
    DEX_MILESTONES,
    EXPEDITION_COURSES,
    LAB_COSTS,
    BattleTowerRun,
    PetEgg,
    PetEndgameStore,
    TowerUnit,
    build_egg_hatch_traits,
    roll_expedition_rewards,
)
from utils.pet_jobs import get_job_info, job_level_progress
from utils.pet_traits import NATURES, format_trait_line, get_nature
from utils.pets import MAX_PARTY_SIZE, MECHA_SPECIES, MYTHICAL_SPECIES, SPECIAL_SPECIES, SPECIES, Pet, PetStore

logger = logging.getLogger("discord_bot")

TOURNAMENT_SIZE_CHOICES = [
    app_commands.Choice(name="4人トーナメント（優勝賞金 1,500コイン）", value=4),
    app_commands.Choice(name="8人トーナメント（優勝賞金 2,500コイン）", value=8),
    app_commands.Choice(name="16人トーナメント（優勝賞金 4,000コイン）", value=16),
]

EGG_WARM_COOLDOWN_SEC = 600  # 10分ごと


def _species_info(species: str) -> dict[str, str]:
    return SPECIES.get(species) or SPECIAL_SPECIES.get(species) or MYTHICAL_SPECIES.get(species) or MECHA_SPECIES.get(species) or SPECIES["dog"]


# ==============================================================================
# 1. 無限バトルタワー UI
# ==============================================================================
def _tower_embed(run: BattleTowerRun, *, best_floor: int = 0, reward_text: str | None = None) -> discord.Embed:
    if run.finished:
        title = f"🗼 無限バトルタワー 終了（到達: {run.cleared_floors}F）"
        color = 0xE67E22 if run.cleared_floors > 0 else 0x95A5A6
    else:
        title = f"🗼 無限バトルタワー — 次は {run.floor}F！"
        color = 0x9B59B6

    team_lines = []
    for i, u in enumerate(run.team, 1):
        sh = "✨" if u.pet.is_shiny else ""
        st = "💀" if u.hp <= 0 else ("⚔️" if i - 1 == run.active_idx else "🟢")
        team_lines.append(
            f"{st} {u.pet.species_info['emoji']} {sh}**{u.pet.name}**（{element_label(u.stats.element)}） "
            f"`{hp_bar(u.hp, u.max_hp, 8)}` {u.hp}/{u.max_hp}"
        )
    embed = discord.Embed(
        title=title,
        description=f"現在突破階層: **{run.cleared_floors}F** ｜ 自己ベスト: **{max(best_floor, run.cleared_floors)}F**",
        color=color,
    )
    embed.add_field(name="🐾 挑戦チーム（最大3匹）", value="\n".join(team_lines), inline=False)
    if run.logs:
        embed.add_field(name="📜 バトルログ", value="\n".join(run.logs[-8:])[:1024], inline=False)
    if reward_text:
        embed.add_field(name="🎁 獲得報酬", value=reward_text, inline=False)
    return embed


class TowerRunView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, run: BattleTowerRun) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.run = run

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.run.user_id:
            await interaction.response.send_message("挑戦中の本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _finish(self, interaction: discord.Interaction) -> None:
        self.run.finished = True
        self.stop()
        best, is_rec = self.cog.endgame.record_tower(self.run.guild_id, self.run.user_id, self.run.cleared_floors)
        coins, food, xp = self.run.calc_rewards()
        sp_gain = max(2, self.run.cleared_floors * 2)
        self.cog.rooms.add_coins(self.run.guild_id, self.run.user_id, coins)
        self.cog.endgame.add_sp(self.run.guild_id, self.run.user_id, sp_gain)
        self.cog.pets.apply_adventure_result(self.run.guild_id, self.run.user_id, xp_gain=xp, food_gain=food)
        rec_tag = " 🎉**自己ベスト更新！**" if is_rec else ""
        reward = f"🪙 コイン **+{coins:,}** ／ 🍖 エサ **+{food}** ／ ⭐ 成長 **+{xp}** ／ 💠 **+{sp_gain} SP**{rec_tag}"
        await interaction.response.edit_message(
            embed=_tower_embed(self.run, best_floor=best, reward_text=reward),
            view=None,
        )

    @discord.ui.button(label="次の階層へ挑戦！", emoji="⚔️", style=discord.ButtonStyle.danger)
    async def btn_next(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        won, _ = self.run.fight_current_floor()
        if not won:
            await self._finish(interaction)
            return
        await interaction.response.edit_message(embed=_tower_embed(self.run), view=self)

    @discord.ui.button(label="撤退して報酬を受け取る", emoji="🏃", style=discord.ButtonStyle.secondary)
    async def btn_retire(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._finish(interaction)


class TowerTeamPickView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user_id: int, party: list[Pet]) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        max_pick = min(3, len(party))
        opts = [
            discord.SelectOption(
                label=f"枠{p.slot}: {'✨' if p.is_shiny else ''}{p.name}（Lv.{p.level} / {element_label(p.element)}）"[:100],
                value=str(p.slot),
                emoji=p.species_info["emoji"],
                description=f"性格:{get_nature(p.nature).name} / 個体+{p.iv_bonus}%",
            )
            for p in party[:MAX_PARTY_SIZE]
        ]
        sel = discord.ui.Select(
            placeholder=f"🗼 タワーに挑むペットを {max_pick}匹 選択",
            min_values=max_pick,
            max_values=max_pick,
            options=opts,
        )
        sel.callback = self._on_pick
        self.add_item(sel)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみ選択できます。", ephemeral=True)
            return False
        return True

    async def _on_pick(self, interaction: discord.Interaction) -> None:
        slots = [int(v) for v in interaction.data["values"]]  # type: ignore[index]
        run = self.cog._create_tower_run(self.guild_id, self.user_id, slots)
        await interaction.response.edit_message(
            content=None,
            embed=_tower_embed(run),
            view=TowerRunView(self.cog, run),
        )


# ==============================================================================
# 2. サーバー大会・トーナメント UI
# ==============================================================================
class TournamentLobbyView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild: discord.Guild, host: discord.Member, max_players: int) -> None:
        super().__init__(timeout=600)
        self.cog = cog
        self.guild = guild
        self.host = host
        self.max_players = max_players
        self.entrants: list[discord.Member] = [host]
        self.message: discord.Message | None = None

    def build_embed(self) -> discord.Embed:
        prize = {4: 1500, 8: 2500, 16: 4000}.get(self.max_players, 1500)
        names = "\n".join(f"`{i}` **{m.display_name}**" for i, m in enumerate(self.entrants, 1)) or "なし"
        embed = discord.Embed(
            title=f"🏆 りすモン公式トーナメント大会（最大 {self.max_players}人）",
            description=(
                f"主催: **{self.host.display_name}** ｜ 形式: **ソロ3vs3（すばやさ順＆5属性相性）**\n"
                f"👑 優勝賞金: **🪙 {prize:,} コイン ＋ エサ×8 ＋ 成長+8 ＋ 優勝記録**\n\n"
                "下のボタンからエントリーしてください（2人以上集まれば主催者が開始できます）！"
            ),
            color=0xF1C40F,
        )
        embed.add_field(name=f"📋 エントリー一覧（{len(self.entrants)} / {self.max_players}人）", value=names, inline=False)
        return embed

    @discord.ui.button(label="エントリーする", emoji="✅", style=discord.ButtonStyle.success)
    async def btn_join(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert isinstance(interaction.user, discord.Member)
        if any(m.id == interaction.user.id for m in self.entrants):
            await interaction.response.send_message("すでにエントリー済みです！", ephemeral=True)
            return
        if len(self.entrants) >= self.max_players:
            await interaction.response.send_message("定員に達しています。", ephemeral=True)
            return
        if not self.cog.pets.get_party(self.guild.id, interaction.user.id):
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてからエントリーしてください。", ephemeral=True)
            return
        self.entrants.append(interaction.user)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="辞退する", emoji="🚪", style=discord.ButtonStyle.secondary)
    async def btn_leave(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        before = len(self.entrants)
        self.entrants = [m for m in self.entrants if m.id != interaction.user.id]
        if len(self.entrants) == before:
            await interaction.response.send_message("エントリーしていません。", ephemeral=True)
            return
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="大会を開始する！", emoji="🏆", style=discord.ButtonStyle.danger)
    async def btn_start(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.host.id and not interaction.user.guild_permissions.manage_guild:  # type: ignore[union-attr]
            await interaction.response.send_message("主催者または管理者のみ開始できます。", ephemeral=True)
            return
        if len(self.entrants) < 2:
            await interaction.response.send_message("大会の開催には最低2人のエントリーが必要です。", ephemeral=True)
            return
        self.stop()

        bracket = list(self.entrants)
        random.shuffle(bracket)
        round_logs: list[str] = []
        round_no = 1

        while len(bracket) > 1:
            next_round: list[discord.Member] = []
            r_label = "決勝戦" if len(bracket) == 2 else ("準決勝" if len(bracket) <= 4 else f"第{round_no}回戦")
            r_lines = [f"**【{r_label}】**"]
            i = 0
            while i < len(bracket):
                if i + 1 >= len(bracket):
                    bye_m = bracket[i]
                    next_round.append(bye_m)
                    r_lines.append(f"• **{bye_m.display_name}** — シード勝ち上がり ✨")
                    i += 1
                    continue
                ma, mb = bracket[i], bracket[i + 1]
                pa = self.cog.pets.get_party(self.guild.id, ma.id)[:3]
                pb = self.cog.pets.get_party(self.guild.id, mb.id)[:3]
                eq_a = self.cog.pets.get_equipped(self.guild.id, ma.id)
                eq_b = self.cog.pets.get_equipped(self.guild.id, mb.id)
                ja, jxa = self.cog.pets.get_job(self.guild.id, ma.id, species=pa[0].species)
                jb, jxb = self.cog.pets.get_job(self.guild.id, mb.id, species=pb[0].species)
                res = simulate_team_pvp_battle(
                    ma.id, ma.display_name, pa,
                    mb.id, mb.display_name, pb,
                    equip_a=eq_a, equip_b=eq_b,
                    job_a=ja, job_lv_a=job_level_progress(jxa)[0],
                    job_b=jb, job_lv_b=job_level_progress(jxb)[0],
                    equipped_skills_a=self.cog.pets.get_equipped_skill_levels(self.guild.id, ma.id),
                    equipped_skills_b=self.cog.pets.get_equipped_skill_levels(self.guild.id, mb.id),
                )
                winner = ma if res.winner_id == ma.id else mb
                loser = mb if res.winner_id == ma.id else ma
                next_round.append(winner)
                r_lines.append(
                    f"• **{ma.display_name}** vs **{mb.display_name}** → 🏆 **{winner.display_name}** 勝利"
                    f"（残 {res.remaining_a}-{res.remaining_b} / {res.turns}T）"
                )
                self.cog.pets.apply_adventure_result(self.guild.id, winner.id, xp_gain=2, food_gain=1, battle_win=1)
                self.cog.pets.apply_adventure_result(self.guild.id, loser.id, xp_gain=1, food_gain=1, battle_loss=1)
                i += 2
            round_logs.append("\n".join(r_lines))
            bracket = next_round
            round_no += 1

        champ = bracket[0]
        prize = {4: 1500, 8: 2500, 16: 4000}.get(self.max_players, 1500)
        wins = self.cog.endgame.record_champion(self.guild.id, champ.id)
        self.cog.rooms.add_coins(self.guild.id, champ.id, prize)
        self.cog.pets.apply_adventure_result(self.guild.id, champ.id, xp_gain=8, food_gain=8)

        embed = discord.Embed(
            title=f"👑 トーナメント大会 優勝決定！",
            description=(
                f"🎉 優勝者: {champ.mention}（**{champ.display_name}** / 通算優勝 **{wins}回**）\n"
                f"🎁 優勝賞品: **🪙 {prize:,} コイン ／ 🍖 エサ+8 ／ ⭐ 成長+8**"
            ),
            color=0xFFD700,
        )
        embed.add_field(name="📊 トーナメント戦績", value="\n\n".join(round_logs)[:1024], inline=False)
        await interaction.response.edit_message(content=None, embed=embed, view=None)


# ==============================================================================
# 3. タマゴ＆配合 UI
# ==============================================================================
def _egg_embed(egg: PetEgg, notice: str | None = None) -> discord.Embed:
    info = _species_info(egg.species)
    hdr = f"{notice}\n\n" if notice else ""
    status = "✨ **今にも生まれそう！下の『ふ化させる』ボタンを押してください！**" if egg.ready_to_hatch else "チャット発言（+1歩）や『あたためる』ボタン（+3歩）で孵化が進みます！"
    embed = discord.Embed(
        title="🥚 りすモンのタマゴ",
        description=(
            f"{hdr}{status}\n\n"
            f"• 両親: **{egg.parent_a_name}** × **{egg.parent_b_name}**\n"
            f"• 予感: {info['emoji']} {info['name']}系 ／ **{element_label(egg.element)}**属性\n"
            f"• 孵化進行度: `{hp_bar(egg.steps, egg.steps_needed, 12)}` **{egg.steps} / {egg.steps_needed} 歩**\n"
            f"• タマゴ特典: ✨色違い確率 **12%** ＆ 個体値ボーナス引き継ぎ！"
        ),
        color=0xF5B041 if egg.ready_to_hatch else 0x5DADE2,
    )
    return embed


class EggActionView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user_id: int, egg: PetEgg) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        self.btn_hatch.disabled = not egg.ready_to_hatch

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="あたためる（+3歩）", emoji="🔥", style=discord.ButtonStyle.primary)
    async def btn_warm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        egg = self.cog.endgame.get_egg(self.guild_id, self.user_id)
        if egg is None:
            await interaction.response.edit_message(content="タマゴを持っていません。", embed=None, view=None)
            return
        left = EGG_WARM_COOLDOWN_SEC - (time.time() - egg.last_warm_at)
        if left > 0:
            mins, secs = divmod(int(left + 0.99), 60)
            await interaction.response.send_message(f"⏳ 次にあたためられるまであと **{mins}分{secs}秒** です（チャット発言でも進みます）。", ephemeral=True)
            return
        egg = self.cog.endgame.add_egg_steps(self.guild_id, self.user_id, 3, set_warm_ts=True)
        assert egg is not None
        await interaction.response.edit_message(
            embed=_egg_embed(egg, notice="🔥 タマゴをやさしくあたためた！（+3歩）"),
            view=EggActionView(self.cog, self.guild_id, self.user_id, egg),
        )

    @discord.ui.button(label="ふ化させる！", emoji="🐣", style=discord.ButtonStyle.success)
    async def btn_hatch(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        egg = self.cog.endgame.get_egg(self.guild_id, self.user_id)
        if egg is None or not egg.ready_to_hatch:
            await interaction.response.send_message("まだ孵化できません。", ephemeral=True)
            return
        party = self.cog.pets.get_party(self.guild_id, self.user_id)
        if len(party) >= MAX_PARTY_SIZE:
            await interaction.response.send_message(
                f"⚠️ パーティが満員（{MAX_PARTY_SIZE}/{MAX_PARTY_SIZE}匹）です。`/pet release` で空き枠を作ってから孵化させてください！",
                ephemeral=True,
            )
            return
        nat, is_shiny, iv = build_egg_hatch_traits(egg)
        info = _species_info(egg.species)
        baby = self.cog.pets.adopt(
            self.guild_id,
            self.user_id,
            f"ベビー{info['name']}"[:16],
            egg.species,
            element=egg.element,
            allow_special=True,
            nature=nat,
            is_shiny=is_shiny,
            iv_bonus=iv,
        )
        if baby is None:
            await interaction.response.send_message("⚠️ 孵化処理に失敗しました。", ephemeral=True)
            return
        self.cog.endgame.delete_egg(self.guild_id, self.user_id)
        shiny_banner = "🌈✨ **超レア！色違い（シャイニー）が誕生しました！！** ✨🌈\n" if baby.is_shiny else ""
        await interaction.response.edit_message(
            content=None,
            embed=discord.Embed(
                title="🐣 タマゴがふ化した！",
                description=(
                    f"{shiny_banner}"
                    f"{info['emoji']} **{baby.display_name_with_shiny}**（{element_label(baby.element)} / 枠{baby.slot}/{MAX_PARTY_SIZE}）が誕生しました！\n"
                    f"{format_trait_line(baby.nature, baby.is_shiny, baby.iv_bonus)}\n\n"
                    "👉 `/pet rename` で好きな名前をつけたり、`/pet_party` で育成対象に選べます！"
                ),
                color=0xFFD700 if baby.is_shiny else 0x2ECC71,
            ),
            view=None,
        )


class EggBreedSelectView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user_id: int, party: list[Pet]) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        opts = [
            discord.SelectOption(
                label=f"枠{p.slot}: {'✨' if p.is_shiny else ''}{p.name}（{element_label(p.element)} / 個体+{p.iv_bonus}%）"[:100],
                value=str(p.slot),
                emoji=p.species_info["emoji"],
                description=f"種族: {p.species_info['name']} / Lv.{p.level}",
            )
            for p in party[:MAX_PARTY_SIZE]
        ]
        sel = discord.ui.Select(placeholder="🥚 配合する親ペットを2匹選択", min_values=2, max_values=2, options=opts)
        sel.callback = self._on_breed
        self.add_item(sel)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _on_breed(self, interaction: discord.Interaction) -> None:
        s1, s2 = [int(v) for v in interaction.data["values"]]  # type: ignore[index]
        p1 = self.cog.pets.get_pet_slot(self.guild_id, self.user_id, s1)
        p2 = self.cog.pets.get_pet_slot(self.guild_id, self.user_id, s2)
        if p1 is None or p2 is None:
            await interaction.response.edit_message(content="⚠️ ペットが見つかりませんでした。", embed=None, view=None)
            return
        egg = self.cog.endgame.create_egg(self.guild_id, self.user_id, p1, p2)
        await interaction.response.edit_message(
            content=None,
            embed=_egg_embed(egg, notice=f"🥚 **{p1.name}** と **{p2.name}** のあいだから不思議なタマゴが見つかった！"),
            view=EggActionView(self.cog, self.guild_id, self.user_id, egg),
        )


# ==============================================================================
# 4. りすモン図鑑＆コンプリート報酬 (/pet_dex)
# ==============================================================================
def _all_species_ordered() -> list[tuple[str, dict[str, str], str]]:
    items: list[tuple[str, dict[str, str], str]] = []
    for k, v in SPECIES.items():
        items.append((k, v, "base"))
    for k, v in SPECIAL_SPECIES.items():
        items.append((k, v, "special"))
    for k, v in MYTHICAL_SPECIES.items():
        items.append((k, v, "mythical"))
    for k, v in MECHA_SPECIES.items():
        items.append((k, v, "mecha"))
    return items


def _dex_embed(
    cog: PetEndgameCog,
    guild_id: int,
    user: discord.abc.User,
    *,
    notice: str | None = None,
) -> discord.Embed:
    all_sp = _all_species_ordered()
    dex = cog.endgame.get_dex(guild_id, user.id)
    claims = cog.endgame.get_dex_claims(guild_id, user.id)
    found = sum(1 for k, _, _ in all_sp if k in dex)
    mythical_found = sum(1 for k in MYTHICAL_SPECIES if k in dex)
    mecha_found = sum(1 for k in MECHA_SPECIES if k in dex)
    shiny_cnt = sum(1 for e in dex.values() if e.shiny_seen)

    base_lines: list[str] = []
    special_lines: list[str] = []
    mythical_lines: list[str] = []
    mecha_lines: list[str] = []
    stage_names = {1: "幼年期", 2: "成長期", 3: "最終進化"}
    for k, info, cat in all_sp:
        entry = dex.get(k)
        if entry is not None:
            st_lbl = stage_names.get(entry.max_stage, f"段階{entry.max_stage}")
            sh_lbl = " ✨色違い済" if entry.shiny_seen else ""
            line = f"✅ {info['emoji']} **{info['name']}**（{st_lbl}{sh_lbl}）"
        else:
            lbl = {
                "base": "初期種族",
                "special": "スカウト限定",
                "mythical": "幻・ダンジョン/レイド限定",
                "mecha": "SD機体・/gundam限定",
            }[cat]
            line = f"❓ ？？？（{lbl}）"
        if cat == "mecha":
            mecha_lines.append(line)
        elif cat == "mythical":
            mythical_lines.append(line)
        elif cat == "special":
            special_lines.append(line)
        else:
            base_lines.append(line)

    ms_lines: list[str] = []
    for mkey, m in DEX_MILESTONES.items():
        ok = (
            found >= int(m.get("req_species", 0))
            and shiny_cnt >= int(m.get("req_shiny", 0))
            and mythical_found >= int(m.get("req_mythical", 0))
        )
        if mkey in claims:
            tag = "✅ 受取済"
        elif ok:
            tag = "🎁 **受取可能！**"
        else:
            tag = "🔒 未達成"
        ms_lines.append(
            f"{tag} **{m['label']}** → 🪙{m['coins']:,} / 🍖×{m['food']} / 特選おやつ×{m['premium_food']}"
        )

    hdr = f"{notice}\n\n" if notice else ""
    embed = discord.Embed(
        title=f"📖 {user.display_name} のりすモン図鑑（{found} / {len(all_sp)}種）",
        description=(
            f"{hdr}コンプリート率: `{hp_bar(found, len(all_sp), 12)}` **{int(round(found / max(1, len(all_sp)) * 100))}%** ｜ 🌠幻: **{mythical_found}/5** ｜ 🤖機体: **{mecha_found}/8** ｜ ✨色違い: **{shiny_cnt}種**"
        ),
        color=0x3498DB if found < len(all_sp) else 0xFFD700,
    )
    embed.add_field(name="🐾 初期種族（4種）", value="\n".join(base_lines), inline=False)
    embed.add_field(name="🌟 スカウト限定種族（8種）", value="\n".join(special_lines), inline=False)
    embed.add_field(name="🌠 幻のりすモン（5種・ダンジョン/レイド限定）", value="\n".join(mythical_lines), inline=False)
    embed.add_field(name="🤖 SDメカ機体（8機・`/gundam` 宇宙要塞/MAレイド限定）", value="\n".join(mecha_lines), inline=False)
    embed.add_field(name="🏆 図鑑マイルストーン報酬", value="\n".join(ms_lines)[:1024], inline=False)
    embed.set_footer(text="パーティにお迎え・進化・色違いを入手すると自動で図鑑に登録されます")
    return embed


class PetDexView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user: discord.abc.User) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.user = user
        self._build_buttons()

    def _build_buttons(self) -> None:
        self.clear_items()
        all_sp = _all_species_ordered()
        dex = self.cog.endgame.get_dex(self.guild_id, self.user.id)
        claims = self.cog.endgame.get_dex_claims(self.guild_id, self.user.id)
        found = sum(1 for k, _, _ in all_sp if k in dex)
        mythical_found = sum(1 for k in MYTHICAL_SPECIES if k in dex)
        shiny_cnt = sum(1 for e in dex.values() if e.shiny_seen)

        claimable = [
            (k, m)
            for k, m in DEX_MILESTONES.items()
            if k not in claims
            and found >= int(m.get("req_species", 0))
            and shiny_cnt >= int(m.get("req_shiny", 0))
            and mythical_found >= int(m.get("req_mythical", 0))
        ]
        for idx, (mkey, m) in enumerate(claimable[:5]):
            btn = discord.ui.Button(
                label=f"{m['label']} を受取",
                emoji="🎁",
                style=discord.ButtonStyle.success,
                row=idx // 3,
            )

            async def _cb(interaction: discord.Interaction, key: str = mkey, info: dict = m) -> None:
                if not self.cog.endgame.claim_dex_milestone(self.guild_id, self.user.id, key):
                    await interaction.response.send_message("すでに受取済みです。", ephemeral=True)
                    return
                self.cog.rooms.add_coins(self.guild_id, self.user.id, int(info["coins"]))
                self.cog.pets.apply_adventure_result(self.guild_id, self.user.id, xp_gain=0, food_gain=int(info["food"]))
                self.cog.pets.add_item(self.guild_id, self.user.id, "premium_food", int(info["premium_food"]))
                self._build_buttons()
                await interaction.response.edit_message(
                    embed=_dex_embed(
                        self.cog,
                        self.guild_id,
                        self.user,
                        notice=(
                            f"🎉 **{info['label']}** の報酬を受け取りました！"
                            f"（🪙+{info['coins']:,} / 🍖+{info['food']} / 🍖特選おやつ×{info['premium_food']}）"
                        ),
                    ),
                    view=self,
                )

            btn.callback = _cb
            self.add_item(btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True


# ==============================================================================
# 5. 限界突破・覚醒システム (/pet_awaken)
# ==============================================================================
def _awaken_embed(
    cog: PetEndgameCog,
    guild_id: int,
    user: discord.abc.User,
    slot: int,
    *,
    notice: str | None = None,
) -> discord.Embed:
    pet = cog.pets.get_pet_slot(guild_id, user.id, slot) or cog.pets.get(guild_id, user.id)
    coins = cog.rooms.ensure_room(guild_id, user.id, f"{user.display_name}の部屋").coins
    if pet is None:
        return discord.Embed(title="⭐ 限界突破・覚醒", description="ペットがいません。", color=0xE74C3C)

    equip = cog.pets.get_equipped(guild_id, user.id)
    eq_skills = cog.pets.get_equipped_skill_levels(guild_id, user.id)
    jkey, jxp = cog.pets.get_job(guild_id, user.id, species=pet.species)
    jlv = job_level_progress(jxp)[0]
    cur_st = compute_combat_stats(pet, equip, job_key=jkey, job_level=jlv, equipped_skills=eq_skills)
    cur_cp = combat_power(cur_st)

    hdr = f"{notice}\n\n" if notice else ""
    cur_stars = pet.awakening_stars if pet.awakening > 0 else "未覚醒（★0）"
    if pet.awakening >= AWAKEN_MAX:
        next_block = "👑 **最大覚醒（★★★★★ / 全能力+20%）に到達しています！**"
    else:
        nxt = pet.awakening + 1
        cost = AWAKEN_COSTS[nxt]
        # 覚醒後プレビュー
        from dataclasses import replace as _dc_replace

        sim_pet = _dc_replace(pet, awakening=nxt)
        nxt_st = compute_combat_stats(sim_pet, equip, job_key=jkey, job_level=jlv, equipped_skills=eq_skills)
        nxt_cp = combat_power(nxt_st)
        next_block = (
            f"• 次のランク: **{'★' * nxt}**（全能力 **+{nxt * 4}%**）\n"
            f"• 必要コイン: **🪙 {cost:,} コイン**（所持: 🪙 {coins:,}）\n"
            f"• 強化プレビュー: **CP {cur_cp:,} → {nxt_cp:,}**（+{nxt_cp - cur_cp:,}）\n"
            f"　HP {cur_st.max_hp}→{nxt_st.max_hp} / 攻 {cur_st.atk}→{nxt_st.atk} / 防 {cur_st.defense}→{nxt_st.defense} / 速 {cur_st.spd}→{nxt_st.spd}"
        )

    embed = discord.Embed(
        title=f"⭐ 限界突破・覚醒 — 枠{pet.slot}: {pet.display_name_with_shiny}",
        description=(
            f"{hdr}マイルームコインを使ってペットの潜在能力を解放します（1段階ごとに全能力 **+4%**、最大 **★5 / +20%**）。\n"
            f"現在の所持コイン: **🪙 {coins:,}**"
        ),
        color=0xF1C40F,
    )
    embed.add_field(
        name="📋 現在の状態",
        value=(
            f"{pet.species_info['emoji']} **{pet.display_name_with_shiny}**（Lv.{pet.level} / {element_label(pet.element)}）\n"
            f"覚醒ランク: **{cur_stars}**（現在ボーナス: **+{pet.awakening * 4}%**）\n"
            f"総合戦闘力: **📊 CP {cur_cp:,}**"
        ),
        inline=False,
    )
    embed.add_field(name="✨ 次の限界突破", value=next_block, inline=False)
    return embed


class PetAwakenView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user: discord.abc.User, slot: int) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.user = user
        self.slot = slot
        self._build()

    def _build(self) -> None:
        self.clear_items()
        party = self.cog.pets.get_party(self.guild_id, self.user.id)
        if party:
            opts = [
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.display_name_with_shiny}（Lv.{p.level} / ★{p.awakening}）"[:100],
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                    default=(p.slot == self.slot),
                )
                for p in party[:MAX_PARTY_SIZE]
            ]
            sel = discord.ui.Select(placeholder="⭐ 限界突破するペットを選択", options=opts, row=0)
            sel.callback = self._on_select
            self.add_item(sel)

        pet = self.cog.pets.get_pet_slot(self.guild_id, self.user.id, self.slot)
        can_up = pet is not None and pet.awakening < AWAKEN_MAX
        nxt_cost = AWAKEN_COSTS.get((pet.awakening + 1) if pet else 1, 0)
        btn = discord.ui.Button(
            label=f"★{(pet.awakening + 1) if pet else 1} へ限界突破！（🪙{nxt_cost:,}）" if can_up else "最大覚醒（★5）到達済み",
            emoji="⭐",
            style=discord.ButtonStyle.danger if can_up else discord.ButtonStyle.secondary,
            disabled=not can_up,
            row=1,
        )
        btn.callback = self._on_awaken
        self.add_item(btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _on_select(self, interaction: discord.Interaction) -> None:
        self.slot = int(interaction.data["values"][0])  # type: ignore[index]
        self._build()
        await interaction.response.edit_message(
            embed=_awaken_embed(self.cog, self.guild_id, self.user, self.slot),
            view=self,
        )

    async def _on_awaken(self, interaction: discord.Interaction) -> None:
        pet = self.cog.pets.get_pet_slot(self.guild_id, self.user.id, self.slot)
        if pet is None or pet.awakening >= AWAKEN_MAX:
            await interaction.response.send_message("これ以上限界突破できません。", ephemeral=True)
            return
        cost = AWAKEN_COSTS[pet.awakening + 1]
        ok, rem = self.cog.rooms.deduct_coins(self.guild_id, self.user.id, cost)
        if not ok:
            await interaction.response.send_message(
                f"🪙 コインが足りません！（必要: **{cost:,}** / 所持: **{rem:,}**）",
                ephemeral=True,
            )
            return
        updated = self.cog.pets.increment_awakening(self.guild_id, self.user.id, self.slot)
        self._build()
        assert updated is not None
        await interaction.response.edit_message(
            embed=_awaken_embed(
                self.cog,
                self.guild_id,
                self.user,
                self.slot,
                notice=f"🌟 **{updated.display_name_with_shiny}** が **★{updated.awakening}** へ限界突破しました！（全能力 +{updated.awakening * 4}% / 残コイン 🪙{rem:,}）",
            ),
            view=self,
        )


# ==============================================================================
# 6. 育成ラボ (/pet_lab)
# ==============================================================================
def _lab_embed(
    cog: PetEndgameCog,
    guild_id: int,
    user: discord.abc.User,
    slot: int,
    *,
    notice: str | None = None,
) -> discord.Embed:
    pet = cog.pets.get_pet_slot(guild_id, user.id, slot) or cog.pets.get(guild_id, user.id)
    coins = cog.rooms.ensure_room(guild_id, user.id, f"{user.display_name}の部屋").coins
    if pet is None:
        return discord.Embed(title="🧪 りすモン育成ラボ", description="ペットがいません。", color=0xE74C3C)

    hdr = f"{notice}\n\n" if notice else ""
    embed = discord.Embed(
        title=f"🧪 りすモン育成ラボ — 枠{pet.slot}: {pet.display_name_with_shiny}",
        description=(
            f"{hdr}マイルームコインでペットの性格・個体値・色違い（シャイニー）を理想の形へカスタマイズできます！\n"
            f"現在の所持コイン: **🪙 {coins:,}**"
        ),
        color=0x1ABC9C,
    )
    embed.add_field(
        name="📋 選択中のペット",
        value=(
            f"{pet.species_info['emoji']} **{pet.display_name_with_shiny}**（Lv.{pet.level} / {element_label(pet.element)}）\n"
            f"{format_trait_line(pet.nature, pet.is_shiny, pet.iv_bonus)}"
        ),
        inline=False,
    )
    embed.add_field(
        name="🧬 ラボメニュー",
        value=(
            f"• 🌿 **性格変更ミント**（🪙 **{LAB_COSTS['mint']:,}**）：8種類の性格から好きなものへ変更\n"
            f"• 💎 **ぎんのおうかん**（🪙 **{LAB_COSTS['bottle_cap']:,}**）：個体値ボーナスを **+1%**（最大 +10%）\n"
            f"• ✨ **シャイニーの雫**（🪙 **{LAB_COSTS['shiny_drop']:,}**）：黄金に輝く色違い化（全能力 **+4%**）"
        ),
        inline=False,
    )
    return embed


class PetLabView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user: discord.abc.User, slot: int) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.user = user
        self.slot = slot
        self._build()

    def _build(self) -> None:
        self.clear_items()
        party = self.cog.pets.get_party(self.guild_id, self.user.id)
        if party:
            p_opts = [
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.display_name_with_shiny}（{get_nature(p.nature).name} / 個体+{p.iv_bonus}%）"[:100],
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                    default=(p.slot == self.slot),
                )
                for p in party[:MAX_PARTY_SIZE]
            ]
            p_sel = discord.ui.Select(placeholder="🐾 改造するペットを選択", options=p_opts, row=0)
            p_sel.callback = self._on_pet
            self.add_item(p_sel)

        n_opts = [
            discord.SelectOption(
                label=f"{n.name}（🪙{LAB_COSTS['mint']:,}）",
                value=k,
                emoji="🌿",
                description=n.desc[:100],
            )
            for k, n in NATURES.items()
        ]
        n_sel = discord.ui.Select(placeholder=f"🌿 性格変更ミントを使う（🪙{LAB_COSTS['mint']:,}）", options=n_opts, row=1)
        n_sel.callback = self._on_mint
        self.add_item(n_sel)

        pet = self.cog.pets.get_pet_slot(self.guild_id, self.user.id, self.slot)
        iv_maxed = pet is None or pet.iv_bonus >= 10
        sh_done = pet is None or pet.is_shiny

        btn_cap = discord.ui.Button(
            label=f"ぎんのおうかん +1%（🪙{LAB_COSTS['bottle_cap']:,}）" if not iv_maxed else "個体値MAX（+10%）",
            emoji="💎",
            style=discord.ButtonStyle.primary if not iv_maxed else discord.ButtonStyle.secondary,
            disabled=iv_maxed,
            row=2,
        )
        btn_cap.callback = self._on_cap
        self.add_item(btn_cap)

        btn_shiny = discord.ui.Button(
            label=f"シャイニーの雫（🪙{LAB_COSTS['shiny_drop']:,}）" if not sh_done else "すでに色違い✨",
            emoji="✨",
            style=discord.ButtonStyle.danger if not sh_done else discord.ButtonStyle.secondary,
            disabled=sh_done,
            row=2,
        )
        btn_shiny.callback = self._on_shiny
        self.add_item(btn_shiny)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _on_pet(self, interaction: discord.Interaction) -> None:
        self.slot = int(interaction.data["values"][0])  # type: ignore[index]
        self._build()
        await interaction.response.edit_message(
            embed=_lab_embed(self.cog, self.guild_id, self.user, self.slot),
            view=self,
        )

    async def _on_mint(self, interaction: discord.Interaction) -> None:
        nkey = str(interaction.data["values"][0])  # type: ignore[index]
        cost = LAB_COSTS["mint"]
        ok, rem = self.cog.rooms.deduct_coins(self.guild_id, self.user.id, cost)
        if not ok:
            await interaction.response.send_message(
                f"🪙 コインが足りません！（必要: **{cost:,}** / 所持: **{rem:,}**）",
                ephemeral=True,
            )
            return
        updated = self.cog.pets.set_nature(self.guild_id, self.user.id, nkey, slot=self.slot)
        self._build()
        nat = get_nature(nkey)
        assert updated is not None
        await interaction.response.edit_message(
            embed=_lab_embed(
                self.cog,
                self.guild_id,
                self.user,
                self.slot,
                notice=f"🌿 **{updated.display_name_with_shiny}** の性格を **{nat.name}**（{nat.desc}）に変更しました！（残コイン 🪙{rem:,}）",
            ),
            view=self,
        )

    async def _on_cap(self, interaction: discord.Interaction) -> None:
        pet = self.cog.pets.get_pet_slot(self.guild_id, self.user.id, self.slot)
        if pet is None or pet.iv_bonus >= 10:
            await interaction.response.send_message("すでに個体値ボーナスが最大（+10%）です。", ephemeral=True)
            return
        cost = LAB_COSTS["bottle_cap"]
        ok, rem = self.cog.rooms.deduct_coins(self.guild_id, self.user.id, cost)
        if not ok:
            await interaction.response.send_message(
                f"🪙 コインが足りません！（必要: **{cost:,}** / 所持: **{rem:,}**）",
                ephemeral=True,
            )
            return
        updated = self.cog.pets.boost_iv(self.guild_id, self.user.id, delta=1, slot=self.slot)
        self._build()
        assert updated is not None
        await interaction.response.edit_message(
            embed=_lab_embed(
                self.cog,
                self.guild_id,
                self.user,
                self.slot,
                notice=f"💎 **{updated.display_name_with_shiny}** の個体値ボーナスが **+{updated.iv_bonus}%** にアップしました！（残コイン 🪙{rem:,}）",
            ),
            view=self,
        )

    async def _on_shiny(self, interaction: discord.Interaction) -> None:
        pet = self.cog.pets.get_pet_slot(self.guild_id, self.user.id, self.slot)
        if pet is None or pet.is_shiny:
            await interaction.response.send_message("すでに色違い（シャイニー）です！", ephemeral=True)
            return
        cost = LAB_COSTS["shiny_drop"]
        ok, rem = self.cog.rooms.deduct_coins(self.guild_id, self.user.id, cost)
        if not ok:
            await interaction.response.send_message(
                f"🪙 コインが足りません！（必要: **{cost:,}** / 所持: **{rem:,}**）",
                ephemeral=True,
            )
            return
        updated = self.cog.pets.set_shiny(self.guild_id, self.user.id, slot=self.slot)
        if updated is not None:
            self.cog.endgame.sync_dex_from_party(self.guild_id, self.user.id, [updated])
        self._build()
        assert updated is not None
        await interaction.response.edit_message(
            embed=_lab_embed(
                self.cog,
                self.guild_id,
                self.user,
                self.slot,
                notice=f"✨🌈 **{updated.display_name_with_shiny}** がまばゆく輝き、**色違い（シャイニー）** になりました！（全能力+4% / 残コイン 🪙{rem:,}）",
            ),
            view=self,
        )


# ==============================================================================
# 7. 控えペットの放置遠征 (/pet_expedition)
# ==============================================================================
def _expedition_embed(
    cog: PetEndgameCog,
    guild_id: int,
    user: discord.abc.User,
    *,
    notice: str | None = None,
) -> discord.Embed:
    party = cog.pets.get_party(guild_id, user.id)
    active = cog.pets.get(guild_id, user.id)
    active_slot = active.slot if active else 1
    exps = cog.endgame.get_expeditions(guild_id, user.id)
    exp_by_slot = {e.slot: e for e in exps}

    active_lines: list[str] = []
    for e in exps:
        p = next((x for x in party if x.slot == e.slot), None)
        pname = f"{p.species_info['emoji']} **{p.display_name_with_shiny}**" if p else f"枠{e.slot}"
        c = EXPEDITION_COURSES.get(e.course_key, EXPEDITION_COURSES["short"])
        if e.is_done:
            st = "✅ **帰還完了！（報酬受取可能）**"
        else:
            st = f"⏳ 帰還まで <t:{int(e.ends_at)}:R>"
        active_lines.append(f"`枠{e.slot}` {pname} — {c['name']}\n　{st}")

    standby = [p for p in party if p.slot != active_slot and p.slot not in exp_by_slot]
    standby_txt = (
        "\n".join(f"`枠{p.slot}` {p.species_info['emoji']} **{p.display_name_with_shiny}**（Lv.{p.level}）" for p in standby)
        if standby
        else "派遣可能な控えペットがいません（育成中以外のペットを派遣できます）"
    )

    course_lines = [
        f"• **{c['name']}** — 🪙{c['coins_range'][0]:,}〜{c['coins_range'][1]:,} / 🍖+{c['food']} / ⭐+{c['xp']} / 素材×{c['mat_count']}"
        for c in EXPEDITION_COURSES.values()
    ]
    hdr = f"{notice}\n\n" if notice else ""
    embed = discord.Embed(
        title=f"🗺️ {user.display_name} の控えペット遠征",
        description=(
            f"{hdr}育成中（枠{active_slot}）以外の**控えペット**を遠征へ送り出すと、時間経過でコイン・素材・エサ・経験値を持ち帰ります！"
        ),
        color=0x2ECC71,
    )
    embed.add_field(
        name=f"🚀 遠征中のペット（{len(exps)}匹）",
        value="\n".join(active_lines) if active_lines else "現在遠征中のペットはいません。",
        inline=False,
    )
    embed.add_field(name="🐾 派遣できる控えペット", value=standby_txt, inline=False)
    embed.add_field(name="📍 遠征コース一覧", value="\n".join(course_lines), inline=False)
    return embed


class PetExpeditionView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user: discord.abc.User, selected_course: str = "medium") -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.user = user
        self.selected_course = selected_course
        self._build()

    def _build(self) -> None:
        self.clear_items()
        party = self.cog.pets.get_party(self.guild_id, self.user.id)
        active = self.cog.pets.get(self.guild_id, self.user.id)
        active_slot = active.slot if active else 1
        exps = self.cog.endgame.get_expeditions(self.guild_id, self.user.id)
        exp_slots = {e.slot for e in exps}
        standby = [p for p in party if p.slot != active_slot and p.slot not in exp_slots]

        c_opts = [
            discord.SelectOption(
                label=c["name"][:100],
                value=k,
                default=(k == self.selected_course),
                description=f"🪙{c['coins_range'][0]}~{c['coins_range'][1]} / 🍖+{c['food']} / 素材×{c['mat_count']}",
            )
            for k, c in EXPEDITION_COURSES.items()
        ]
        c_sel = discord.ui.Select(placeholder="📍 遠征コースを選択", options=c_opts, row=0)
        c_sel.callback = self._on_course
        self.add_item(c_sel)

        if standby:
            p_opts = [
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.display_name_with_shiny}（Lv.{p.level}）を遠征に出す"[:100],
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                )
                for p in standby[:MAX_PARTY_SIZE]
            ]
            p_sel = discord.ui.Select(placeholder="🚀 遠征に送り出す控えペットを選択", options=p_opts, row=1)
            p_sel.callback = self._on_dispatch
            self.add_item(p_sel)

        done_cnt = sum(1 for e in exps if e.is_done)
        btn_claim = discord.ui.Button(
            label=f"完了した遠征報酬を受け取る（{done_cnt}件）" if done_cnt else "完了した遠征はまだありません",
            emoji="🎁",
            style=discord.ButtonStyle.success if done_cnt else discord.ButtonStyle.secondary,
            disabled=(done_cnt == 0),
            row=2,
        )
        btn_claim.callback = self._on_claim
        self.add_item(btn_claim)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _on_course(self, interaction: discord.Interaction) -> None:
        self.selected_course = str(interaction.data["values"][0])  # type: ignore[index]
        self._build()
        await interaction.response.edit_message(
            embed=_expedition_embed(self.cog, self.guild_id, self.user),
            view=self,
        )

    async def _on_dispatch(self, interaction: discord.Interaction) -> None:
        slot = int(interaction.data["values"][0])  # type: ignore[index]
        pet = self.cog.pets.get_pet_slot(self.guild_id, self.user.id, slot)
        if pet is None:
            await interaction.response.send_message("ペットが見つかりませんでした。", ephemeral=True)
            return
        exp = self.cog.endgame.start_expedition(self.guild_id, self.user.id, slot, self.selected_course)
        c = EXPEDITION_COURSES[exp.course_key]
        self._build()
        await interaction.response.edit_message(
            embed=_expedition_embed(
                self.cog,
                self.guild_id,
                self.user,
                notice=f"🚀 **枠{slot}: {pet.display_name_with_shiny}** を **{c['name']}** へ送り出しました！（帰還: <t:{int(exp.ends_at)}:R>）",
            ),
            view=self,
        )

    async def _on_claim(self, interaction: discord.Interaction) -> None:
        exps = self.cog.endgame.get_expeditions(self.guild_id, self.user.id)
        done = [e for e in exps if e.is_done]
        if not done:
            await interaction.response.send_message("まだ完了した遠征はありません。", ephemeral=True)
            return
        total_coins = 0
        total_food = 0
        total_xp = 0
        total_sp = 0
        got_items: list[str] = []
        sp_by_course = {"short": 4, "medium": 10, "long": 20}
        for e in done:
            claimed = self.cog.endgame.claim_expedition(self.guild_id, self.user.id, e.slot)
            if claimed is None:
                continue
            r = roll_expedition_rewards(claimed.course_key)
            total_coins += int(r["coins"])
            total_food += int(r["food"])
            total_xp += int(r["xp"])
            total_sp += sp_by_course.get(claimed.course_key, 4)
            for mk in r["materials"]:
                self.cog.pets.add_item(self.guild_id, self.user.id, mk, 1)
                it = ITEMS.get(mk)
                if it:
                    got_items.append(f"{it['emoji']}{it['name']}")
            if r["bonus_item"]:
                self.cog.pets.add_item(self.guild_id, self.user.id, r["bonus_item"], 1)
                it = ITEMS.get(r["bonus_item"])
                if it:
                    got_items.append(f"{it['emoji']}{it['name']}")

        self.cog.rooms.add_coins(self.guild_id, self.user.id, total_coins)
        self.cog.endgame.add_sp(self.guild_id, self.user.id, total_sp)
        self.cog.pets.apply_adventure_result(self.guild_id, self.user.id, xp_gain=total_xp, food_gain=total_food)
        item_txt = "・".join(got_items) if got_items else "なし"
        self._build()
        await interaction.response.edit_message(
            embed=_expedition_embed(
                self.cog,
                self.guild_id,
                self.user,
                notice=(
                    f"🎁 **{len(done)}件の遠征報酬** を受け取りました！\n"
                    f"🪙 コイン **+{total_coins:,}** ／ 🍖 エサ **+{total_food}** ／ ⭐ 成長 **+{total_xp}** ／ 💠 **+{total_sp} SP**\n"
                    f"📦 獲得アイテム: {item_txt}"
                ),
            ),
            view=self,
        )


# ==============================================================================
# 8. 星界スフィア盤（全45マス・専用SP制） (/pet_sphere)
# ==============================================================================
SPHERE_CONVERT_COINS = 500
SPHERE_CONVERT_SP = 10
SPHERE_RESET_COINS = 300


def _sphere_embed_and_file(
    cog: PetEndgameCog,
    guild_id: int,
    user: discord.abc.User,
    slot: int,
    *,
    notice: str | None = None,
) -> tuple[discord.Embed, discord.File | None]:
    from utils.pet_sphere import (
        ROUTE_META,
        TOTAL_SPHERE_NODES,
        get_unlockable_nodes,
        render_sphere_board_png,
        summarize_sphere_bonuses,
    )

    pet = cog.pets.get_pet_slot(guild_id, user.id, slot) or cog.pets.get(guild_id, user.id)
    if pet is None:
        return discord.Embed(title="🌟 星界スフィア盤", description="ペットがいません。", color=0xE74C3C), None

    sp_bal = cog.endgame.get_sp(guild_id, user.id)
    coins = cog.rooms.ensure_room(guild_id, user.id, f"{user.display_name}の部屋").coins
    unlocked = cog.endgame.get_unlocked_sphere_nodes(guild_id, user.id, pet.slot)
    sb = summarize_sphere_bonuses(unlocked)

    equip = cog.pets.get_equipped(guild_id, user.id)
    eq_skills = cog.pets.get_equipped_skill_levels(guild_id, user.id)
    jkey, jxp = cog.pets.get_job(guild_id, user.id, species=pet.species)
    jlv = job_level_progress(jxp)[0]
    st = compute_combat_stats(
        pet, equip, job_key=jkey, job_level=jlv, equipped_skills=eq_skills, sphere_nodes=unlocked
    )
    cp = combat_power(st)

    png = render_sphere_board_png(pet.display_name_with_shiny, unlocked, sp_balance=sp_bal, cp=cp)
    fname = f"sphere_s{pet.slot}_n{sb.unlocked_count}_{int(time.time() * 10) % 10000}.png"
    file = discord.File(io.BytesIO(png), filename=fname)

    # 効果サマリー
    bonus_parts: list[str] = []
    if sb.hp:
        bonus_parts.append(f"HP+{sb.hp}")
    if sb.atk:
        bonus_parts.append(f"攻+{sb.atk}")
    if sb.defense:
        bonus_parts.append(f"防+{sb.defense}")
    if sb.spd:
        bonus_parts.append(f"速+{sb.spd}")
    if sb.crit > 0:
        bonus_parts.append(f"会心+{int(round(sb.crit * 100))}%")
    pct_parts: list[str] = []
    if sb.all_pct > 0:
        pct_parts.append(f"全能力+{int(round(sb.all_pct * 100))}%")
    if sb.hp_pct > 0:
        pct_parts.append(f"HP+{int(round(sb.hp_pct * 100))}%")
    if sb.atk_pct > 0:
        pct_parts.append(f"攻+{int(round(sb.atk_pct * 100))}%")
    if sb.def_pct > 0:
        pct_parts.append(f"防+{int(round(sb.def_pct * 100))}%")
    if sb.spd_pct > 0:
        pct_parts.append(f"速+{int(round(sb.spd_pct * 100))}%")
    sp_fx: list[str] = []
    if sb.barrier > 0:
        sp_fx.append(f"開幕バリア+{int(round(sb.barrier * 100))}%")
    if sb.lifesteal > 0:
        sp_fx.append(f"吸血+{int(round(sb.lifesteal * 100))}%")
    if sb.regen > 0:
        sp_fx.append(f"再生+{int(round(sb.regen * 100))}%")
    if sb.status_resist > 0:
        sp_fx.append(f"異常耐性+{int(round(sb.status_resist * 100))}%")

    hdr = f"{notice}\n\n" if notice else ""
    comp_txt = " 👑**全45マス制覇（全能力+10%発動中）！**" if sb.completed else ""
    embed = discord.Embed(
        title=f"🌟 星界スフィア盤 — 枠{pet.slot}: {pet.display_name_with_shiny}",
        description=(
            f"{hdr}進捗: `{hp_bar(sb.unlocked_count, TOTAL_SPHERE_NODES, 12)}` **{sb.unlocked_count} / {TOTAL_SPHERE_NODES}マス**{comp_txt}\n"
            f"💠 所持SP: **{sp_bal:,} SP** ｜ 🪙 所持コイン: **{coins:,}** ｜ 📊 総合CP: **{cp:,}**"
        ),
        color=0xFFD700 if sb.completed else 0x5865F2,
    )
    embed.add_field(
        name="✨ 現在のスフィア盤ボーナス合計",
        value=(
            f"基礎加算: {' / '.join(bonus_parts) if bonus_parts else 'なし'}\n"
            f"倍率強化: {' / '.join(pct_parts) if pct_parts else 'なし'}"
            + (f"\n特殊効果: {' / '.join(sp_fx)}" if sp_fx else "")
        ),
        inline=False,
    )
    cands = get_unlockable_nodes(unlocked)
    if cands:
        preview = []
        for n in cands[:6]:
            rm = ROUTE_META[n.route]
            c_txt = f"＋🪙{n.coin_cost:,}" if n.coin_cost > 0 else ""
            preview.append(f"{rm['emoji']} `[{n.code}]` **{n.name}**（💠{n.sp_cost} SP{c_txt}）— {n.desc}")
        if len(cands) > 6:
            preview.append(f"…ほか {len(cands) - 6}マス（下のプルダウンから全候補を選択可能）")
        embed.add_field(name="🔓 次に解放できる隣接マス", value="\n".join(preview)[:1024], inline=False)
    embed.set_image(url=f"attachment://{fname}")
    embed.set_footer(text="SPはお世話(+1)・ダンジョン(+6)・PvP(+2〜5)・レイド(+2〜10)・タワー・遠征・コイン変換で貯まります")
    return embed, file


class PetSphereView(discord.ui.View):
    def __init__(self, cog: PetEndgameCog, guild_id: int, user: discord.abc.User, slot: int) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.user = user
        self.slot = slot
        self._build()

    def _build(self) -> None:
        from utils.pet_sphere import ROUTE_META, get_unlockable_nodes

        self.clear_items()
        party = self.cog.pets.get_party(self.guild_id, self.user.id)
        if party:
            p_opts = [
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.display_name_with_shiny}（Lv.{p.level}）"[:100],
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                    default=(p.slot == self.slot),
                )
                for p in party[:MAX_PARTY_SIZE]
            ]
            p_sel = discord.ui.Select(placeholder="🐾 スフィア盤を開くペットを選択", options=p_opts, row=0)
            p_sel.callback = self._on_pet
            self.add_item(p_sel)

        unlocked = self.cog.endgame.get_unlocked_sphere_nodes(self.guild_id, self.user.id, self.slot)
        cands = get_unlockable_nodes(unlocked)
        if cands:
            n_opts = []
            for n in cands[:25]:
                rm = ROUTE_META[n.route]
                c_txt = f" + 🪙{n.coin_cost}" if n.coin_cost > 0 else ""
                n_opts.append(
                    discord.SelectOption(
                        label=f"[{n.code}] {n.name}（{n.sp_cost} SP{c_txt}）"[:100],
                        value=n.id,
                        emoji=rm["emoji"],
                        description=n.desc[:100],
                    )
                )
            n_sel = discord.ui.Select(placeholder="🔓 解放する隣接マスを選択（最大25候補）", options=n_opts, row=1)
            n_sel.callback = self._on_unlock
            self.add_item(n_sel)

        btn_conv = discord.ui.Button(
            label=f"SP購入 +{SPHERE_CONVERT_SP} SP（🪙{SPHERE_CONVERT_COINS:,}）",
            emoji="💠",
            style=discord.ButtonStyle.primary,
            row=2,
        )
        btn_conv.callback = self._on_convert
        self.add_item(btn_conv)

        can_reset = len(unlocked) > 1
        btn_reset = discord.ui.Button(
            label=f"盤面リセット・SP全額返還（🪙{SPHERE_RESET_COINS}）",
            emoji="🔄",
            style=discord.ButtonStyle.secondary,
            disabled=not can_reset,
            row=2,
        )
        btn_reset.callback = self._on_reset
        self.add_item(btn_reset)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _render_edit(self, interaction: discord.Interaction, notice: str | None = None) -> None:
        await interaction.response.defer()
        self._build()
        embed, file = await asyncio.to_thread(
            _sphere_embed_and_file, self.cog, self.guild_id, self.user, self.slot, notice=notice
        )
        if file is not None:
            await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
        else:
            await interaction.edit_original_response(embed=embed, attachments=[], view=self)

    async def _on_pet(self, interaction: discord.Interaction) -> None:
        self.slot = int(interaction.data["values"][0])  # type: ignore[index]
        await self._render_edit(interaction)

    async def _on_unlock(self, interaction: discord.Interaction) -> None:
        from utils.pet_sphere import SPHERE_NODES

        nid = str(interaction.data["values"][0])  # type: ignore[index]
        node = SPHERE_NODES.get(nid)
        if node is None:
            await interaction.response.send_message("マスが見つかりませんでした。", ephemeral=True)
            return
        # コインが必要な上位マス・ロックマスの残高事前確認
        if node.coin_cost > 0:
            cur_coins = self.cog.rooms.ensure_room(self.guild_id, self.user.id, f"{self.user.display_name}の部屋").coins
            if cur_coins < node.coin_cost:
                await interaction.response.send_message(
                    f"🪙 コインが足りません！（必要: **{node.coin_cost:,}** / 所持: **{cur_coins:,}**）",
                    ephemeral=True,
                )
                return
        ok, msg, _rem_sp = self.cog.endgame.unlock_sphere_node(self.guild_id, self.user.id, self.slot, nid)
        if not ok:
            await interaction.response.send_message(f"⚠️ {msg}", ephemeral=True)
            return
        if node.coin_cost > 0:
            self.cog.rooms.deduct_coins(self.guild_id, self.user.id, node.coin_cost)
        await self._render_edit(interaction, notice=f"🌟 {msg}")

    async def _on_convert(self, interaction: discord.Interaction) -> None:
        ok, rem = self.cog.rooms.deduct_coins(self.guild_id, self.user.id, SPHERE_CONVERT_COINS)
        if not ok:
            await interaction.response.send_message(
                f"🪙 コインが足りません！（必要: **{SPHERE_CONVERT_COINS:,}** / 所持: **{rem:,}**）",
                ephemeral=True,
            )
            return
        new_sp = self.cog.endgame.add_sp(self.guild_id, self.user.id, SPHERE_CONVERT_SP)
        await self._render_edit(
            interaction,
            notice=f"💠 🪙{SPHERE_CONVERT_COINS:,} を変換して **+{SPHERE_CONVERT_SP} SP** を獲得しました！（所持: **{new_sp:,} SP** / 残コイン 🪙{rem:,}）",
        )

    async def _on_reset(self, interaction: discord.Interaction) -> None:
        ok, rem = self.cog.rooms.deduct_coins(self.guild_id, self.user.id, SPHERE_RESET_COINS)
        if not ok:
            await interaction.response.send_message(
                f"🪙 リセットには **{SPHERE_RESET_COINS:,} コイン** 必要です（所持: **{rem:,}**）。",
                ephemeral=True,
            )
            return
        cnt, refund = self.cog.endgame.reset_sphere_nodes(self.guild_id, self.user.id, self.slot)
        await self._render_edit(
            interaction,
            notice=f"🔄 盤面をリセットしました（{cnt}マス解除・💠 **+{refund:,} SP** を全額返還しました！）",
        )


# ==============================================================================
# Cog本体
# ==============================================================================
class PetEndgameCog(commands.Cog):
    """無限バトルタワー・トーナメント大会・タマゴ配合 Cog。"""

    tower_group = app_commands.Group(name="tower", description="無限バトルタワーに挑戦・ランキング確認します")
    tournament_group = app_commands.Group(name="tournament", description="りすモン公式トーナメント大会を開催・戦績確認します")
    egg_group = app_commands.Group(name="egg", description="ペットの配合・タマゴの孵化を行います")

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.pets = PetStore()
        self.rooms = RoomStore()
        self.endgame = PetEndgameStore()
        self._egg_msg_cd: dict[tuple[int, int], float] = {}

    def cog_unload(self) -> None:
        self.pets.close()
        self.rooms.close()
        self.endgame.close()

    def _create_tower_run(self, guild_id: int, user_id: int, slots: list[int]) -> BattleTowerRun:
        equip = self.pets.get_equipped(guild_id, user_id)
        eq_skills = self.pets.get_equipped_skill_levels(guild_id, user_id)
        units: list[TowerUnit] = []
        for s in slots[:3]:
            p = self.pets.get_pet_slot(guild_id, user_id, s)
            if p is None:
                continue
            jk, jxp = self.pets.get_job(guild_id, user_id, species=p.species)
            st = compute_combat_stats(
                p, equip, job_key=jk, job_level=job_level_progress(jxp)[0], equipped_skills=eq_skills
            )
            units.append(TowerUnit(p, st, st.max_hp, st.max_hp))
        return BattleTowerRun(guild_id=guild_id, user_id=user_id, team=units)

    # --- /tower ---
    @tower_group.command(name="play", description="6匹から最大3匹を選んで無限バトルタワーに挑戦します")
    @app_commands.guild_only()
    async def tower_play(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        party = self.pets.get_party(interaction.guild.id, interaction.user.id)
        if not party:
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return
        if len(party) <= 3:
            run = self._create_tower_run(interaction.guild.id, interaction.user.id, [p.slot for p in party])
            await interaction.response.send_message(embed=_tower_embed(run), view=TowerRunView(self, run))
            return
        await interaction.response.send_message(
            "🗼 無限バトルタワーに挑戦する **3匹** を選んでください（5F・10Fごとにボス登場！）：",
            view=TowerTeamPickView(self, interaction.guild.id, interaction.user.id, party),
            ephemeral=True,
        )

    @tower_group.command(name="ranking", description="サーバー内の無限バトルタワー最高到達階層ランキングを表示します")
    @app_commands.guild_only()
    async def tower_ranking(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        rows = self.endgame.tower_ranking(interaction.guild.id, limit=10)
        if not rows:
            await interaction.response.send_message("まだバトルタワーの記録がありません。`/tower play` で一番乗りを目指そう！")
            return
        medals = ("🥇", "🥈", "🥉")
        lines = []
        for idx, (uid, best, runs) in enumerate(rows, 1):
            m = interaction.guild.get_member(uid)
            name = m.display_name if m else f"ID:{uid}"
            tag = medals[idx - 1] if idx <= 3 else f"`{idx}位`"
            lines.append(f"{tag} **{name}** — 最高 **{best}F**（挑戦 {runs}回）")
        embed = discord.Embed(title="🗼 無限バトルタワー ランキング", description="\n".join(lines), color=0x9B59B6)
        await interaction.response.send_message(embed=embed)

    # --- /tournament ---
    @tournament_group.command(name="create", description="りすモン公式トーナメント大会（4/8/16人・ソロ3vs3）を募集します")
    @app_commands.describe(size="トーナメントの最大参加人数")
    @app_commands.choices(size=TOURNAMENT_SIZE_CHOICES)
    @app_commands.guild_only()
    async def tournament_create(
        self,
        interaction: discord.Interaction,
        size: app_commands.Choice[int] | None = None,
    ) -> None:
        assert interaction.guild is not None
        assert isinstance(interaction.user, discord.Member)
        if not self.pets.get_party(interaction.guild.id, interaction.user.id):
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return
        max_p = size.value if size else 8
        view = TournamentLobbyView(self, interaction.guild, interaction.user, max_p)
        await interaction.response.send_message(embed=view.build_embed(), view=view)
        view.message = await interaction.original_response()

    @tournament_group.command(name="ranking", description="トーナメント大会の歴代優勝回数ランキングを表示します")
    @app_commands.guild_only()
    async def tournament_ranking(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        rows = self.endgame.champion_ranking(interaction.guild.id, limit=10)
        if not rows:
            await interaction.response.send_message("まだ大会の優勝記録がありません。`/tournament create` で開催しましょう！")
            return
        lines = []
        for idx, (uid, wins) in enumerate(rows, 1):
            m = interaction.guild.get_member(uid)
            name = m.display_name if m else f"ID:{uid}"
            lines.append(f"👑 `{idx}位` **{name}** — 優勝 **{wins}回**")
        embed = discord.Embed(title="🏆 トーナメント歴代王者ランキング", description="\n".join(lines), color=0xFFD700)
        await interaction.response.send_message(embed=embed)

    # --- /egg ---
    @egg_group.command(name="breed", description="手持ちのペット2匹を配合してタマゴを作ります（色違い確率12%！）")
    @app_commands.guild_only()
    async def egg_breed(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        existing = self.endgame.get_egg(interaction.guild.id, interaction.user.id)
        if existing is not None:
            await interaction.response.send_message(
                embed=_egg_embed(existing, notice="すでに育成中のタマゴがあります！"),
                view=EggActionView(self, interaction.guild.id, interaction.user.id, existing),
                ephemeral=True,
            )
            return
        party = self.pets.get_party(interaction.guild.id, interaction.user.id)
        if len(party) < 2:
            await interaction.response.send_message(
                "配合にはペットが **2匹以上** 必要です。`/pet adopt` または `/pet scout` で2匹目を迎えてください！",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "🥚 配合する親ペットを **2匹** 選んでください（親の種族・属性・個体値を引き継ぎます）：",
            view=EggBreedSelectView(self, interaction.guild.id, interaction.user.id, party),
            ephemeral=True,
        )

    @egg_group.command(name="status", description="現在あたためているタマゴの状態確認・あたため・孵化を行います")
    @app_commands.guild_only()
    async def egg_status(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        egg = self.endgame.get_egg(interaction.guild.id, interaction.user.id)
        if egg is None:
            await interaction.response.send_message(
                "現在タマゴを持っていません。`/egg breed` で2匹を配合してタマゴを作りましょう！",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=_egg_embed(egg),
            view=EggActionView(self, interaction.guild.id, interaction.user.id, egg),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        if now - self._egg_msg_cd.get(key, 0.0) < 30.0:
            return
        egg = self.endgame.get_egg(message.guild.id, message.author.id)
        if egg is None or egg.ready_to_hatch:
            return
        self._egg_msg_cd[key] = now
        self.endgame.add_egg_steps(message.guild.id, message.author.id, 1)

    # --- /pet_dex ---
    @app_commands.command(name="pet_dex", description="りすモン図鑑（全12種・色違い記録）の確認とコンプリート報酬の受取を行います")
    @app_commands.guild_only()
    async def pet_dex(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        party = self.pets.get_party(interaction.guild.id, interaction.user.id)
        self.endgame.sync_dex_from_party(interaction.guild.id, interaction.user.id, party)
        await interaction.response.send_message(
            embed=_dex_embed(self, interaction.guild.id, interaction.user),
            view=PetDexView(self, interaction.guild.id, interaction.user),
            ephemeral=True,
        )

    # --- /pet_awaken ---
    @app_commands.command(name="pet_awaken", description="マイルームコインでペットを限界突破・覚醒（★1〜★5、全能力最大+20%）させます")
    @app_commands.guild_only()
    async def pet_awaken(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        active = self.pets.get(interaction.guild.id, interaction.user.id)
        if active is None:
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=_awaken_embed(self, interaction.guild.id, interaction.user, active.slot),
            view=PetAwakenView(self, interaction.guild.id, interaction.user, active.slot),
            ephemeral=True,
        )

    # --- /pet_lab ---
    @app_commands.command(name="pet_lab", description="育成ラボ：コインで性格変更ミント・ぎんのおうかん・シャイニーの雫を使用します")
    @app_commands.guild_only()
    async def pet_lab(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        active = self.pets.get(interaction.guild.id, interaction.user.id)
        if active is None:
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=_lab_embed(self, interaction.guild.id, interaction.user, active.slot),
            view=PetLabView(self, interaction.guild.id, interaction.user, active.slot),
            ephemeral=True,
        )

    # --- /pet_expedition ---
    @app_commands.command(name="pet_expedition", description="育成中以外の控えペットを放置遠征（1h/3h/6h）へ送り出し、コインや素材を集めます")
    @app_commands.guild_only()
    async def pet_expedition(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        party = self.pets.get_party(interaction.guild.id, interaction.user.id)
        if not party:
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=_expedition_embed(self, interaction.guild.id, interaction.user),
            view=PetExpeditionView(self, interaction.guild.id, interaction.user),
            ephemeral=True,
        )

    # --- /pet_sphere ---
    @app_commands.command(name="pet_sphere", description="全45マスの星界スフィア盤を開き、専用SPでペットを自由に育成・強化します")
    @app_commands.guild_only()
    async def pet_sphere(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        active = self.pets.get(interaction.guild.id, interaction.user.id)
        if active is None:
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        sp_bal, first_bonus = self.endgame.ensure_starter_sp(interaction.guild.id, interaction.user.id, bonus=12)
        notice = f"🎁 **初回オープン特典！** 専用スフィアポイント **+12 SP** を受け取りました（所持: **{sp_bal:,} SP**）！" if first_bonus else None
        embed, file = await asyncio.to_thread(
            _sphere_embed_and_file, self, interaction.guild.id, interaction.user, active.slot, notice=notice
        )
        view = PetSphereView(self, interaction.guild.id, interaction.user, active.slot)
        if file is not None:
            await interaction.followup.send(embed=embed, file=file, view=view, ephemeral=True)
        else:
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PetEndgameCog(bot))
