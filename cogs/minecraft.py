"""マイクラ風ミニゲーム Cog（ペット連動・採掘・モブ/エンドラ討伐・クラフト・マイルームコイン連携）。"""

from __future__ import annotations

import asyncio
import io
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.minecraft import (
    BIOMES,
    MC_MATERIALS,
    MC_RECIPES,
    PICKAXES,
    MinecraftStore,
    can_craft_mc,
    format_mc_cost,
    run_hunt_action,
    run_mine_action,
)
from utils.minecraft_image import render_minecraft_scene
from utils.myroom import RoomStore
from utils.pet_jobs import get_job_info, job_level_progress
from utils.pets import PetStore

logger = logging.getLogger("discord_bot.minecraft")

MINE_COOLDOWN_SEC = 8.0
HUNT_COOLDOWN_SEC = 12.0


def _mc_image_filename(biome: str, mines_total: int) -> str:
    return f"mc_{biome}_{mines_total}_{int(time.time() * 1000) % 100000}.png"


def _format_drops(drops: list[tuple[str, int]]) -> str:
    if not drops:
        return "なし"
    parts = []
    for key, qty in drops:
        m = MC_MATERIALS.get(key, {"emoji": "📦", "name": key})
        parts.append(f"{m['emoji']} **{m['name']}** ×{qty}")
    return " / ".join(parts)


class _SafeMcView(discord.ui.View):
    def __init__(self, cog: MinecraftCog, owner_id: int, *, timeout: float = 300) -> None:
        super().__init__(timeout=timeout)
        self.cog = cog
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "この画面は開いた本人のみ操作できます。自分の `/mc play` を使ってください。",
                ephemeral=True,
            )
            return False
        return True

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        logger.exception("マイクラUIの操作中にエラーが発生しました (item=%s)", item, exc_info=error)
        msg = "操作中にエラーが発生しました。もう一度お試しください。"
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message(msg, ephemeral=True)
            else:
                await interaction.followup.send(msg, ephemeral=True)
        except discord.HTTPException:
            pass


class McMainView(_SafeMcView):
    """マイクラ冒険メイン画面の操作ボタン。"""

    @discord.ui.button(label="採掘する", style=discord.ButtonStyle.primary, emoji="⛏️", row=0)
    async def mine_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.handle_mine(interaction, self.owner_id)

    @discord.ui.button(label="モブ討伐", style=discord.ButtonStyle.danger, emoji="⚔️", row=0)
    async def hunt_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.handle_hunt(interaction, self.owner_id)

    @discord.ui.button(label="バイオーム移動", style=discord.ButtonStyle.secondary, emoji="🌍", row=0)
    async def biome_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.open_biome_menu(interaction, self.owner_id)

    @discord.ui.button(label="クラフト", style=discord.ButtonStyle.success, emoji="🛠️", row=1)
    async def craft_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.open_craft_menu(interaction, self.owner_id)

    @discord.ui.button(label="持ち物・戦績", style=discord.ButtonStyle.secondary, emoji="🎒", row=1)
    async def status_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        embed = self.cog.build_status_embed(interaction.guild.id, self.owner_id)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class McBiomeSelectView(_SafeMcView):
    """バイオーム移動メニュー。"""

    def __init__(self, cog: MinecraftCog, owner_id: int, current_biome: str, pickaxe_tier: int) -> None:
        super().__init__(cog, owner_id, timeout=120)
        options: list[discord.SelectOption] = []
        for bkey, binfo in BIOMES.items():
            min_tier = int(binfo["min_tier"])
            unlocked = pickaxe_tier >= min_tier
            status = "現在地" if bkey == current_biome else ("移動可能" if unlocked else f"つるはしTier{min_tier}必要")
            options.append(
                discord.SelectOption(
                    label=f"{binfo['short']} ({status})",
                    value=bkey,
                    emoji=str(binfo["emoji"]),
                    description=str(binfo["name"])[:100],
                    default=(bkey == current_biome),
                )
            )
        select = discord.ui.Select(placeholder="移動先のバイオームを選択してください", options=options)
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        choice = interaction.data["values"][0]  # type: ignore[index]
        await self.cog.handle_biome_change(interaction, self.owner_id, choice)

    @discord.ui.button(label="冒険画面に戻る", style=discord.ButtonStyle.secondary, emoji="↩️", row=1)
    async def back_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.refresh_main_screen(interaction, self.owner_id, headline="冒険画面に戻りました！")


