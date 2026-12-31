"""無限バトルタワー（/tower）・サーバートーナメント大会（/tournament）・タマゴ＆配合（/egg）。"""

from __future__ import annotations

import logging
import random
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.myroom import RoomStore
from utils.pet_adventure import compute_combat_stats, hp_bar, simulate_team_pvp_battle
from utils.pet_elements import element_label
from utils.pet_endgame import (
    BattleTowerRun,
    PetEgg,
    PetEndgameStore,
    TowerUnit,
    build_egg_hatch_traits,
)
from utils.pet_jobs import job_level_progress
from utils.pet_traits import format_trait_line, get_nature
from utils.pets import MAX_PARTY_SIZE, SPECIAL_SPECIES, SPECIES, Pet, PetStore

logger = logging.getLogger("discord_bot")

TOURNAMENT_SIZE_CHOICES = [
    app_commands.Choice(name="4人トーナメント（優勝賞金 1,500コイン）", value=4),
    app_commands.Choice(name="8人トーナメント（優勝賞金 2,500コイン）", value=8),
    app_commands.Choice(name="16人トーナメント（優勝賞金 4,000コイン）", value=16),
]

EGG_WARM_COOLDOWN_SEC = 600  # 10分ごと


def _species_info(species: str) -> dict[str, str]:
    return SPECIES.get(species) or SPECIAL_SPECIES.get(species) or SPECIES["dog"]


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
        self.cog.rooms.add_coins(self.run.guild_id, self.run.user_id, coins)
        self.cog.pets.apply_adventure_result(self.run.guild_id, self.run.user_id, xp_gain=xp, food_gain=food)
        rec_tag = " 🎉**自己ベスト更新！**" if is_rec else ""
        reward = f"🪙 コイン **+{coins:,}** ／ 🍖 エサ **+{food}** ／ ⭐ 成長 **+{xp}**{rec_tag}"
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


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PetEndgameCog(bot))
