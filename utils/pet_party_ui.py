"""6匹パーティ管理・ダンジョン/レイド1匹選出・ソロ3vs3選出・2on2タッグバトルUIビュー。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from utils.pet_adventure import (
    DUNGEONS,
    combat_power,
    compute_combat_stats,
    is_battle_time,
    simulate_tag_pvp_battle,
    simulate_team_pvp_battle,
)
from utils.pet_elements import (
    BOSS_ELEMENTS,
    DUNGEON_ELEMENTS,
    ELEMENTS,
    advantageous_element_against,
    element_label,
    element_multiplier,
)
from utils.pet_interactive import DungeonExploreSession, InteractivePvpSession
from utils.pet_jobs import get_job_info, job_level_progress
from utils.pets import MAX_PARTY_SIZE, Pet

if TYPE_CHECKING:
    from cogs.pets import PetCog

logger = logging.getLogger(__name__)


def build_party_embed(
    cog: PetCog,
    guild_id: int,
    user_id: int,
    display_name: str,
    notice: str | None = None,
) -> discord.Embed:
    party = cog.store.get_party(guild_id, user_id)
    active = cog.store.get(guild_id, user_id)
    active_slot = active.slot if active else 1
    equip = cog.store.get_equipped(guild_id, user_id)
    eq_skills = cog.store.get_equipped_skill_levels(guild_id, user_id)

    from utils.pet_traits import get_nature

    lines: list[str] = []
    total_cp = 0
    for p in party:
        jkey, jxp = cog.store.get_job(guild_id, user_id, species=p.species)
        jinfo = get_job_info(jkey)
        jlv = job_level_progress(jxp)[0]
        st = compute_combat_stats(
            p, equip, job_key=jkey, job_level=jlv, equipped_skills=eq_skills
        )
        cp = combat_power(st)
        total_cp += cp
        nat = get_nature(p.nature)
        mark = "⭐【育成中】" if p.slot == active_slot else ""
        sp_badge = "💠制覇" if st.sphere_completed else f"💠{st.sphere_unlocked}/45"
        lines.append(
            f"`枠{p.slot}` {p.species_info['emoji']} **{p.display_name_with_shiny}**（{element_label(p.element)} / Lv.{p.level} / {jinfo['emoji']}{jinfo['name']}Lv.{jlv}）{mark}\n"
            f"　📊 **CP {cp:,}** ｜ HP:{st.max_hp} 攻:{st.atk} 防:{st.defense} 速:{st.spd} ｜ {nat.name}・個体+{p.iv_bonus}%・{sp_badge}"
        )

    header = f"{notice}\n\n" if notice else ""
    embed = discord.Embed(
        title=f"🐾 {display_name} のりすモンパーティ（{len(party)} / {MAX_PARTY_SIZE}匹）",
        description=(
            f"{header}パーティ合計戦闘力: **📊 CP {total_cp:,}**\n"
            f"最大 **{MAX_PARTY_SIZE}匹** まで所持でき、育成するペットをいつでも切り替えられます。\n"
            "属性相性：`🔥火 > 🌿草 > 💧水 > 🔥火`（有利×2.0 / 不利×0.5）・`✨光 ↔ 🌙闇`（相互×1.5）"
        ),
        color=0x5865F2,
    )
    embed.add_field(
        name="📋 所持ペット一覧",
        value="\n".join(lines)[:1024] if lines else "まだペットがいません。`/pet adopt` で迎えてください！",
        inline=False,
    )
    return embed


class PetPartyView(discord.ui.View):
    """6匹パーティの育成対象切替・属性変更・指定枠お別れ用UI。"""

    def __init__(self, cog: PetCog, guild_id: int, owner_id: int, display_name: str) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.display_name = display_name

        party = cog.store.get_party(guild_id, owner_id)
        active = cog.store.get(guild_id, owner_id)
        active_slot = active.slot if active else 1

        if party:
            sw_opts = [
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.name}（Lv.{p.level} / {element_label(p.element)}）"
                    + (" [育成中]" if p.slot == active_slot else ""),
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                    description=f"種族: {p.species_info['name']} — 選択して育成・お世話対象にする",
                )
                for p in party
            ]
            sw_sel = discord.ui.Select(
                placeholder="🔄 育成するペット（アクティブ枠）を切り替える",
                options=sw_opts[:MAX_PARTY_SIZE],
                row=0,
            )
            sw_sel.callback = self._on_switch
            self.add_item(sw_sel)

            el_opts = [
                discord.SelectOption(
                    label=f"{info['label']} 属性に変更",
                    value=k,
                    emoji=info["emoji"],
                    description=f"現在育成中（枠{active_slot}）の属性を {info['name']} に変更",
                )
                for k, info in ELEMENTS.items()
            ]
            el_sel = discord.ui.Select(
                placeholder=f"✨ 枠{active_slot}の属性を変更する（火・水・草・光・闇）",
                options=el_opts,
                row=1,
            )
            el_sel.callback = self._on_element
            self.add_item(el_sel)

            cur_food = active.food if active else 0
            feed_btn = discord.ui.Button(
                label=f"パーティ全員にエサをあげる（所持エサ: {cur_food}個）",
                emoji="🍖",
                style=discord.ButtonStyle.success if cur_food > 0 else discord.ButtonStyle.secondary,
                disabled=(cur_food <= 0),
                row=2,
            )
            feed_btn.callback = self._on_feed_all
            self.add_item(feed_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _refresh(self, interaction: discord.Interaction, notice: str) -> None:
        embed = build_party_embed(self.cog, self.guild_id, self.owner_id, self.display_name, notice=notice)
        await interaction.response.edit_message(
            embed=embed,
            view=PetPartyView(self.cog, self.guild_id, self.owner_id, self.display_name),
        )

    async def _on_switch(self, interaction: discord.Interaction) -> None:
        slot = int(interaction.data["values"][0])  # type: ignore[index]
        chosen = self.cog.store.set_active_slot(self.guild_id, self.owner_id, slot)
        if chosen is None:
            await self._refresh(interaction, "⚠️ 指定された枠のペットが見つかりませんでした。")
            return
        await self._refresh(
            interaction,
            f"🔄 育成中のペットを **枠{chosen.slot}: {chosen.name}**（{element_label(chosen.element)} / Lv.{chosen.level}）に切り替えました！",
        )

    async def _on_element(self, interaction: discord.Interaction) -> None:
        el = str(interaction.data["values"][0])  # type: ignore[index]
        updated = self.cog.store.set_element(self.guild_id, self.owner_id, el)
        if updated is None:
            await self._refresh(interaction, "⚠️ 属性の変更に失敗しました。")
            return
        await self._refresh(
            interaction,
            f"✨ **{updated.name}** の属性を **{element_label(updated.element)}** に変更しました！",
        )

    async def _on_feed_all(self, interaction: discord.Interaction) -> None:
        fed, skipped, rem_food = self.cog.store.feed_party(self.guild_id, self.owner_id)
        if not fed:
            reason = skipped[0][2] if skipped else "エサをあげられるペットがいませんでした。"
            await self._refresh(interaction, f"⚠️ 一括エサやりできませんでした（{reason}）")
            return
        fed_txt = "・".join(
            f"**{name}**" + (f"(Lv.{old}→**{new}**🎉)" if new > old else "")
            for _, name, old, new in fed
        )
        skip_txt = f"\n⏳ クールダウン中/スキップ: {len(skipped)}匹" if skipped else ""
        await self._refresh(
            interaction,
            f"🍖 **{len(fed)}匹に一括でエサをあげました！**（💠 +{len(fed)} SP / 残りエサ **{rem_food}** 個）\n対象: {fed_txt}{skip_txt}",
        )


class DungeonPetSelectView(discord.ui.View):
    """ダンジョン出撃前に所持ペット（最大6匹）から1匹を選ぶビュー。"""

    def __init__(
        self,
        cog: PetCog,
        guild_id: int,
        user_id: int,
        difficulty_key: str,
        battle_time: bool,
        party: list[Pet],
    ) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        self.difficulty_key = difficulty_key
        self.battle_time = battle_time

        d_el = DUNGEON_ELEMENTS.get(difficulty_key, "fire")
        opts: list[discord.SelectOption] = []
        for p in party[:MAX_PARTY_SIZE]:
            m = element_multiplier(p.element, d_el)
            hint = " ⭐有利(×2.0)" if m >= 1.9 else (" ✨共鳴(×1.5)" if m >= 1.4 else (" 💧不利(×0.5)" if m <= 0.6 else ""))
            opts.append(
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.name}（Lv.{p.level} / {element_label(p.element)}）{hint}"[:100],
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                    description=f"種族: {p.species_info['name']} で出撃する",
                )
            )
        sel = discord.ui.Select(placeholder="⚔️ ダンジョンに出撃する1匹を選択", options=opts, row=0)
        sel.callback = self._on_pick
        self.add_item(sel)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("開始した本人のみ選択できます。", ephemeral=True)
            return False
        return True

    async def _on_pick(self, interaction: discord.Interaction) -> None:
        from cogs.pets import DungeonExploreView, _dungeon_explore_embed

        slot = int(interaction.data["values"][0])  # type: ignore[index]
        pet = self.cog.store.get_pet_slot(self.guild_id, self.user_id, slot)
        if pet is None:
            await interaction.response.edit_message(content="⚠️ ペットが見つかりませんでした。", embed=None, view=None)
            return
        equipped = self.cog.store.get_equipped(self.guild_id, self.user_id)
        jkey, jxp = self.cog.store.get_job(self.guild_id, self.user_id, species=pet.species)
        session = DungeonExploreSession.create(
            self.guild_id,
            self.user_id,
            pet,
            self.difficulty_key,
            equipped_key=equipped,
            battle_time=self.battle_time,
            job_key=jkey,
            job_level=job_level_progress(jxp)[0],
            equipped_skills=self.cog.store.get_equipped_skill_levels(self.guild_id, self.user_id),
        )
        await interaction.response.edit_message(
            content=None,
            embed=_dungeon_explore_embed(session),
            view=DungeonExploreView(self.cog, session),
        )


class RaidPetPickView(discord.ui.View):
    """レイドボス戦で出撃する1匹を6匹から選ぶビュー（ephemeral）。"""

    def __init__(self, cog: PetCog, guild_id: int, channel_id: int, user_id: int, tier_key: str, party: list[Pet]) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.channel_id = channel_id
        self.user_id = user_id
        b_el = BOSS_ELEMENTS.get(tier_key, "dark")
        opts = []
        for p in party[:MAX_PARTY_SIZE]:
            m = element_multiplier(p.element, b_el)
            hint = " ⭐有利(×2.0)" if m >= 1.9 else (" ✨共鳴(×1.5)" if m >= 1.4 else (" 💧不利(×0.5)" if m <= 0.6 else ""))
            opts.append(
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.name}（Lv.{p.level} / {element_label(p.element)}）{hint}"[:100],
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                )
            )
        sel = discord.ui.Select(placeholder="🐾 このレイドで戦う1匹を選択", options=opts)
        sel.callback = self._on_pick
        self.add_item(sel)

    async def _on_pick(self, interaction: discord.Interaction) -> None:
        slot = int(interaction.data["values"][0])  # type: ignore[index]
        self.cog._raid_pet_slots[(self.channel_id, self.user_id)] = slot
        pet = self.cog.store.get_pet_slot(interaction.guild.id, self.user_id, slot) if interaction.guild else None
        name = f"{pet.name}（{element_label(pet.element)}）" if pet else f"枠{slot}"
        await interaction.response.edit_message(
            content=f"✅ このレイドの出撃ペットを **枠{slot}: {name}** に設定しました！そのまま攻撃ボタンを押してください。",
            view=None,
        )


# ==============================================================================
# ソロ3vs3 チーム選出ビュー
# ==============================================================================
class _SoloSlotPicker(discord.ui.View):
    def __init__(self, parent: SoloTeamSelectView, user_id: int, party: list[Pet]) -> None:
        super().__init__(timeout=180)
        self.parent = parent
        self.user_id = user_id
        max_pick = min(3, len(party))
        opts = [
            discord.SelectOption(
                label=f"枠{p.slot}: {p.name}（Lv.{p.level} / {element_label(p.element)}）"[:100],
                value=str(p.slot),
                emoji=p.species_info["emoji"],
                description=f"種族: {p.species_info['name']}",
            )
            for p in party[:MAX_PARTY_SIZE]
        ]
        sel = discord.ui.Select(
            placeholder=f"出撃するペットを {max_pick}匹 選択（選んだ順に1〜3番手）",
            min_values=max_pick,
            max_values=max_pick,
            options=opts,
        )
        sel.callback = self._on_select
        self.add_item(sel)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        slots = [int(v) for v in interaction.data["values"]]  # type: ignore[index]
        self.parent.picks[self.user_id] = slots
        await interaction.response.edit_message(
            content=f"✅ 出撃メンバー（枠 {', '.join(map(str, slots))}）を登録しました！",
            view=None,
        )
        await self.parent.refresh_lobby()


class SoloTeamSelectView(discord.ui.View):
    """ソロプレイヤー戦：両者が6匹から3匹を選出して3vs3バトルを開始するビュー。"""

    def __init__(
        self,
        cog: PetCog,
        guild: discord.Guild,
        challenger: discord.Member,
        opponent: discord.Member,
    ) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild = guild
        self.challenger = challenger
        self.opponent = opponent
        self.picks: dict[int, list[int]] = {}
        self.message: discord.Message | None = None

        # 初期値として先頭最大3匹を自動仮セット（1匹しか持っていない人もすぐ開始可）
        for m in (challenger, opponent):
            party = cog.store.get_party(guild.id, m.id)
            if len(party) <= 3:
                self.picks[m.id] = [p.slot for p in party]

    def _ready(self) -> bool:
        return self.challenger.id in self.picks and self.opponent.id in self.picks

    def build_embed(self) -> discord.Embed:
        lines: list[str] = []
        for m in (self.challenger, self.opponent):
            if m.id in self.picks:
                pets = [self.cog.store.get_pet_slot(self.guild.id, m.id, s) for s in self.picks[m.id]]
                desc = " → ".join(f"{p.species_info['emoji']}**{p.name}**({element_label(p.element)})" for p in pets if p)
                lines.append(f"✅ **{m.display_name}**（選出完了）: {desc}")
            else:
                lines.append(f"⏳ **{m.display_name}**: 6匹から3匹を選出中…")
        embed = discord.Embed(
            title="⚔️ ソロ3vs3 チーム選出",
            description=(
                "各プレイヤーは所持ペット（最大6匹）から **3匹** を選んでください。\n"
                "先に相手の3匹をすべて倒したプレイヤーの勝利です！（すばやさ順＆5属性相性）\n\n"
                + "\n".join(lines)
            ),
            color=0xE67E22 if not self._ready() else 0x2ECC71,
        )
        return embed

    async def refresh_lobby(self) -> None:
        self.btn_cmd.disabled = not self._ready()
        self.btn_auto.disabled = not self._ready()
        if self.message is not None:
            try:
                await self.message.edit(embed=self.build_embed(), view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="出撃3匹を選ぶ", emoji="🐾", style=discord.ButtonStyle.primary, row=0)
    async def btn_pick(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            await interaction.response.send_message("対戦参加者のみ選出できます。", ephemeral=True)
            return
        party = self.cog.store.get_party(self.guild.id, interaction.user.id)
        if not party:
            await interaction.response.send_message("ペットを所持していません。", ephemeral=True)
            return
        await interaction.response.send_message(
            "出撃するペットを最大3匹選んでください（選んだ順に登場します）：",
            view=_SoloSlotPicker(self, interaction.user.id, party),
            ephemeral=True,
        )

    @discord.ui.button(label="3vs3 読み合いコマンド戦を開始", emoji="⚔️", style=discord.ButtonStyle.danger, row=1)
    async def btn_cmd(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        from cogs.pets import InteractivePvpView, _interactive_pvp_embed

        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            await interaction.response.send_message("対戦参加者のみ開始できます。", ephemeral=True)
            return
        if not self._ready():
            await interaction.response.send_message("両者の選出が完了していません。", ephemeral=True)
            return
        pets_a = [p for s in self.picks[self.challenger.id] if (p := self.cog.store.get_pet_slot(self.guild.id, self.challenger.id, s))]
        pets_b = [p for s in self.picks[self.opponent.id] if (p := self.cog.store.get_pet_slot(self.guild.id, self.opponent.id, s))]
        if not pets_a or not pets_b:
            await interaction.response.send_message("ペットの読み込みに失敗しました。", ephemeral=True)
            return
        self.stop()
        bt = is_battle_time(self.cog.store.get_pet_settings(self.guild.id))
        eq_a = self.cog.store.get_equipped(self.guild.id, self.challenger.id)
        eq_b = self.cog.store.get_equipped(self.guild.id, self.opponent.id)
        job_a, jxp_a = self.cog.store.get_job(self.guild.id, self.challenger.id, species=pets_a[0].species)
        job_b, jxp_b = self.cog.store.get_job(self.guild.id, self.opponent.id, species=pets_b[0].species)
        session = InteractivePvpSession.create(
            self.guild.id,
            self.challenger.id,
            self.challenger.display_name,
            pets_a,
            eq_a,
            self.opponent.id,
            self.opponent.display_name,
            pets_b,
            eq_b,
            battle_time=bt,
            job_a=job_a,
            job_lv_a=job_level_progress(jxp_a)[0],
            job_b=job_b,
            job_lv_b=job_level_progress(jxp_b)[0],
            equipped_skills_a=self.cog.store.get_equipped_skill_levels(self.guild.id, self.challenger.id),
            equipped_skills_b=self.cog.store.get_equipped_skill_levels(self.guild.id, self.opponent.id),
        )
        await interaction.response.edit_message(
            content=f"{self.challenger.mention} vs {self.opponent.mention}（ソロ 3vs3）",
            embed=_interactive_pvp_embed(session),
            view=InteractivePvpView(self.cog, session, self.challenger, self.opponent),
        )

    @discord.ui.button(label="3vs3 オートバトルで即決着", emoji="⚡", style=discord.ButtonStyle.success, row=1)
    async def btn_auto(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            await interaction.response.send_message("対戦参加者のみ開始できます。", ephemeral=True)
            return
        if not self._ready():
            await interaction.response.send_message("両者の選出が完了していません。", ephemeral=True)
            return
        pets_a = [p for s in self.picks[self.challenger.id] if (p := self.cog.store.get_pet_slot(self.guild.id, self.challenger.id, s))]
        pets_b = [p for s in self.picks[self.opponent.id] if (p := self.cog.store.get_pet_slot(self.guild.id, self.opponent.id, s))]
        self.stop()
        bt = is_battle_time(self.cog.store.get_pet_settings(self.guild.id))
        eq_a = self.cog.store.get_equipped(self.guild.id, self.challenger.id)
        eq_b = self.cog.store.get_equipped(self.guild.id, self.opponent.id)
        job_a, jxp_a = self.cog.store.get_job(self.guild.id, self.challenger.id, species=pets_a[0].species)
        job_b, jxp_b = self.cog.store.get_job(self.guild.id, self.opponent.id, species=pets_b[0].species)
        res = simulate_team_pvp_battle(
            self.challenger.id, self.challenger.display_name, pets_a,
            self.opponent.id, self.opponent.display_name, pets_b,
            equip_a=eq_a, equip_b=eq_b,
            job_a=job_a, job_lv_a=job_level_progress(jxp_a)[0],
            job_b=job_b, job_lv_b=job_level_progress(jxp_b)[0],
            equipped_skills_a=self.cog.store.get_equipped_skill_levels(self.guild.id, self.challenger.id),
            equipped_skills_b=self.cog.store.get_equipped_skill_levels(self.guild.id, self.opponent.id),
        )
        winner = self.challenger if res.winner_id == self.challenger.id else self.opponent
        loser = self.opponent if res.winner_id == self.challenger.id else self.challenger
        w_food, w_xp = (3, 3) if bt else (2, 2)
        l_food, l_xp = (2, 2) if bt else (1, 1)
        self.cog.store.apply_adventure_result(self.guild.id, winner.id, xp_gain=w_xp, food_gain=w_food, battle_win=1)
        self.cog.store.apply_adventure_result(self.guild.id, loser.id, xp_gain=l_xp, food_gain=l_food, battle_loss=1)
        self.cog.store.add_job_xp(self.guild.id, winner.id, 52 if bt else 35, species=pets_a[0].species if winner.id == self.challenger.id else pets_b[0].species)
        self.cog.store.add_job_xp(self.guild.id, loser.id, 30 if bt else 20, species=pets_a[0].species if loser.id == self.challenger.id else pets_b[0].species)

        embed = discord.Embed(
            title=f"🏆 ソロ3vs3 チーム戦 決着！（{res.turns}ターン）",
            description=(
                f"勝者: **{winner.display_name}**！\n"
                f"残存数: **{self.challenger.display_name}** `{res.remaining_a}/{res.total_a}匹` vs "
                f"**{self.opponent.display_name}** `{res.remaining_b}/{res.total_b}匹`"
            ),
            color=0xF1C40F,
        )
        embed.add_field(name="📜 バトルハイライト", value="\n".join(res.logs[-10:])[:1024], inline=False)
        embed.add_field(
            name="🎁 対戦報酬",
            value=f"🏆 **{winner.display_name}**: エサ+{w_food} / 成長+{w_xp}\n💪 **{loser.display_name}**: エサ+{l_food} / 成長+{l_xp}",
            inline=False,
        )
        await interaction.response.edit_message(content=None, embed=embed, view=None)


# ==============================================================================
# 2on2 タッグバトル ロビー＆選出ビュー
# ==============================================================================
class _TagPetPicker(discord.ui.View):
    def __init__(self, lobby: TagBattleLobbyView, user_id: int, party: list[Pet]) -> None:
        super().__init__(timeout=180)
        self.lobby = lobby
        self.user_id = user_id
        max_pick = min(2, len(party))
        opts = [
            discord.SelectOption(
                label=f"枠{p.slot}: {p.name}（Lv.{p.level} / {element_label(p.element)}）"[:100],
                value=str(p.slot),
                emoji=p.species_info["emoji"],
            )
            for p in party[:MAX_PARTY_SIZE]
        ]
        sel = discord.ui.Select(
            placeholder=f"タッグ戦に出すペットを {max_pick}匹 選択（1番手＋控え）",
            min_values=max_pick,
            max_values=max_pick,
            options=opts,
        )
        sel.callback = self._on_pick
        self.add_item(sel)

    async def _on_pick(self, interaction: discord.Interaction) -> None:
        slots = [int(v) for v in interaction.data["values"]]  # type: ignore[index]
        self.lobby.picks[self.user_id] = slots
        await interaction.response.edit_message(
            content=f"✅ タッグ戦の出撃ペット（枠 {', '.join(map(str, slots))}）を登録しました！",
            view=None,
        )
        await self.lobby.refresh()


class TagBattleLobbyView(discord.ui.View):
    """2on2 タッグバトル（チームA 2人 vs チームB 2人）募集＆開始ロビー。"""

    def __init__(self, cog: PetCog, guild: discord.Guild, host: discord.Member) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild = guild
        self.host = host
        self.team_a: list[discord.Member] = [host]
        self.team_b: list[discord.Member] = []
        self.picks: dict[int, list[int]] = {}
        self.message: discord.Message | None = None

        host_party = cog.store.get_party(guild.id, host.id)
        if host_party:
            self.picks[host.id] = [p.slot for p in host_party[:2]]

    def _fmt_team(self, members: list[discord.Member]) -> str:
        if not members:
            return "（募集中…）"
        out: list[str] = []
        for m in members:
            slots = self.picks.get(m.id, [])
            pets = [p for s in slots if (p := self.cog.store.get_pet_slot(self.guild.id, m.id, s))]
            ptxt = " / ".join(f"{p.species_info['emoji']}{p.name}({element_label(p.element)})" for p in pets) or "未選出"
            out.append(f"• **{m.display_name}**: {ptxt}")
        return "\n".join(out)

    def build_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="🤝 2on2 タッグバトル 募集ロビー",
            description=(
                "プレイヤー **2人 vs 2人** で戦うタッグバトル！\n"
                "各自6匹から **最大2匹（先発＋控え）** を選出し、すばやさ順＆5属性相性で戦います。\n"
                "先に相手チームのペットを全滅させたチームの勝利！"
            ),
            color=0x9B59B6,
        )
        embed.add_field(name=f"🅰️ チームA（{len(self.team_a)} / 2人）", value=self._fmt_team(self.team_a), inline=False)
        embed.add_field(name=f"🅱️ チームB（{len(self.team_b)} / 2人）", value=self._fmt_team(self.team_b), inline=False)
        return embed

    async def refresh(self) -> None:
        if self.message is not None:
            try:
                await self.message.edit(embed=self.build_embed(), view=self)
            except discord.HTTPException:
                pass

    def _join_team(self, member: discord.Member, side: str) -> str:
        self.team_a = [m for m in self.team_a if m.id != member.id]
        self.team_b = [m for m in self.team_b if m.id != member.id]
        target = self.team_a if side == "A" else self.team_b
        if len(target) >= 2:
            return f"⚠️ チーム{side}は満員（2/2人）です。"
        party = self.cog.store.get_party(self.guild.id, member.id)
        if not party:
            return "⚠️ 先に `/pet adopt` でペットを迎えてから参加してください。"
        target.append(member)
        if member.id not in self.picks:
            self.picks[member.id] = [p.slot for p in party[:2]]
        return f"✅ **{member.display_name}** が **チーム{side}** に参加しました！"

    @discord.ui.button(label="チームAに参加", emoji="🅰️", style=discord.ButtonStyle.primary, row=0)
    async def btn_a(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert isinstance(interaction.user, discord.Member)
        msg = self._join_team(interaction.user, "A")
        await interaction.response.edit_message(content=msg, embed=self.build_embed(), view=self)

    @discord.ui.button(label="チームBに参加", emoji="🅱️", style=discord.ButtonStyle.danger, row=0)
    async def btn_b(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert isinstance(interaction.user, discord.Member)
        msg = self._join_team(interaction.user, "B")
        await interaction.response.edit_message(content=msg, embed=self.build_embed(), view=self)

    @discord.ui.button(label="出撃ペット変更", emoji="🐾", style=discord.ButtonStyle.secondary, row=0)
    async def btn_pick(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        party = self.cog.store.get_party(self.guild.id, interaction.user.id)
        if not party:
            await interaction.response.send_message("ペットを所持していません。", ephemeral=True)
            return
        await interaction.response.send_message(
            "タッグ戦に出すペット（最大2匹）を選んでください：",
            view=_TagPetPicker(self, interaction.user.id, party),
            ephemeral=True,
        )

    @discord.ui.button(label="2on2 タッグ戦を開始！", emoji="⚔️", style=discord.ButtonStyle.success, row=1)
    async def btn_start(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if len(self.team_a) < 2 or len(self.team_b) < 2:
            await interaction.response.send_message(
                f"⚠️ 2on2 タッグ戦は **チームA 2人 vs チームB 2人** が揃うと開始できます（現在 A:{len(self.team_a)}人 / B:{len(self.team_b)}人）。",
                ephemeral=True,
            )
            return
        self.stop()

        def _pack(members: list[discord.Member]):
            entries = []
            for m in members:
                slots = self.picks.get(m.id, [])
                plist = [p for s in slots if (p := self.cog.store.get_pet_slot(self.guild.id, m.id, s))]
                if not plist:
                    plist = self.cog.store.get_party(self.guild.id, m.id)[:2]
                eq = self.cog.store.get_equipped(self.guild.id, m.id)
                jk, jxp = self.cog.store.get_job(self.guild.id, m.id, species=plist[0].species)
                sks = self.cog.store.get_equipped_skill_levels(self.guild.id, m.id)
                entries.append((m.id, m.display_name, plist, eq, jk, job_level_progress(jxp)[0], sks))
            return entries

        res = simulate_tag_pvp_battle(_pack(self.team_a), _pack(self.team_b))
        bt = is_battle_time(self.cog.store.get_pet_settings(self.guild.id))
        winners = self.team_a if res.winning_team == "A" else self.team_b
        losers = self.team_b if res.winning_team == "A" else self.team_a
        w_food, w_xp = (3, 3) if bt else (2, 2)
        l_food, l_xp = (2, 2) if bt else (1, 1)
        for m in winners:
            self.cog.store.apply_adventure_result(self.guild.id, m.id, xp_gain=w_xp, food_gain=w_food, battle_win=1)
            self.cog.store.add_job_xp(self.guild.id, m.id, 52 if bt else 35)
        for m in losers:
            self.cog.store.apply_adventure_result(self.guild.id, m.id, xp_gain=l_xp, food_gain=l_food, battle_loss=1)
            self.cog.store.add_job_xp(self.guild.id, m.id, 30 if bt else 20)

        w_names = " ＆ ".join(m.display_name for m in winners)
        l_names = " ＆ ".join(m.display_name for m in losers)
        embed = discord.Embed(
            title=f"🏆 2on2 タッグバトル決着！（{res.turns}ターン）",
            description=(
                f"🎉 **チーム{res.winning_team}（{w_names}）の勝利！**\n"
                f"残存数: 🅰️チームA `{res.remaining_a}/{res.total_a}匹` vs 🅱️チームB `{res.remaining_b}/{res.total_b}匹`"
            ),
            color=0xF1C40F,
        )
        embed.add_field(name="📜 バトルハイライト", value="\n".join(res.logs[-12:])[:1024], inline=False)
        embed.add_field(
            name="🎁 タッグ戦報酬",
            value=f"🏆 **{w_names}**: エサ+{w_food} / 成長+{w_xp}\n💪 **{l_names}**: エサ+{l_food} / 成長+{l_xp}",
            inline=False,
        )
        await interaction.response.edit_message(content=None, embed=embed, view=None)