class McCraftSelectView(_SafeMcView):
    """つるはし強化＆ペット限定装備クラフトメニュー。"""

    def __init__(
        self,
        cog: MinecraftCog,
        owner_id: int,
        inv: dict[str, int],
        current_pickaxe: str,
        *,
        ephemeral_mode: bool = False,
    ) -> None:
        super().__init__(cog, owner_id, timeout=180)
        self.ephemeral_mode = ephemeral_mode
        cur_tier = int(PICKAXES[current_pickaxe]["tier"])
        options: list[discord.SelectOption] = []
        for rkey, rec in MC_RECIPES.items():
            craftable = can_craft_mc(inv, rkey)
            tag = "✅作成可" if craftable else "素材不足"
            if rec["kind"] == "pickaxe":
                target_tier = int(PICKAXES[str(rec["target"])]["tier"])
                if cur_tier >= target_tier:
                    tag = "所持済"
            options.append(
                discord.SelectOption(
                    label=f"{rec['name']} [{tag}]"[:100],
                    value=rkey,
                    emoji=str(rec["emoji"]),
                    description=str(rec["desc"])[:100],
                )
            )
        select = discord.ui.Select(placeholder="クラフトするアイテムを選択してください", options=options)
        select.callback = self._on_select
        self.add_item(select)

        if not ephemeral_mode:
            back = discord.ui.Button(label="冒険画面に戻る", style=discord.ButtonStyle.secondary, emoji="↩️", row=1)
            back.callback = self._on_back
            self.add_item(back)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        choice = interaction.data["values"][0]  # type: ignore[index]
        await self.cog.handle_craft(interaction, self.owner_id, choice, ephemeral_mode=self.ephemeral_mode)

    async def _on_back(self, interaction: discord.Interaction) -> None:
        await self.cog.refresh_main_screen(interaction, self.owner_id, headline="クラフト台から冒険画面に戻りました！")


