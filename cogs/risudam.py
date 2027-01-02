"""オリジナル機甲リス「リスダム」専用コマンド（/risudam dungeon / raid / hangar）。"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from utils.pet_adventure import (
    ITEMS,
    RISUDAM_DUNGEONS,
    RISUDAM_RAIDS,
    RaidSession,
    is_battle_time,
)
from utils.pet_elements import BOSS_ELEMENTS, DUNGEON_ELEMENTS, advantageous_element_against, element_label
from utils.pet_interactive import DungeonExploreSession
from utils.pet_jobs import job_level_progress
from utils.pet_party_ui import DungeonPetSelectView
from utils.pets import PetStore

if TYPE_CHECKING:
    from cogs.pets import PetCog

logger = logging.getLogger("discord_bot")

RISUDAM_DUNGEON_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（推奨 Lv.{info['rec_level']}〜）", value=key)
    for key, info in RISUDAM_DUNGEONS.items()
]

RISUDAM_RAID_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（HP {info['max_hp']:,}）", value=key)
    for key, info in RISUDAM_RAIDS.items()
]

# リスダム格納庫での機甲武装開発レシピ
RISUDAM_RECIPES: dict[str, dict] = {
    "beam_saber": {"cost": {"gundarium_alloy": 2}},
    "all_range_funnel": {"cost": {"gundarium_alloy": 2, "psycho_shard": 2}},
    "i_field_gen": {"cost": {"gundarium_alloy": 3, "psycho_shard": 2}},
    "twin_buster_rifle": {"cost": {"gundarium_alloy": 3, "solar_core": 3}},
    "twin_satellite_cannon": {"cost": {"solar_core": 3, "permet_crystal": 3}},
    "photon_torpedo": {"cost": {"psycho_shard": 3, "permet_crystal": 3, "nanomachine_dust": 2}},
    "moonlight_butterfly_unit": {"cost": {"solar_core": 3, "permet_crystal": 3, "nanomachine_dust": 4}},
}


def _can_craft_risudam(inv: dict[str, int], item_key: str) -> bool:
    rec = RISUDAM_RECIPES.get(item_key)
    if not rec:
        return False
    return all(inv.get(mat, 0) >= qty for mat, qty in rec["cost"].items())


def _format_risudam_cost(inv: dict[str, int], item_key: str) -> str:
    rec = RISUDAM_RECIPES[item_key]
    parts = []
    for mat, qty in rec["cost"].items():
        mi = ITEMS.get(mat, {"emoji": "🔩", "name": mat})
        have = inv.get(mat, 0)
        parts.append(f"{mi['emoji']}{mi['name']} {have}/{qty}")
    return " / ".join(parts)


class RisudamCraftView(discord.ui.View):
    def __init__(self, store: PetStore, guild_id: int, user_id: int, display_name: str) -> None:
        super().__init__(timeout=180)
        self.store = store
        self.guild_id = guild_id
        self.user_id = user_id
        self.display_name = display_name
        self._build()

    def _build(self) -> None:
        self.clear_items()
        inv = self.store.get_inventory(self.guild_id, self.user_id)
        opts: list[discord.SelectOption] = []
        for ikey in RISUDAM_RECIPES:
            info = ITEMS[ikey]
            ok = _can_craft_risudam(inv, ikey)
            tag = "✅" if ok else "🔒"
            opts.append(
                discord.SelectOption(
                    label=f"{tag} {info['name']}"[:100],
                    value=ikey,
                    emoji=str(info["emoji"]),
                    description=_format_risudam_cost(inv, ikey)[:100],
                )
            )
        sel = discord.ui.Select(placeholder="🛠️ 開発・製造するリスダム武装を選択", options=opts, row=0)
        sel.callback = self._on_craft
        self.add_item(sel)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人の格納庫のみ操作できます。", ephemeral=True)
            return False
        return True

    async def _on_craft(self, interaction: discord.Interaction) -> None:
        ikey = str(interaction.data["values"][0])  # type: ignore[index]
        inv = self.store.get_inventory(self.guild_id, self.user_id)
        if not _can_craft_risudam(inv, ikey):
            await interaction.response.send_message(
                f"⚠️ 素材が足りません！（必要: {_format_risudam_cost(inv, ikey)}）",
                ephemeral=True,
            )
            return
        for mat, qty in RISUDAM_RECIPES[ikey]["cost"].items():
            self.store.consume_item(self.guild_id, self.user_id, mat, qty)
        self.store.add_item(self.guild_id, self.user_id, ikey, 1)
        info = ITEMS[ikey]
        self._build()
        await interaction.response.edit_message(
            embed=_build_hangar_embed(
                self.store,
                self.guild_id,
                self.user_id,
                self.display_name,
                notice=f"🎉 {info['emoji']} **{info['name']}** を開発しました！ `/pet bag` から装備できます！",
            ),
            view=self,
        )


def _build_hangar_embed(
    store: PetStore,
    guild_id: int,
    user_id: int,
    display_name: str,
    *,
    notice: str | None = None,
) -> discord.Embed:
    party = store.get_party(guild_id, user_id)
    inv = store.get_inventory(guild_id, user_id)
    mechas = [p for p in party if p.is_mecha]
    mecha_lines = [
        f"`枠{p.slot}` {p.species_info['emoji']} **{p.display_name_with_shiny}**（Lv.{p.level} / {element_label(p.element)}）"
        for p in mechas
    ]
    mat_keys = ("gundarium_alloy", "psycho_shard", "solar_core", "permet_crystal", "nanomachine_dust")
    mat_lines = [
        f"{ITEMS[k]['emoji']} **{ITEMS[k]['name']}**: {inv.get(k, 0)}個"
        for k in mat_keys
    ]
    rec_lines = [
        f"{'✅' if _can_craft_risudam(inv, k) else '🔒'} {ITEMS[k]['emoji']} **{ITEMS[k]['name']}** — {_format_risudam_cost(inv, k)}"
        for k in RISUDAM_RECIPES
    ]
    hdr = f"{notice}\n\n" if notice else ""
    embed = discord.Embed(
        title=f"🐿️🤖 {display_name} のリスダム格納庫（ハンガー）",
        description=(
            f"{hdr}`/risudam dungeon` や `/risudam raid` で集めた星鋼素材から、強力なリスダム専用武装を開発できます！\n"
            "また、`/pet skill` から **ハイパーブースト・リミッター解除・リス・リンク・ツイン・スターバスター・ツイン・ムーンキャノン・アストラル・トルピード・星塵の蝶翼** を習得できます！"
        ),
        color=0x3498DB,
    )
    embed.add_field(
        name=f"🚀 配備中のリスダム機体（{len(mechas)} / 8種）",
        value="\n".join(mecha_lines) if mecha_lines else "まだリスダム機体が配備されていません。`/risudam dungeon` / `/risudam raid` でリスダムコアを入手しよう！",
        inline=False,
    )
    embed.add_field(name="🔩 所持リスダム素材", value=" ／ ".join(mat_lines), inline=False)
    embed.add_field(name="🛠️ 開発可能な専用武装", value="\n".join(rec_lines)[:1024], inline=False)
    return embed


class RisudamCog(commands.GroupCog, group_name="risudam", group_description="オリジナル機甲リス「リスダム」の軌道要塞・巨大機甲レイド・格納庫"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = PetStore()
        super().__init__()

    def cog_unload(self) -> None:
        self.store.close()

    def _pet_cog(self) -> PetCog | None:
        return self.bot.get_cog("PetCog")  # type: ignore[return-value]

    @app_commands.command(name="dungeon", description="リスダム軌道要塞ダンジョン（全6ステージ）へ出撃し、素材・武装・リスダムコアを狙います")
    @app_commands.describe(stage="出撃する軌道要塞ステージ")
    @app_commands.choices(stage=RISUDAM_DUNGEON_CHOICES)
    @app_commands.guild_only()
    async def risudam_dungeon(
        self,
        interaction: discord.Interaction,
        stage: app_commands.Choice[str],
    ) -> None:
        assert interaction.guild is not None
        pet_cog = self._pet_cog()
        if pet_cog is None:
            await interaction.response.send_message("⚠️ ペットシステムが起動していません。", ephemeral=True)
            return

        guild = interaction.guild
        member = interaction.user
        pet = pet_cog.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return

        from cogs.pets import DUNGEON_COOLDOWN_SEC, DungeonExploreView, _dungeon_explore_embed

        bt = is_battle_time(pet_cog.store.get_pet_settings(guild.id))
        cd_sec = DUNGEON_COOLDOWN_SEC // 2 if bt else DUNGEON_COOLDOWN_SEC
        cd_key = (guild.id, member.id)
        now = time.monotonic()
        left = cd_sec - (now - pet_cog._dungeon_cooldowns.get(cd_key, 0.0))
        if left > 0:
            mins, secs = divmod(int(left + 0.99), 60)
            await interaction.response.send_message(
                f"⏳ 次の出撃まであと **{mins}分{secs}秒** 待ってください。", ephemeral=True
            )
            return
        pet_cog._dungeon_cooldowns[cd_key] = now

        party = pet_cog.store.get_party(guild.id, member.id)
        if len(party) > 1:
            d_el = DUNGEON_ELEMENTS.get(stage.value, "fire")
            adv = advantageous_element_against(d_el)
            await interaction.response.send_message(
                f"🛰️ **{RISUDAM_DUNGEONS[stage.value]['name']}**（敵属性: **{element_label(d_el)}** ／ 有利: **{element_label(adv)}**）\n"
                "出撃する機体／ペットを1匹選んでください：",
                view=DungeonPetSelectView(pet_cog, guild.id, member.id, stage.value, bt, party),
            )
            return

        equipped = pet_cog.store.get_equipped(guild.id, member.id)
        jkey, jxp = pet_cog.store.get_job(guild.id, member.id, species=pet.species)
        session = DungeonExploreSession.create(
            guild.id,
            member.id,
            pet,
            stage.value,
            equipped_key=equipped,
            battle_time=bt,
            job_key=jkey,
            job_level=job_level_progress(jxp)[0],
            equipped_skills=pet_cog.store.get_equipped_skill_levels(guild.id, member.id),
        )
        await interaction.response.send_message(
            embed=_dungeon_explore_embed(session),
            view=DungeonExploreView(pet_cog, session),
        )

    @app_commands.command(name="raid", description="巨大機甲要塞＆エース機レイドボス（最大HP350万！）を召喚します")
    @app_commands.describe(boss="出現させる巨大機甲ボス")
    @app_commands.choices(boss=RISUDAM_RAID_CHOICES)
    @app_commands.guild_only()
    async def risudam_raid(
        self,
        interaction: discord.Interaction,
        boss: app_commands.Choice[str],
    ) -> None:
        assert interaction.guild is not None
        assert interaction.channel is not None
        pet_cog = self._pet_cog()
        if pet_cog is None:
            await interaction.response.send_message("⚠️ ペットシステムが起動していません。", ephemeral=True)
            return

        from cogs.pets import RaidBossView, build_raid_embed

        existing = pet_cog._active_raids.get(interaction.channel.id)
        if existing is not None and not existing.finished and time.time() < existing.ends_at:
            await interaction.response.send_message(
                f"このチャンネルではすでに **{existing.boss_name}** と交戦中です！",
                ephemeral=True,
            )
            return

        session = RaidSession.create(interaction.guild.id, interaction.channel.id, boss.value)
        pet_cog._active_raids[interaction.channel.id] = session
        view = RaidBossView(pet_cog, session)
        b_el = BOSS_ELEMENTS.get(boss.value, "dark")
        adv = advantageous_element_against(b_el)
        await interaction.response.send_message(
            content=(
                f"🚨 **【リスダム宙域・緊急警報】巨大機甲ボスが接近中！**\n"
                f"敵属性: **{element_label(b_el)}**（有利: **{element_label(adv)}**）— 連携チェイン＆合体技＆星感覚醒で迎撃せよ！"
            ),
            embed=build_raid_embed(session, interaction.guild),
            view=view,
        )
        view.message = await interaction.original_response()

    @app_commands.command(name="hangar", description="リスダム格納庫を開き、配備中の機体確認＆専用武装の開発を行います")
    @app_commands.guild_only()
    async def risudam_hangar(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        embed = _build_hangar_embed(self.store, interaction.guild.id, interaction.user.id, interaction.user.display_name)
        view = RisudamCraftView(self.store, interaction.guild.id, interaction.user.id, interaction.user.display_name)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RisudamCog(bot))