class MinecraftCog(
    commands.GroupCog,
    group_name="mc",
    group_description="マイクラ風ミニゲーム（ペット連動・採掘・討伐・クラフト）",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self.store = MinecraftStore()
        self._fallback_pet_store: PetStore | None = None
        self._fallback_room_store: RoomStore | None = None
        self._mine_cd: dict[tuple[int, int], float] = {}
        self._hunt_cd: dict[tuple[int, int], float] = {}

    def _get_pet_store(self) -> PetStore:
        pet_cog = self.bot.get_cog("PetCog")
        if pet_cog is not None and hasattr(pet_cog, "store"):
            return pet_cog.store  # type: ignore[return-value]
        if self._fallback_pet_store is None:
            self._fallback_pet_store = PetStore()
        return self._fallback_pet_store

    def _get_room_store(self) -> RoomStore:
        room_cog = self.bot.get_cog("MyRoomCog")
        if room_cog is not None and hasattr(room_cog, "store"):
            return room_cog.store  # type: ignore[return-value]
        if self._fallback_room_store is None:
            self._fallback_room_store = RoomStore()
        return self._fallback_room_store

    async def cog_unload(self) -> None:
        self.store.close()
        if self._fallback_pet_store is not None:
            self._fallback_pet_store.close()
        if self._fallback_room_store is not None:
            self._fallback_room_store.close()

    def _pet_context(self, guild_id: int, user_id: int):
        pstore = self._get_pet_store()
        pet = pstore.get(guild_id, user_id)
        if pet is None:
            return None, None, 1, "", None, None
        job_key, job_xp = pstore.get_job(guild_id, user_id, species=pet.species)
        job_lv, _, _ = job_level_progress(job_xp)
        jinfo = get_job_info(job_key)
        job_label = f"{jinfo['name']} JLv.{job_lv}"
        accessory = pstore.get_accessory(guild_id, user_id)
        equipped = pstore.get_equipped(guild_id, user_id)
        return pet, job_key, job_lv, job_label, accessory, equipped

    async def _render_main_payload(
        self,
        guild_id: int,
        user_id: int,
        *,
        headline: str = "ブロックの世界をペットと冒険しよう！",
        detail_lines: list[str] | None = None,
    ) -> tuple[discord.Embed, discord.File]:
        prof = self.store.get_profile(guild_id, user_id)
        inv = self.store.get_inventory(guild_id, user_id)
        pet, _job_key, _job_lv, job_label, accessory, _equipped = self._pet_context(guild_id, user_id)

        png_bytes = await asyncio.to_thread(
            render_minecraft_scene,
            prof,
            inv,
            pet,
            job_label=job_label,
            accessory=accessory,
            headline=headline,
        )
        fname = _mc_image_filename(prof.biome, prof.mines_total)
        file = discord.File(io.BytesIO(png_bytes), filename=fname)

        binfo = BIOMES[prof.biome]
        pinfo = PICKAXES[prof.pickaxe]
        embed = discord.Embed(
            title=f"{binfo['emoji']} マイクラ冒険 — {binfo['short']}",
            description="\n".join(detail_lines) if detail_lines else headline,
            color=discord.Color.from_rgb(86, 178, 92),
        )
        pet_text = (
            f"🐾 **{pet.name}** Lv.{pet.level}（{job_label}）"
            if pet is not None
            else "未所持（`/pet adopt` でペットを迎えると採掘＆討伐が解放！）"
        )
        embed.add_field(
            name="⛏️ 現在の装備",
            value=f"{pinfo['emoji']} **{pinfo['name']}**（採掘力 {pinfo['power']}）",
            inline=True,
        )
        embed.add_field(
            name="🐾 相棒ペット",
            value=pet_text,
            inline=True,
        )
        embed.set_image(url=f"attachment://{fname}")
        embed.set_footer(text=f"総採掘: {prof.mines_total}回 | 討伐: {prof.mobs_killed}体 | エンドラ: {prof.dragons_killed}体")
        return embed, file

    def build_status_embed(self, guild_id: int, user_id: int) -> discord.Embed:
        prof = self.store.get_profile(guild_id, user_id)
        inv = self.store.get_inventory(guild_id, user_id)
        binfo = BIOMES[prof.biome]
        pinfo = PICKAXES[prof.pickaxe]
        pet, _jk, _jlv, job_label, _acc, _eq = self._pet_context(guild_id, user_id)

        mat_lines = []
        for k, m in MC_MATERIALS.items():
            q = inv.get(k, 0)
            if q > 0:
                mat_lines.append(f"{m['emoji']} {m['name']}: **{q}**")
        mat_text = "\n".join(mat_lines) if mat_lines else "まだ素材を持っていません。`/mc play` で採掘しよう！"

        embed = discord.Embed(
            title="🎒 マイクラ冒険ステータス＆持ち物",
            color=discord.Color.from_rgb(76, 162, 224),
        )
        embed.add_field(
            name="📍 現在地・道具",
            value=f"バイオーム: {binfo['emoji']} **{binfo['name']}**\nつるはし: {pinfo['emoji']} **{pinfo['name']}**（Tier {pinfo['tier']}）",
            inline=False,
        )
        embed.add_field(
            name="📊 冒険記録",
            value=f"⛏️ 採掘回数: **{prof.mines_total}**回\n⚔️ モブ討伐: **{prof.mobs_killed}**体\n🐉 エンドラ討伐: **{prof.dragons_killed}**体",
            inline=True,
        )
        embed.add_field(
            name="🐾 ペット連動",
            value=f"**{pet.name}** Lv.{pet.level}\n{job_label}" if pet else "ペット未所持（`/pet adopt`）",
            inline=True,
        )
        embed.add_field(name="📦 所持鉱石・素材", value=mat_text, inline=False)
        return embed

    def build_craft_embed(self, guild_id: int, user_id: int, notice: str | None = None) -> discord.Embed:
        prof = self.store.get_profile(guild_id, user_id)
        inv = self.store.get_inventory(guild_id, user_id)
        cur_tier = int(PICKAXES[prof.pickaxe]["tier"])
        lines: list[str] = []
        if notice:
            lines.append(notice)
            lines.append("")
        lines.append("**⛏️ つるはし強化（上位バイオーム解放）**")
        for rkey, rec in MC_RECIPES.items():
            if rec["kind"] != "pickaxe":
                continue
            target_tier = int(PICKAXES[str(rec["target"])]["tier"])
            mark = "🏅所持済" if cur_tier >= target_tier else ("✅" if can_craft_mc(inv, rkey) else "⬜")
            lines.append(f"{mark} {rec['emoji']} **{rec['name']}** — {format_mc_cost(rkey, inv)}")
        lines.append("")
        lines.append("**🐾 ペット限定アイテム＆装備（`/pet bag` で使用・装備）**")
        for rkey, rec in MC_RECIPES.items():
            if rec["kind"] != "pet_item":
                continue
            mark = "✅" if can_craft_mc(inv, rkey) else "⬜"
            lines.append(f"{mark} {rec['emoji']} **{rec['name']}** — {format_mc_cost(rkey, inv)}")

        return discord.Embed(
            title="🛠️ マイクラ・クラフト台",
            description="\n".join(lines),
            color=discord.Color.from_rgb(232, 168, 72),
        )

    async def refresh_main_screen(
        self,
        interaction: discord.Interaction,
        owner_id: int,
        *,
        headline: str,
        detail_lines: list[str] | None = None,
    ) -> None:
        if interaction.guild is None:
            return
        await interaction.response.defer()
        embed, file = await self._render_main_payload(
            interaction.guild.id,
            owner_id,
            headline=headline,
            detail_lines=detail_lines,
        )
        await interaction.edit_original_response(
            embed=embed,
            attachments=[file],
            view=McMainView(self, owner_id),
        )

    async def handle_mine(self, interaction: discord.Interaction, owner_id: int) -> None:
        if interaction.guild is None:
            return
        key = (interaction.guild.id, owner_id)
        now = time.monotonic()
        left = MINE_COOLDOWN_SEC - (now - self._mine_cd.get(key, 0.0))
        if left > 0:
            await interaction.response.send_message(
                f"⛏️ 採掘のクールダウン中です（あと **{left:.1f}秒**）。",
                ephemeral=True,
            )
            return
        self._mine_cd[key] = now
        await interaction.response.defer()

        gid = interaction.guild.id
        prof = self.store.get_profile(gid, owner_id)
        pet, job_key, job_lv, _job_label, _acc, _eq = self._pet_context(gid, owner_id)
        outcome = run_mine_action(prof, pet, job_key=job_key, job_level=job_lv)

        for mat_key, qty in outcome.drops:
            self.store.add_material(gid, owner_id, mat_key, qty)
        self.store.add_stats(gid, owner_id, mines=1)

        total_coins = self._get_room_store().add_coins(gid, owner_id, outcome.coins)
        reward_notes = [
            f"📦 獲得素材: {_format_drops(outcome.drops)}",
            f"🪙 マイルームコイン **+{outcome.coins}**（所持 {total_coins}）",
            outcome.pet_bonus_note,
        ]

        if pet is not None:
            pstore = self._get_pet_store()
            updated_pet, old_lv, new_lv = pstore.apply_adventure_result(
                gid,
                owner_id,
                xp_gain=outcome.pet_xp,
                food_gain=0,
                energy_cost=1.5,
                hunger_cost=1.0,
            )
            _jk, _nxp, old_jlv, new_jlv = pstore.add_job_xp(gid, owner_id, outcome.job_xp, species=pet.species)
            if outcome.pet_xp > 0 or outcome.job_xp > 0:
                xp_msg = f"✨ ペット成長 +{outcome.pet_xp} / ジョブXP +{outcome.job_xp}"
                if updated_pet and new_lv > old_lv:
                    xp_msg += f" 🎉 **Lv.{new_lv} に成長！**"
                if new_jlv > old_jlv:
                    xp_msg += f" 🌟 **ジョブLv.{new_jlv}！**"
                reward_notes.append(xp_msg)
            if updated_pet and new_lv > old_lv:
                pet_cog = self.bot.get_cog("PetCog")
                if pet_cog is not None and hasattr(pet_cog, "_maybe_celebrate_final_evolution"):
                    await pet_cog._maybe_celebrate_final_evolution(  # type: ignore[attr-defined]
                        interaction.guild, interaction.user, updated_pet, old_lv, new_lv
                    )

        embed, file = await self._render_main_payload(
            gid,
            owner_id,
            headline=outcome.headline,
            detail_lines=reward_notes,
        )
        await interaction.edit_original_response(
            embed=embed,
            attachments=[file],
            view=McMainView(self, owner_id),
        )

    async def handle_hunt(self, interaction: discord.Interaction, owner_id: int) -> None:
        if interaction.guild is None:
            return
        gid = interaction.guild.id
        pet, job_key, job_lv, _job_label, _acc, equipped = self._pet_context(gid, owner_id)
        if pet is None:
            await interaction.response.send_message(
                "⚔️ モブ討伐にはペットの同行が必要です！先に `/pet adopt` でペットを迎えてください。",
                ephemeral=True,
            )
            return

        key = (gid, owner_id)
        now = time.monotonic()
        left = HUNT_COOLDOWN_SEC - (now - self._hunt_cd.get(key, 0.0))
        if left > 0:
            await interaction.response.send_message(
                f"⚔️ 討伐のクールダウン中です（あと **{left:.1f}秒**）。",
                ephemeral=True,
            )
            return
        self._hunt_cd[key] = now
        await interaction.response.defer()

        prof = self.store.get_profile(gid, owner_id)
        outcome = run_hunt_action(
            prof,
            pet,
            equipped_key=equipped,
            job_key=job_key,
            job_level=job_lv,
        )

        for mat_key, qty in outcome.drops:
            self.store.add_material(gid, owner_id, mat_key, qty)
        if outcome.victory:
            self.store.add_stats(
                gid,
                owner_id,
                mobs=1,
                dragons=1 if outcome.is_dragon else 0,
            )

        total_coins = self._get_room_store().add_coins(gid, owner_id, outcome.coins)
        pstore = self._get_pet_store()
        updated_pet, old_lv, new_lv = pstore.apply_adventure_result(
            gid,
            owner_id,
            xp_gain=outcome.pet_xp,
            food_gain=outcome.pet_food,
            energy_cost=4.0,
            hunger_cost=3.0,
        )
        _jk, _nxp, old_jlv, new_jlv = pstore.add_job_xp(gid, owner_id, outcome.job_xp, species=pet.species)

        lines = list(outcome.logs)
        lines.append("")
        if outcome.victory:
            lines.append(f"🎁 戦利品: {_format_drops(outcome.drops)}")
        lines.append(
            f"🪙 コイン **+{outcome.coins}**（計 {total_coins}） / "
            f"✨ 成長 **+{outcome.pet_xp}** / 🍖 エサ **+{outcome.pet_food}** / 🌟 ジョブXP **+{outcome.job_xp}**"
        )
        if updated_pet and new_lv > old_lv:
            lines.append(f"🎉 **{pet.name} が Lv.{new_lv} にレベルアップ！**")
        if new_jlv > old_jlv:
            lines.append(f"🌟 **ジョブレベルが Lv.{new_jlv} にアップ！**")

        if updated_pet and new_lv > old_lv:
            pet_cog = self.bot.get_cog("PetCog")
            if pet_cog is not None and hasattr(pet_cog, "_maybe_celebrate_final_evolution"):
                await pet_cog._maybe_celebrate_final_evolution(  # type: ignore[attr-defined]
                    interaction.guild, interaction.user, updated_pet, old_lv, new_lv
                )

        embed, file = await self._render_main_payload(
            gid,
            owner_id,
            headline=outcome.headline,
            detail_lines=lines,
        )
        await interaction.edit_original_response(
            embed=embed,
            attachments=[file],
            view=McMainView(self, owner_id),
        )

    async def open_biome_menu(self, interaction: discord.Interaction, owner_id: int) -> None:
        if interaction.guild is None:
            return
        prof = self.store.get_profile(interaction.guild.id, owner_id)
        tier = int(PICKAXES[prof.pickaxe]["tier"])
        lines = []
        for bkey, binfo in BIOMES.items():
            req = int(binfo["min_tier"])
            state = "📍現在地" if bkey == prof.biome else ("✅解放済" if tier >= req else f"🔒要つるはしTier{req}")
            lines.append(f"{state} {binfo['emoji']} **{binfo['name']}**")
        embed = discord.Embed(
            title="🌍 バイオーム移動",
            description="\n".join(lines),
            color=discord.Color.from_rgb(92, 168, 232),
        )
        await interaction.response.edit_message(
            embed=embed,
            view=McBiomeSelectView(self, owner_id, prof.biome, tier),
        )

    async def handle_biome_change(self, interaction: discord.Interaction, owner_id: int, biome_key: str) -> None:
        if interaction.guild is None or biome_key not in BIOMES:
            return
        prof = self.store.get_profile(interaction.guild.id, owner_id)
        tier = int(PICKAXES[prof.pickaxe]["tier"])
        req = int(BIOMES[biome_key]["min_tier"])
        if tier < req:
            await interaction.response.send_message(
                f"🔒 **{BIOMES[biome_key]['short']}** へ行くには、Tier {req} 以上のつるはしが必要です！クラフトで強化しよう。",
                ephemeral=True,
            )
            return
        self.store.set_biome(interaction.guild.id, owner_id, biome_key)
        binfo = BIOMES[biome_key]
        await self.refresh_main_screen(
            interaction,
            owner_id,
            headline=f"{binfo['short']} へ移動した！",
            detail_lines=[f"{binfo['emoji']} **{binfo['name']}** に到着しました！採掘やモブ討伐に挑戦しよう！"],
        )

    async def open_craft_menu(self, interaction: discord.Interaction, owner_id: int) -> None:
        if interaction.guild is None:
            return
        gid = interaction.guild.id
        prof = self.store.get_profile(gid, owner_id)
        inv = self.store.get_inventory(gid, owner_id)
        embed = self.build_craft_embed(gid, owner_id)
        await interaction.response.edit_message(
            embed=embed,
            view=McCraftSelectView(self, owner_id, inv, prof.pickaxe, ephemeral_mode=False),
        )

    async def handle_craft(
        self,
        interaction: discord.Interaction,
        owner_id: int,
        recipe_key: str,
        *,
        ephemeral_mode: bool = False,
    ) -> None:
        if interaction.guild is None or recipe_key not in MC_RECIPES:
            return
        gid = interaction.guild.id
        rec = MC_RECIPES[recipe_key]
        prof = self.store.get_profile(gid, owner_id)

        if rec["kind"] == "pickaxe":
            target_pick = str(rec["target"])
            cur_tier = int(PICKAXES[prof.pickaxe]["tier"])
            target_tier = int(PICKAXES[target_pick]["tier"])
            if cur_tier >= target_tier:
                await interaction.response.send_message(
                    f"すでに同等以上のつるはし（{PICKAXES[prof.pickaxe]['name']}）を持っています！",
                    ephemeral=True,
                )
                return

        cost: dict[str, int] = rec["cost"]  # type: ignore[assignment]
        if not self.store.consume_materials(gid, owner_id, cost):
            await interaction.response.send_message(
                f"素材が足りません！（必要: {format_mc_cost(recipe_key, self.store.get_inventory(gid, owner_id))}）",
                ephemeral=True,
            )
            return

        if rec["kind"] == "pickaxe":
            target_pick = str(rec["target"])
            self.store.set_pickaxe(gid, owner_id, target_pick)
            notice = f"🎉 **{rec['emoji']} {rec['name']}** をクラフトして装備しました！"
        else:
            pet_item_key = str(rec["target"])
            self._get_pet_store().add_item(gid, owner_id, pet_item_key, 1)
            notice = f"🎉 **{rec['emoji']} {rec['name']}** をクラフトしました！`/pet bag` からペットに使えます！"

        new_prof = self.store.get_profile(gid, owner_id)
        new_inv = self.store.get_inventory(gid, owner_id)
        embed = self.build_craft_embed(gid, owner_id, notice=notice)
        await interaction.response.edit_message(
            embed=embed,
            view=McCraftSelectView(self, owner_id, new_inv, new_prof.pickaxe, ephemeral_mode=ephemeral_mode),
        )

    @app_commands.command(name="play", description="ペットと一緒にマイクラ風ミニゲームを遊びます")
    @app_commands.guild_only()
    async def play(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        await interaction.response.defer()
        embed, file = await self._render_main_payload(interaction.guild.id, interaction.user.id)
        await interaction.followup.send(
            embed=embed,
            file=file,
            view=McMainView(self, interaction.user.id),
        )

    @app_commands.command(name="craft", description="マイクラのつるはしやペット限定装備をクラフトします")
    @app_commands.guild_only()
    async def craft(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid = interaction.guild.id
        uid = interaction.user.id
        prof = self.store.get_profile(gid, uid)
        inv = self.store.get_inventory(gid, uid)
        embed = self.build_craft_embed(gid, uid)
        await interaction.response.send_message(
            embed=embed,
            view=McCraftSelectView(self, uid, inv, prof.pickaxe, ephemeral_mode=True),
            ephemeral=True,
        )

    @app_commands.command(name="status", description="マイクラの所持素材・つるはし・討伐戦績を確認します")
    @app_commands.guild_only()
    async def status(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        embed = self.build_status_embed(interaction.guild.id, interaction.user.id)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MinecraftCog(bot))
