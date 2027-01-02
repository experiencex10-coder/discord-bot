"""ペット飼育。公開の選択パネルと、本人専用のお世話パネル。"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from datetime import datetime, timedelta, timezone

from utils.pet_adventure import (
    DUNGEONS,
    ITEMS,
    JST,
    RAID_TIERS,
    CombatStats,
    RaidSession,
    combat_power,
    compute_combat_stats,
    hp_bar,
    is_battle_time,
    roll_dungeon_pet_drop,
    roll_raid_pet_drop,
    roll_scout,
    simulate_dungeon,
    simulate_pvp_battle,
)
from utils.pet_image import (
    render_final_evolution_card,
    render_pet_gif,
    render_pet_image,
    render_species_board,
)
from utils.pet_rpg_battle import (
    RPG_BOSSES,
    RPG_JOBS,
    RPG_SUPPLIES,
    RPG_TACTICS,
    RpgBattleSession,
    TurnOutcome,
    build_party_member,
    render_rpg_battle_png,
    render_rpg_turn_gif,
)
from utils.pet_interactive import (
    CRAFT_RECIPES,
    DungeonExploreSession,
    InteractivePvpSession,
    PVP_MOVES,
    can_craft,
    format_recipe_cost,
)
from utils.pet_jobs import (
    ALL_JOBS,
    BASE_JOB_KEYS,
    PROMOTION_LEVEL,
    available_promotions,
    get_job_info,
    job_level_progress,
)
from utils.pets import (
    ACTION_LABELS,
    FOOD_MAX,
    MECHA_SPECIES,
    MYTHICAL_SPECIES,
    NAME_MAX,
    PET_ACCESSORIES,
    SPECIAL_SPECIES,
    SPECIES,
    VC_SECONDS_PER_FOOD,
    Pet,
    PetStore,
    evolution_stage,
    growth_stage,
    level_progress,
    mood_text,
    stat_bar,
)

from utils.pet_elements import (
    BOSS_ELEMENTS,
    DUNGEON_ELEMENTS,
    ELEMENTS,
    advantageous_element_against,
    element_label,
)
from utils.pet_party_ui import (
    DungeonPetSelectView,
    PetPartyView,
    RaidPetPickView,
    SoloTeamSelectView,
    TagBattleLobbyView,
    build_party_embed,
)
from utils.pets import MAX_PARTY_SIZE

logger = logging.getLogger("discord_bot")

SPECIES_CHOICES = [
    app_commands.Choice(name=f"{info['emoji']} {info['name']}", value=key)
    for key, info in SPECIES.items()
]

ELEMENT_CHOICES = [
    app_commands.Choice(name=f"{info['emoji']} {info['name']}属性", value=key)
    for key, info in ELEMENTS.items()
]

DUNGEON_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（推奨 Lv.{info['rec_level']}〜）", value=key)
    for key, info in sorted(DUNGEONS.items(), key=lambda kv: int(kv[1]["rec_level"]))
]

RAID_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（HP {info['max_hp']:,}）", value=key)
    for key, info in RAID_TIERS.items()
]

RPG_SOLO_BOSS_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（{info['level_text']} / HP {info['max_hp']:,}）", value=key)
    for key, info in RPG_BOSSES.items()
    if info["mode"] == "solo"
]

RPG_COOP_BOSS_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（{info['level_text']} / HP {info['max_hp']:,}）", value=key)
    for key, info in RPG_BOSSES.items()
    if info["mode"] == "coop"
]

RPG_JOB_CHOICES = [
    app_commands.Choice(name=f"{ALL_JOBS[key]['emoji']} {ALL_JOBS[key]['name']}", value=key)
    for key in BASE_JOB_KEYS
]

WEEKDAY_CHOICES = [
    app_commands.Choice(name="毎日", value=-1),
    app_commands.Choice(name="月曜", value=0),
    app_commands.Choice(name="火曜", value=1),
    app_commands.Choice(name="水曜", value=2),
    app_commands.Choice(name="木曜", value=3),
    app_commands.Choice(name="金曜", value=4),
    app_commands.Choice(name="土曜", value=5),
    app_commands.Choice(name="日曜", value=6),
]

WEEKDAY_LABELS = {-1: "毎日", 0: "月曜", 1: "火曜", 2: "水曜", 3: "木曜", 4: "金曜", 5: "土曜", 6: "日曜"}

PVP_COOLDOWN_SEC = 3 * 60
DUNGEON_COOLDOWN_SEC = 2 * 60
SCOUT_COOLDOWN_SEC = 3 * 60 * 60


def _fmt_stat(label: str, value: float) -> str:
    shown = int(round(value))
    return f"{label} `{stat_bar(value)}` **{shown}**"


def _food_line(pet: Pet) -> str:
    if pet.food >= FOOD_MAX:
        return f"エサ: **{pet.food}** / {FOOD_MAX}　いっぱいです"
    minutes = int(pet.vc_seconds // 60)
    need = VC_SECONDS_PER_FOOD // 60
    return f"エサ: **{pet.food}** / {FOOD_MAX}　VC **{minutes}/{need}分** で次のエサ"


def pet_gif_filename(pet: Pet, *, accessory: str | None = None) -> str:
    """進化段階・レベル・気分・装飾品ごとに一意なファイル名を返し、Discordの古い画像キャッシュを防ぐ。"""
    species = pet.species if (pet.species in SPECIES or pet.species in SPECIAL_SPECIES or pet.species in MYTHICAL_SPECIES or pet.species in MECHA_SPECIES) else "dog"
    stage = evolution_stage(pet.level)
    mood_code = abs(hash(mood_text(pet))) % 1000
    acc_tag = accessory or "none"
    return f"pet_{species}_s{stage}_lv{pet.level}_{acc_tag}_{mood_code}.gif"


def pet_embed(
    owner: discord.abc.User,
    pet: Pet,
    *,
    accessory: str | None = None,
    stats: CombatStats | None = None,
    job_label: str | None = None,
) -> discord.Embed:
    info = pet.species_info
    level, into, need = level_progress(pet.xp)
    stage = growth_stage(level, pet.species)
    fname = pet_gif_filename(pet, accessory=accessory)
    acc_line = ""
    if accessory and accessory in PET_ACCESSORIES:
        acc_info = PET_ACCESSORIES[accessory]
        acc_line = f"\n装飾品: {acc_info['emoji']} **{acc_info['name']}**"
    from utils.pet_traits import format_trait_line
    aw_txt = f" ／ 覚醒: **{pet.awakening_stars}**（全能力+{pet.awakening * 4}%）" if pet.awakening > 0 else ""
    embed = discord.Embed(
        title=f"{info['emoji']} {pet.display_name_with_shiny}",
        description=(
            f"{owner.mention} の{info['name']}　／　**{stage}**（{element_label(pet.element)}・枠{pet.slot}/{MAX_PARTY_SIZE}）\n"
            f"*{info['flavor']}*\n"
            f"ようす: **{mood_text(pet)}**{acc_line}\n"
            f"{_food_line(pet)}"
        ),
        color=0xFFD700 if pet.is_shiny else 0xD4AF37,
    )
    if need:
        xp_line = f"Lv.**{level}**　**{stage}**　次まで `{stat_bar(into / need * 100)}` **{into}/{need}**"
    else:
        xp_line = f"Lv.**{level}**　**{stage}**　最大レベル"
    embed.add_field(name="成長", value=xp_line, inline=False)
    embed.add_field(
        name="属性・性格・個体値",
        value=f"属性: **{element_label(pet.element)}**{aw_txt}\n{format_trait_line(pet.nature, pet.is_shiny, pet.iv_bonus)}",
        inline=False,
    )
    if stats is not None:
        cp = combat_power(stats)
        jl = f"ジョブ: **{job_label}**\n" if job_label else ""
        sp_tag = "💠**盤面制覇 (45/45)**" if stats.sphere_completed else f"💠スフィア盤: **{stats.sphere_unlocked}/45**"
        embed.add_field(
            name=f"⚔️ 戦闘ステータス（総合CP: {cp:,}）",
            value=(
                f"{jl}"
                f"HP **{stats.max_hp}** ／ 攻 **{stats.atk}** ／ 防 **{stats.defense}** ／ 速 **{stats.spd}** ／ 会心 **{int(round(stats.crit_rate * 100))}%**\n"
                f"装備: {stats.equip_label} ／ スキル: {stats.equipped_skill_labels}\n"
                f"{sp_tag}（`/pet_sphere` で強化）"
            )[:1024],
            inline=False,
        )
    embed.add_field(
        name="ようす",
        value="\n".join(
            [
                _fmt_stat("まんぷく", pet.hunger),
                _fmt_stat("ごきげん", pet.happiness),
                _fmt_stat("げんき", pet.energy),
                _fmt_stat("きれい", pet.cleanliness),
            ]
        ),
        inline=False,
    )
    embed.set_image(url=f"attachment://{fname}")
    embed.set_footer(text="このパネルは本人だけが見られます。/pet accessory で装飾品を着せ替えできます")
    return embed


def pet_status_embed(
    owner: discord.abc.User,
    pet: Pet,
    *,
    accessory: str | None = None,
    stats: CombatStats | None = None,
    job_label: str | None = None,
) -> discord.Embed:
    info = pet.species_info
    level, into, need = level_progress(pet.xp)
    stage = growth_stage(level, pet.species)
    fname = pet_gif_filename(pet, accessory=accessory)
    affection = int(round(pet.happiness))
    if need:
        level_line = f"**Lv.{level}**　**{stage}**　次まで **{into}/{need}**"
    else:
        level_line = f"**Lv.{level}**　**{stage}**　最大レベル"
    from utils.pet_traits import format_trait_line
    aw_txt = f" ／ 覚醒: **{pet.awakening_stars}**（全能力+{pet.awakening * 4}%）" if pet.awakening > 0 else ""
    embed = discord.Embed(
        title=f"{info['emoji']} {pet.display_name_with_shiny} の様子",
        description=f"{owner.mention} の{info['name']}（{element_label(pet.element)}・枠{pet.slot}/{MAX_PARTY_SIZE}）",
        color=0xFFD700 if pet.is_shiny else 0xD4AF37,
    )
    embed.add_field(name="レベル", value=level_line, inline=False)
    embed.add_field(
        name="属性・性格・個体値",
        value=f"属性: **{element_label(pet.element)}**{aw_txt}\n{format_trait_line(pet.nature, pet.is_shiny, pet.iv_bonus)}",
        inline=False,
    )
    if stats is not None:
        cp = combat_power(stats)
        jl = f"ジョブ: **{job_label}**\n" if job_label else ""
        sp_tag = "💠**盤面制覇 (45/45)**" if stats.sphere_completed else f"💠スフィア盤: **{stats.sphere_unlocked}/45**"
        embed.add_field(
            name=f"⚔️ 戦闘ステータス（総合CP: {cp:,}）",
            value=(
                f"{jl}"
                f"HP **{stats.max_hp}** ／ 攻 **{stats.atk}** ／ 防 **{stats.defense}** ／ 速 **{stats.spd}** ／ 会心 **{int(round(stats.crit_rate * 100))}%**\n"
                f"装備: {stats.equip_label} ／ スキル: {stats.equipped_skill_labels}\n"
                f"{sp_tag}（`/pet_sphere` で強化）"
            )[:1024],
            inline=False,
        )
    embed.add_field(
        name="愛着度",
        value=f"`{stat_bar(pet.happiness)}` **{affection}** / 100",
        inline=False,
    )
    acc_txt = (
        f" ／ {PET_ACCESSORIES[accessory]['emoji']} {PET_ACCESSORIES[accessory]['name']}"
        if accessory and accessory in PET_ACCESSORIES
        else ""
    )
    embed.add_field(
        name="現在の姿",
        value=f"**Lv.{level} {stage}**{acc_txt}",
        inline=False,
    )
    embed.set_image(url=f"attachment://{fname}")
    embed.set_footer(text="愛着度は、愛でると上がります ｜ /pet_awaken・/pet_lab でさらに強化できます")
    return embed


def pet_file(pet: Pet, *, accessory: str | None = None) -> discord.File:
    species = pet.species if (pet.species in SPECIES or pet.species in SPECIAL_SPECIES or pet.species in MYTHICAL_SPECIES or pet.species in MECHA_SPECIES) else "dog"
    gif_bytes = render_pet_gif(species, pet.level, mood=mood_text(pet), accessory=accessory, is_shiny=pet.is_shiny)
    return discord.File(io.BytesIO(gif_bytes), filename=pet_gif_filename(pet, accessory=accessory))


def select_panel_embed() -> discord.Embed:
    embed = discord.Embed(
        title="ペットを選ぶ",
        description=(
            "犬・猫・キツネ・フクロウから選んでください。最初は Lv.1 の姿です。\n"
            "育てたあとの姿は、お楽しみです。選んだあとのお世話パネルは、本人だけが見られます。"
        ),
        color=0xD4AF37,
    )
    embed.set_image(url="attachment://pets.png")
    return embed


def select_panel_file() -> discord.File:
    return discord.File(io.BytesIO(render_species_board()), filename="pets.png")


def _base_text_channel(
    channel: discord.abc.GuildChannel | discord.Thread | None,
) -> discord.TextChannel | None:
    if isinstance(channel, discord.Thread):
        channel = channel.parent
    if isinstance(channel, discord.TextChannel):
        return channel
    return None


class PetActionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pet:act:(?P<action>feed|play|rest|clean|status|rename|release):(?P<owner_id>[0-9]+)",
):
    STYLES = {
        "feed": discord.ButtonStyle.success,
        "play": discord.ButtonStyle.primary,
        "rest": discord.ButtonStyle.secondary,
        "clean": discord.ButtonStyle.secondary,
        "status": discord.ButtonStyle.secondary,
        "rename": discord.ButtonStyle.secondary,
        "release": discord.ButtonStyle.danger,
    }
    LABELS = {
        **ACTION_LABELS,
        "status": "様子を見る",
        "rename": "名前を決める",
        "release": "お別れする",
    }

    def __init__(self, action: str, owner_id: int) -> None:
        self.action = action
        self.owner_id = owner_id
        super().__init__(
            discord.ui.Button(
                label=self.LABELS[action],
                style=self.STYLES[action],
                custom_id=f"pet:act:{action}:{owner_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> PetActionButton:
        return cls(match["action"], int(match["owner_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("PetCog")
        if not isinstance(cog, PetCog):
            await interaction.response.send_message("ペット機能を利用できません。", ephemeral=True)
            return
        await cog.handle_button(interaction, self.owner_id, self.action)


class PetPickButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pet:pick:(?P<species>dog|cat|fox|owl)",
):
    def __init__(self, species: str) -> None:
        self.species = species
        info = SPECIES[species]
        super().__init__(
            discord.ui.Button(
                label=info["name"],
                emoji=info["emoji"],
                style=discord.ButtonStyle.success,
                custom_id=f"pet:pick:{species}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> PetPickButton:
        return cls(match["species"])

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("PetCog")
        if not isinstance(cog, PetCog):
            await interaction.response.send_message("ペット機能を利用できません。", ephemeral=True)
            return
        await cog.begin_adopt(interaction, self.species)


class PetOpenButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pet:open",
):
    def __init__(self) -> None:
        super().__init__(
            discord.ui.Button(
                label="自分のペット",
                style=discord.ButtonStyle.primary,
                custom_id="pet:open",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> PetOpenButton:
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("PetCog")
        if not isinstance(cog, PetCog):
            await interaction.response.send_message("ペット機能を利用できません。", ephemeral=True)
            return
        await cog.open_own_panel(interaction)


class PetAdoptButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pet:adopt:(?P<species>dog|cat|fox|owl):(?P<owner_id>[0-9]+)",
):
    def __init__(self, species: str, owner_id: int) -> None:
        self.species = species
        self.owner_id = owner_id
        info = SPECIES[species]
        super().__init__(
            discord.ui.Button(
                label=info["name"],
                emoji=info["emoji"],
                style=discord.ButtonStyle.success,
                custom_id=f"pet:adopt:{species}:{owner_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> PetAdoptButton:
        return cls(match["species"], int(match["owner_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("PetCog")
        if not isinstance(cog, PetCog):
            await interaction.response.send_message("ペット機能を利用できません。", ephemeral=True)
            return
        await cog.begin_adopt(interaction, self.species)


class PetMenuButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pet:menu:(?P<action>adopt):(?P<owner_id>[0-9]+)",
):
    def __init__(self, owner_id: int) -> None:
        self.owner_id = owner_id
        super().__init__(
            discord.ui.Button(
                label="ペットを迎える",
                style=discord.ButtonStyle.success,
                custom_id=f"pet:menu:adopt:{owner_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> PetMenuButton:
        return cls(int(match["owner_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("PetCog")
        if not isinstance(cog, PetCog):
            await interaction.response.send_message("ペット機能を利用できません。", ephemeral=True)
            return
        await cog.show_public_select(interaction)


class PetNameModal(discord.ui.Modal):
    def __init__(self, cog: PetCog, species: str | None, *, rename: bool = False) -> None:
        super().__init__(title="ペットの名前" if not rename else "名前を決める")
        self.cog = cog
        self.species = species
        self.rename = rename
        self.name_input = discord.ui.TextInput(
            label="名前",
            placeholder="16文字まで",
            max_length=NAME_MAX,
            required=True,
        )
        self.add_item(self.name_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if self.rename:
            await self.cog.finish_rename(interaction, str(self.name_input.value))
            return
        await self.cog.finish_adopt(interaction, self.species or "dog", str(self.name_input.value))


def pet_action_view(owner_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for action in ("feed", "play", "clean", "rename", "release", "status"):
        view.add_item(PetActionButton(action, owner_id))
    return view


def pet_select_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for species in SPECIES:
        view.add_item(PetPickButton(species))
    view.add_item(PetOpenButton())
    return view


def pet_species_view(owner_id: int) -> discord.ui.View:
    return pet_select_view()


class PetReleaseView(discord.ui.View):
    def __init__(self, cog: PetCog, owner_id: int) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたの確認ではありません。", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="お別れする", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.finish_release(interaction, confirmed=True)
        self.stop()

    @discord.ui.button(label="やめる", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.finish_release(interaction, confirmed=False)
        self.stop()


def _level_up_note(pet: Pet | None, old_lv: int, new_lv: int) -> str:
    if pet is None or new_lv <= old_lv:
        return ""
    note = f" ✨Lv.{old_lv}→**Lv.{new_lv}**"
    if evolution_stage(new_lv) > evolution_stage(old_lv):
        note += f" 🌟**{growth_stage(new_lv, pet.species)}**に進化！"
    return note


def _job_xp_note(job_key: str, gain: int, old_lv: int, new_lv: int) -> str:
    jinfo = get_job_info(job_key)
    note = f" / ジョブXP+{gain}"
    if new_lv > old_lv:
        note += f" 🎖️{jinfo['emoji']}{jinfo['name']} Lv.{old_lv}→**Lv.{new_lv}**"
        if int(jinfo["tier"]) == 1 and old_lv < PROMOTION_LEVEL <= new_lv:
            note += " 🌟**上級ジョブ転職解禁！（`/pet job`）**"
    return note


from pathlib import Path

RAID_ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "raids"


def raid_boss_image_path(tier_key: str) -> Path | None:
    for ext in (".webp", ".png", ".jpg"):
        p = RAID_ASSET_DIR / f"{tier_key}{ext}"
        if p.exists():
            return p
    return None


def raid_boss_file(tier_key: str) -> discord.File | None:
    p = raid_boss_image_path(tier_key)
    if p is None:
        return None
    return discord.File(p, filename=f"raid_{tier_key}{p.suffix}")


def build_raid_embed(session: RaidSession, guild: discord.Guild | None) -> discord.Embed:
    remaining = max(0, int(session.ends_at - time.time()))
    mins, secs = divmod(remaining, 60)

    if session.finished and session.victory:
        title = f"🎉 レイド討伐成功！ {session.boss_name}"
        status_line = "**撃破完了！** 参加メンバーへ報酬を配布しました。"
        color = 0xF1C40F
    elif session.finished:
        title = f"💨 レイド終了… {session.boss_name}"
        status_line = "時間切れでボスは逃走しました（参加報酬を配布しました）。"
        color = 0x95A5A6
    else:
        title = f"⚔️ レイドボス出現！ {session.boss_name}"
        buff_text = "　🔥 **次の攻撃が強化中！**" if session.buff_next else ""
        status_line = f"{session.subtitle}\n残り時間: **{mins}分{secs:02d}秒**{buff_text}"
        color = session.color

    embed = discord.Embed(title=title, description=status_line, color=color)
    embed.add_field(
        name="ボス HP",
        value=f"`{hp_bar(session.current_hp, session.max_hp, 16)}` **{session.current_hp:,} / {session.max_hp:,}**",
        inline=False,
    )
    if not session.finished:
        from utils.pet_combos import chain_multiplier

        ch_txt = f"🔗 **{session.chain_count} Chain**（倍率 ×{chain_multiplier(session.chain_count):.2f}）" if session.chain_count >= 2 else "🔗 連携待機中（20秒以内の連続攻撃でChain上昇！）"
        ug_ready = " 🔥**合体技 発動可能！**" if session.unison_gauge >= 100 else ""
        embed.add_field(
            name="🌟 連携チェイン ＆ 合体ゲージ",
            value=f"{ch_txt}\n合体ゲージ: `{hp_bar(session.unison_gauge, 100, 12)}` **{session.unison_gauge}%**{ug_ready}",
            inline=False,
        )

    top = session.top_contributors(5)
    if top:
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        rank_lines = []
        for idx, (uid, dmg) in enumerate(top, start=1):
            member = guild.get_member(uid) if guild else None
            owner_name = member.display_name if member else f"ID:{uid}"
            pet_label = session.pet_names.get(uid, "ペット")
            mark = medals.get(idx, f"`{idx}.`")
            rank_lines.append(f"{mark} **{owner_name}**（{pet_label}）— **{dmg:,}** dmg")
        embed.add_field(
            name=f"ダメージランキング（参加 {len(session.damages)}人）",
            value="\n".join(rank_lines),
            inline=False,
        )
    else:
        embed.add_field(
            name="参加者",
            value="まだ参加者がいません。下のボタンで攻撃に参加しよう！",
            inline=False,
        )

    if session.logs:
        embed.add_field(
            name="最新の戦闘ログ",
            value="\n".join(session.logs[-5:]),
            inline=False,
        )
    if session.max_hp >= 400_000:
        embed.set_footer(text="【超巨大ボス補正】通常4秒 / 必殺12秒 / 応援10秒 CD ｜ 合体ゲージ100%で「🌟合体技」発動！")
    else:
        embed.set_footer(text="通常8秒 / 必殺25秒 / 応援20秒 CD ｜ 20秒以内の連続攻撃でChain上昇・ゲージ100%で合体技！")
    boss_img = raid_boss_image_path(session.tier_key)
    if boss_img is not None:
        embed.set_image(url=f"attachment://raid_{session.tier_key}{boss_img.suffix}")
    return embed


class PvpChallengeView(discord.ui.View):
    """他ユーザーとのペットバトル承諾・拒否ビュー。"""

    def __init__(
        self,
        cog: PetCog,
        guild_id: int,
        challenger: discord.Member,
        opponent: discord.Member,
    ) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.guild_id = guild_id
        self.challenger = challenger
        self.opponent = opponent
        self.resolved = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message(
                f"この挑戦に応答できるのは {self.opponent.mention} さんだけです。",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="コマンド対戦を受ける", emoji="⚔️", style=discord.ButtonStyle.success)
    async def accept_interactive(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.resolved:
            return
        self.resolved = True
        self.stop()
        await self.cog.start_interactive_pvp(interaction, self.challenger, self.opponent)

    @discord.ui.button(label="オート対戦で即決着", emoji="⚡", style=discord.ButtonStyle.primary)
    async def accept_auto(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.resolved:
            return
        self.resolved = True
        self.stop()
        await self.cog.run_pvp_battle(interaction, self.challenger, self.opponent)

    @discord.ui.button(label="断る", emoji="❌", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.resolved:
            return
        self.resolved = True
        self.stop()
        await interaction.response.edit_message(
            content=f"❌ {self.opponent.mention} さんはバトルを辞退しました。",
            embed=None,
            view=None,
        )


def _interactive_pvp_embed(session: InteractivePvpSession) -> discord.Embed:
    a, b = session.challenger, session.opponent
    bt_tag = " 🔥【バトルタイム】" if session.battle_time else ""
    if session.finished:
        winner = a if session.winner_id == a.user_id else b
        title = f"🏆 コマンド対戦 決着！（{session.turn}ターン）{bt_tag}"
        desc = f"勝者: **{winner.owner_name}** の {winner.pet.species_info['emoji']} **{winner.pet.name}**！"
        color = 0xF1C40F
    else:
        title = f"⚔️ リアルタイム読み合いバトル（ターン {session.turn + 1}）{bt_tag}"
        desc = (
            "相性：`⚔️たたかう > 💨かいひ > ✨ひっさつ(SP50) > 🛡️ぼうぎょ > ⚔️たたかう`\n"
            "両者がコマンドを選ぶと自動でターンが進行します！"
        )
        color = 0xE74C3C

    embed = discord.Embed(title=title, description=desc, color=color)
    for idx_side, f in enumerate((a, b)):
        ready = "✅ 選択済み" if f.pending_move else "⏳ 考え中…"
        if session.finished:
            ready = "🏆 勝利" if session.winner_id == f.user_id else "💀 敗北"
        team = session.team_a if idx_side == 0 else session.team_b
        rem = session.remaining_a if idx_side == 0 else session.remaining_b
        team_tag = f" ｜ 残 **{rem}/{len(team)}匹**" if len(team) > 1 else ""
        embed.add_field(
            name=f"{f.pet.species_info['emoji']} {f.pet.name}（{element_label(f.stats.element)} / {f.owner_name} / Lv.{f.pet.level}）",
            value=(
                f"HP `{hp_bar(f.hp, f.max_hp, 10)}` **{f.hp}/{f.max_hp}**\n"
                f"SP `{hp_bar(f.sp, 100, 10)}` **{f.sp}/100**{team_tag}\n"
                f"状態: {ready}"
            ),
            inline=True,
        )
    if session.last_logs:
        embed.add_field(name="📜 バトルログ", value="\n".join(session.last_logs[-6:])[:1024], inline=False)
    return embed


class InteractivePvpView(discord.ui.View):
    def __init__(self, cog: PetCog, session: InteractivePvpSession, challenger: discord.Member, opponent: discord.Member) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.session = session
        self.challenger = challenger
        self.opponent = opponent

    async def _pick(self, interaction: discord.Interaction, move: str) -> None:
        await self.cog.handle_interactive_pvp_move(interaction, self, move)

    @discord.ui.button(label="たたかう", emoji="⚔️", style=discord.ButtonStyle.primary, row=0)
    async def btn_attack(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pick(interaction, "attack")

    @discord.ui.button(label="ひっさつ (SP50)", emoji="✨", style=discord.ButtonStyle.danger, row=0)
    async def btn_special(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pick(interaction, "special")

    @discord.ui.button(label="ぼうぎょ", emoji="🛡️", style=discord.ButtonStyle.success, row=0)
    async def btn_guard(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pick(interaction, "guard")

    @discord.ui.button(label="かいひ", emoji="💨", style=discord.ButtonStyle.secondary, row=0)
    async def btn_evade(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pick(interaction, "evade")

    @discord.ui.button(label="降参", emoji="🏳️", style=discord.ButtonStyle.secondary, row=1)
    async def btn_surrender(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.handle_interactive_pvp_surrender(interaction, self)


def _dungeon_explore_embed(session: DungeonExploreSession, *, reward_summary: str | None = None) -> discord.Embed:
    info = session.dungeon_info
    bt_tag = " 🔥【バトルタイム】" if session.battle_time else ""
    floor_txt = "3F（最深部・ボス）" if session.floor >= 3 else f"{session.floor}F / 3F"

    if session.state == "cleared":
        title = f"🏆 ダンジョン制覇！ {info['name']}{bt_tag}"
        color = 0x2ECC71
    elif session.state in ("defeated", "fled"):
        title = f"💨 ダンジョン帰還 — {info['name']}"
        color = 0xE67E22
    else:
        title = f"🗺️ {info['name']} 【{floor_txt}】{bt_tag}"
        color = 0x9B59B6 if session.state == "combat" else 0x3498DB

    buff_pct = int(round((session.atk_buff - 1.0) * 100))
    buff_str = f" ｜ 攻撃バフ **+{buff_pct}%**" if buff_pct > 0 else ""
    embed = discord.Embed(
        title=title,
        description=(
            f"{session.pet.species_info['emoji']} **{session.pet.name}**（Lv.{session.pet.level}）\n"
            f"HP `{hp_bar(session.hp, session.max_hp, 12)}` **{session.hp}/{session.max_hp}**\n"
            f"SP `{hp_bar(session.sp, 100, 12)}` **{session.sp}/100**{buff_str}"
        ),
        color=color,
    )
    if session.state == "combat" and session.enemy is not None:
        e = session.enemy
        embed.add_field(
            name=f"{e.emoji} 出現中: {e.name}",
            value=f"敵HP `{hp_bar(e.hp, e.max_hp, 14)}` **{e.hp}/{e.max_hp}**",
            inline=False,
        )
    elif session.state == "choose_path" and session.branches:
        lines = [f"{br.emoji} **{br.label}** — {br.desc}" for br in session.branches]
        embed.add_field(name="🔀 分岐ルートを選択してください", value="\n".join(lines), inline=False)

    if session.logs:
        embed.add_field(name="📜 探索ログ", value="\n".join(session.logs[-6:])[:1024], inline=False)
    if reward_summary:
        embed.add_field(name="🎁 獲得報酬", value=reward_summary[:1024], inline=False)
    return embed


class DungeonExploreView(discord.ui.View):
    def __init__(self, cog: PetCog, session: DungeonExploreSession) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.session = session

        if session.state == "choose_path":
            for idx, br in enumerate(session.branches):
                btn = discord.ui.Button(
                    label=br.label[:80],
                    emoji=br.emoji,
                    style=discord.ButtonStyle.primary if idx == 0 else discord.ButtonStyle.success,
                    row=0,
                )
                btn.callback = self._make_branch_cb(idx)  # type: ignore[method-assign]
                self.add_item(btn)
            flee = discord.ui.Button(label="帰還する", emoji="🏃", style=discord.ButtonStyle.secondary, row=1)
            flee.callback = self._on_flee  # type: ignore[method-assign]
            self.add_item(flee)
        elif session.state == "combat":
            for label, emoji, act, style in (
                ("たたかう", "⚔️", "attack", discord.ButtonStyle.primary),
                ("ひっさつ (SP50)", "✨", "special", discord.ButtonStyle.danger),
                ("合体技 (SP80)", "🌟", "unison", discord.ButtonStyle.danger),
                ("ぼうぎょ", "🛡️", "guard", discord.ButtonStyle.success),
            ):
                btn = discord.ui.Button(label=label, emoji=emoji, style=style, row=0)
                btn.callback = self._make_combat_cb(act)  # type: ignore[method-assign]
                self.add_item(btn)
            flee = discord.ui.Button(label="撤退する", emoji="🏃", style=discord.ButtonStyle.secondary, row=1)
            flee.callback = self._on_flee  # type: ignore[method-assign]
            self.add_item(flee)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.session.user_id:
            await interaction.response.send_message("探索を開始した本人のみ操作できます。", ephemeral=True)
            return False
        return True

    def _make_branch_cb(self, idx: int):
        async def cb(interaction: discord.Interaction) -> None:
            await self.cog.handle_dungeon_branch(interaction, self.session, idx)
        return cb

    def _make_combat_cb(self, action: str):
        async def cb(interaction: discord.Interaction) -> None:
            await self.cog.handle_dungeon_combat(interaction, self.session, action)
        return cb

    async def _on_flee(self, interaction: discord.Interaction) -> None:
        await self.cog.handle_dungeon_flee(interaction, self.session)


class CraftSelectView(discord.ui.View):
    def __init__(self, cog: PetCog, user_id: int, inventory: dict[str, int]) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.user_id = user_id
        options: list[discord.SelectOption] = []
        for rkey, rec in CRAFT_RECIPES.items():
            item_info = ITEMS.get(str(rec["result_item"]), {})
            ok = can_craft(inventory, rkey)
            tag = "✅" if ok else "🔒"
            options.append(
                discord.SelectOption(
                    label=f"{tag} {item_info.get('name', rkey)}"[:100],
                    value=rkey,
                    description=format_recipe_cost(rkey, inventory)[:100],
                    emoji=str(item_info.get("emoji", "🛠️")),
                )
            )
        select = discord.ui.Select(placeholder="クラフトする装備・アイテムを選択", options=options)
        select.callback = self._on_select  # type: ignore[method-assign]
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみクラフトできます。", ephemeral=True)
            return
        recipe_key = str(interaction.data["values"][0])  # type: ignore[index]
        await self.cog.handle_craft_execute(interaction, recipe_key)


class PetSkillView(discord.ui.View):
    """スキル習得（SP消費）・スキルLv強化（最大Lv.5）・ジョブ専用・秘伝書・装備/解除（最大3枠）UI。"""

    def __init__(
        self,
        cog: PetCog,
        guild_id: int,
        owner_id: int,
        pet: Pet,
        category: str = "general",
    ) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.pet = pet
        self.category = category if category in ("general", "job", "book") else "general"

        from utils.pet_skills import (
            JOB_FAMILY_LABELS,
            MAX_SKILL_LEVEL,
            PET_SKILLS,
            available_skill_points,
            format_skill_effect,
            is_skill_usable_for_job,
        )

        learned = cog.store.get_learned_skill_levels(guild_id, owner_id)
        equipped = cog.store.get_equipped_skills(guild_id, owner_id)
        jkey, _ = cog.store.get_job(guild_id, owner_id, species=pet.species)
        inv = cog.store.get_inventory(guild_id, owner_id)
        rem_sp = available_skill_points(pet.level, learned)

        # Row 0: カテゴリ切替ボタン＋SPリセット
        for cat_key, label, emo in (
            ("general", "汎用スキル", "📘"),
            ("job", "ジョブ専用", "🎖️"),
            ("book", "秘伝スキル書", "📖"),
        ):
            btn = discord.ui.Button(
                label=label,
                emoji=emo,
                style=discord.ButtonStyle.primary if self.category == cat_key else discord.ButtonStyle.secondary,
                row=0,
            )
            btn.callback = self._make_tab_cb(cat_key)  # type: ignore[method-assign]
            self.add_item(btn)

        reset_btn = discord.ui.Button(
            label="リセット",
            style=discord.ButtonStyle.danger,
            emoji="🔄",
            disabled=(len(learned) == 0),
            row=0,
        )
        reset_btn.callback = self._on_reset
        self.add_item(reset_btn)

        # Row 1: 現在カテゴリの「習得 / Lv強化」セレクト
        cat_skills = [(k, sk) for k, sk in PET_SKILLS.items() if sk.category == self.category]
        act_opts: list[discord.SelectOption] = []
        for k, sk in cat_skills:
            if k in learned:
                lv = learned[k]
                if lv >= MAX_SKILL_LEVEL:
                    act_opts.append(
                        discord.SelectOption(
                            label=f"【MAX】{sk.name} Lv.{lv}"[:100],
                            value=f"up:{k}",
                            emoji=sk.emoji,
                            description=format_skill_effect(sk, lv)[:100],
                        )
                    )
                else:
                    tag = f"Lv.{lv}→{lv + 1}（{sk.upgrade_sp_cost}SP）"
                    ok_tag = "強化可" if rem_sp >= sk.upgrade_sp_cost else "SP不足"
                    act_opts.append(
                        discord.SelectOption(
                            label=f"⬆️ {sk.name} {tag} [{ok_tag}]"[:100],
                            value=f"up:{k}",
                            emoji=sk.emoji,
                            description=f"次Lv効果: {format_skill_effect(sk, lv + 1)}"[:100],
                        )
                    )
            else:
                lock_reason = ""
                if sk.job_family and not is_skill_usable_for_job(sk, jkey):
                    lock_reason = f"{JOB_FAMILY_LABELS.get(sk.job_family, '')}限定"
                elif sk.required_book and inv.get(sk.required_book, 0) < 1:
                    lock_reason = "秘伝書未所持"
                elif rem_sp < sk.sp_cost:
                    lock_reason = "SP不足"
                status = f"[{lock_reason}]" if lock_reason else "[習得可]"
                act_opts.append(
                    discord.SelectOption(
                        label=f"📘 {sk.name}（{sk.sp_cost}SP）{status}"[:100],
                        value=f"learn:{k}",
                        emoji=sk.emoji,
                        description=sk.desc[:100],
                    )
                )
        if act_opts:
            act_sel = discord.ui.Select(
                placeholder=f"📘 習得 / ⬆️ Lv強化するスキルを選択（残り {rem_sp} SP）",
                options=act_opts[:25],
                row=1,
            )
            act_sel.callback = self._on_learn_or_upgrade
            self.add_item(act_sel)

        # Row 2: 習得済みスキルの装備 / 解除（最大3枠）
        if learned:
            eq_opts: list[discord.SelectOption] = []
            for k, lv in learned.items():
                sk = PET_SKILLS[k]
                usable = is_skill_usable_for_job(sk, jkey)
                if k in equipped:
                    st = "装備中→外す"
                elif not usable:
                    st = "他ジョブ専用"
                else:
                    st = "未装備→装備"
                eq_opts.append(
                    discord.SelectOption(
                        label=f"{sk.name} Lv.{lv} [{st}]"[:100],
                        value=k,
                        emoji=sk.emoji,
                        description=format_skill_effect(sk, lv)[:100],
                    )
                )
            eq_sel = discord.ui.Select(
                placeholder="⚡ 習得済みスキルの装備 / 解除（最大3枠）",
                options=eq_opts[:25],
                row=2,
            )
            eq_sel.callback = self._on_toggle_equip
            self.add_item(eq_sel)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception("PetSkillView error (item=%s)", item, exc_info=error)
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message("操作中にエラーが発生しました。", ephemeral=True)
            else:
                await interaction.followup.send("操作中にエラーが発生しました。", ephemeral=True)
        except discord.HTTPException:
            pass

    def _make_tab_cb(self, cat_key: str):
        async def _cb(interaction: discord.Interaction) -> None:
            self.category = cat_key
            await self._refresh(interaction, None)
        return _cb

    async def _refresh(self, interaction: discord.Interaction, notice: str | None) -> None:
        pet = self.cog.store.get(self.guild_id, self.owner_id) or self.pet
        embed = self.cog._build_skill_embed(
            self.guild_id, self.owner_id, pet, category=self.category, notice=notice
        )
        await interaction.response.edit_message(
            embed=embed,
            view=PetSkillView(self.cog, self.guild_id, self.owner_id, pet, category=self.category),
        )

    async def _on_learn_or_upgrade(self, interaction: discord.Interaction) -> None:
        raw = str(interaction.data["values"][0])  # type: ignore[index]
        if raw.startswith("up:"):
            _ok, msg = self.cog.store.upgrade_skill(self.guild_id, self.owner_id, raw[3:])
        else:
            key = raw[6:] if raw.startswith("learn:") else raw
            _ok, msg = self.cog.store.learn_skill(self.guild_id, self.owner_id, key)
        await self._refresh(interaction, msg)

    async def _on_toggle_equip(self, interaction: discord.Interaction) -> None:
        key = str(interaction.data["values"][0])  # type: ignore[index]
        _ok, msg = self.cog.store.toggle_equip_skill(self.guild_id, self.owner_id, key)
        await self._refresh(interaction, msg)

    async def _on_reset(self, interaction: discord.Interaction) -> None:
        cnt = self.cog.store.reset_skills(self.guild_id, self.owner_id)
        await self._refresh(interaction, f"🔄 習得済みスキル（{cnt}個）をリセットし、強化分を含むSPをすべて返却しました！（所持スキル書はそのまま残ります）")


class PetJobView(discord.ui.View):
    """ジョブ変更・上級ジョブ転職用ビュー。"""

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        logger.exception("ジョブUIの操作処理でエラーが発生しました: item=%s", getattr(item, "label", item))
        msg = "⚠️ ジョブ操作中に一時的なエラーが発生しました。もう一度お試しください。"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass

    def __init__(self, cog: PetCog, user_id: int, current_job_key: str, job_level: int) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.user_id = user_id

        base_options = [
            discord.SelectOption(
                label=f"【初期職】{ALL_JOBS[k]['name']}",
                value=k,
                description=f"{ALL_JOBS[k]['skill_name']} / {ALL_JOBS[k]['support_skill']}"[:100],
                emoji=str(ALL_JOBS[k]["emoji"]),
                default=(k == current_job_key),
            )
            for k in BASE_JOB_KEYS
        ]
        base_sel = discord.ui.Select(
            placeholder="初期ジョブを変更する（勇者・戦士・僧侶・魔法使い）",
            options=base_options,
            row=0,
        )
        base_sel.callback = self._on_select_job  # type: ignore[method-assign]
        self.add_item(base_sel)

        promos = available_promotions(current_job_key, job_level)
        if promos:
            promo_options = [
                discord.SelectOption(
                    label=f"【上級転職】{ALL_JOBS[k]['name']}",
                    value=k,
                    description=f"{ALL_JOBS[k]['skill_name']} / {ALL_JOBS[k]['support_skill']}"[:100],
                    emoji=str(ALL_JOBS[k]["emoji"]),
                )
                for k in promos
            ]
            promo_sel = discord.ui.Select(
                placeholder="🌟 上級ジョブへ転職する（ジョブLv.10解放！）",
                options=promo_options,
                row=1,
            )
            promo_sel.callback = self._on_select_job  # type: ignore[method-assign]
            self.add_item(promo_sel)

    async def _on_select_job(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみジョブ変更できます。", ephemeral=True)
            return
        values = (interaction.data or {}).get("values") if isinstance(interaction.data, dict) else None
        if not values:
            await interaction.response.send_message("選択を読み取れませんでした。", ephemeral=True)
            return
        await self.cog.handle_job_change(interaction, str(values[0]))


class PetAccessoryView(discord.ui.View):
    """ペットの装飾品着せ替えセレクトメニュー。"""

    def __init__(self, cog: PetCog, user_id: int, current_acc: str | None) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.user_id = user_id
        options = [
            discord.SelectOption(
                label="装飾品を外す（なし）",
                value="none",
                description="元のシンプルな姿に戻します",
                emoji="✖️",
                default=(current_acc is None),
            )
        ]
        for key, info in PET_ACCESSORIES.items():
            options.append(
                discord.SelectOption(
                    label=info["name"],
                    value=key,
                    description=info["desc"][:100],
                    emoji=info["emoji"],
                    default=(key == current_acc),
                )
            )
        select = discord.ui.Select(placeholder="付ける装飾品を選んでください", options=options[:25])
        select.callback = self._on_select  # type: ignore[method-assign]
        self.add_item(select)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        logger.exception("装飾品UIの操作処理でエラーが発生しました")
        msg = "⚠️ 着せ替え処理中に一時的なエラーが発生しました。もう一度お試しください。"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみ着せ替えできます。", ephemeral=True)
            return
        values = (interaction.data or {}).get("values") if isinstance(interaction.data, dict) else None
        if not values:
            await interaction.response.send_message("選択を読み取れませんでした。", ephemeral=True)
            return
        await self.cog.handle_accessory_change(interaction, str(values[0]))


class RaidBossView(discord.ui.View):
    """サーバー協力レイドボス戦の操作ボタンビュー。"""

    def __init__(self, cog: PetCog, session: RaidSession) -> None:
        super().__init__(timeout=max(30, int(session.ends_at - time.time())))
        self.cog = cog
        self.session = session
        self.message: discord.Message | None = None

    async def _handle(self, interaction: discord.Interaction, action: str) -> None:
        await self.cog.handle_raid_action(interaction, self, action)

    @discord.ui.button(label="攻撃する", emoji="⚔️", style=discord.ButtonStyle.primary)
    async def attack_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle(interaction, "attack")

    @discord.ui.button(label="必殺技", emoji="✨", style=discord.ButtonStyle.danger)
    async def skill_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle(interaction, "skill")

    @discord.ui.button(label="応援", emoji="🛡️", style=discord.ButtonStyle.success)
    async def cheer_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle(interaction, "cheer")

    @discord.ui.button(label="合体技 (ゲージ100%)", emoji="🌟", style=discord.ButtonStyle.danger)
    async def unison_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle(interaction, "unison")

    @discord.ui.button(label="出撃ペット変更", emoji="🐾", style=discord.ButtonStyle.secondary)
    async def pick_pet_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.guild is None:
            return
        party = self.cog.store.get_party(interaction.guild.id, interaction.user.id)
        if not party:
            await interaction.response.send_message("まだペットがいません。", ephemeral=True)
            return
        b_el = BOSS_ELEMENTS.get(self.session.tier_key, "dark")
        adv = advantageous_element_against(b_el)
        await interaction.response.send_message(
            f"ボス属性: **{element_label(b_el)}**（有利属性: **{element_label(adv)}**）\nこのレイドで戦う1匹を選んでください：",
            view=RaidPetPickView(self.cog, interaction.guild.id, self.session.channel_id, interaction.user.id, self.session.tier_key, party),
            ephemeral=True,
        )

    async def on_timeout(self) -> None:
        if not self.session.finished:
            await self.cog.finalize_raid(self, victory=False)


class ScoutAcceptView(discord.ui.View):
    """スカウトで出会った特別りすモンを仲間に迎えるビュー（その場でお別れ＆入れ替え対応）。"""

    def __init__(self, cog: PetCog, guild_id: int, user_id: int, species: str) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        self.species = species

        party = cog.store.get_party(guild_id, user_id)
        is_full = len(party) >= MAX_PARTY_SIZE

        if party:
            from utils.pet_traits import get_nature

            swap_opts = [
                discord.SelectOption(
                    label=f"枠{p.slot}: {p.display_name_with_shiny}（Lv.{p.level} / {element_label(p.element)}）とお別れ"[:100],
                    value=str(p.slot),
                    emoji=p.species_info["emoji"],
                    description=f"性格:{get_nature(p.nature).name} / 個体+{p.iv_bonus}% — お別れして新ペットを迎える"[:100],
                )
                for p in party[:MAX_PARTY_SIZE]
            ]
            swap_sel = discord.ui.Select(
                placeholder="🗑️ 不要なペットとお別れしてスカウトする（入れ替え）",
                options=swap_opts,
                row=0,
            )
            swap_sel.callback = self._on_swap_release
            self.add_item(swap_sel)

        if is_full:
            self.recruit.label = f"満員({len(party)}/{MAX_PARTY_SIZE})：上のメニューから入れ替え選択"
            self.recruit.style = discord.ButtonStyle.secondary
            self.recruit.disabled = True

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "このスカウトは発見した本人だけが操作できます。", ephemeral=True
            )
            return False
        return True

    async def _on_swap_release(self, interaction: discord.Interaction) -> None:
        from utils.pet_traits import format_trait_line

        slot = int(interaction.data["values"][0])  # type: ignore[index]
        info = SPECIAL_SPECIES[self.species]
        removed = self.cog.store.release_slot(self.guild_id, self.user_id, slot)
        if removed is None:
            await interaction.response.send_message("⚠️ 選択した枠のペットが見つかりませんでした。", ephemeral=True)
            return
        added = self.cog.store.adopt(
            self.guild_id,
            self.user_id,
            str(info["name"]),
            self.species,
            allow_special=True,
        )
        self.stop()
        if added is None:
            await interaction.response.edit_message(content="⚠️ スカウト処理に失敗しました。", embed=None, view=None)
            return
        await interaction.response.edit_message(
            content=(
                f"👋 **枠{slot}: {removed.display_name_with_shiny}**（Lv.{removed.level}）とお別れしました。\n"
                f"🎉 {info['emoji']} **{added.display_name_with_shiny}**（{element_label(added.element)}）を **枠{added.slot}/{MAX_PARTY_SIZE}** にスカウトしました！\n"
                f"{format_trait_line(added.nature, added.is_shiny, added.iv_bonus)}\n"
                f"👉 `/pet_party` から育成するペットをいつでも切り替えられます！"
            ),
            embed=None,
            view=None,
        )

    @discord.ui.button(label="空き枠へスカウトして仲間にする", emoji="🤝", style=discord.ButtonStyle.success, row=1)
    async def recruit(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert interaction.guild is not None
        from utils.pet_traits import format_trait_line

        info = SPECIAL_SPECIES[self.species]
        party = self.cog.store.get_party(interaction.guild.id, self.user_id)
        if len(party) >= MAX_PARTY_SIZE:
            await interaction.response.send_message(
                f"⚠️ パーティが満員（{MAX_PARTY_SIZE}/{MAX_PARTY_SIZE}匹）です。上のメニューからお別れするペットを選んで入れ替えてください！",
                ephemeral=True,
            )
            return
        self.stop()
        added = self.cog.store.adopt(
            interaction.guild.id,
            self.user_id,
            str(info["name"]),
            self.species,
            allow_special=True,
        )
        if added is None:
            await interaction.response.edit_message(content="⚠️ スカウトに失敗しました。", embed=None, view=None)
            return
        await interaction.response.edit_message(
            content=(
                f"🎉 {info['emoji']} **{added.display_name_with_shiny}**（{element_label(added.element)}）を **枠{added.slot}/{MAX_PARTY_SIZE}** にスカウトしました！\n"
                f"{format_trait_line(added.nature, added.is_shiny, added.iv_bonus)}\n"
                f"👉 `/pet_party` から育成するペットをいつでも切り替えられます！"
            ),
            embed=None,
            view=None,
        )

    @discord.ui.button(label="今回は見送る", style=discord.ButtonStyle.secondary, row=1)
    async def skip(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(
            content="今回は見送りました。また別の出会いを待とう！", embed=None, view=None
        )


class BagItemSelect(discord.ui.Select):
    """バッグ内の育成アイテム使用・限定装備着脱用プルダウン。"""

    def __init__(self, cog: PetCog, user_id: int, inventory: dict[str, int], equipped: str | None) -> None:
        self.cog = cog
        self.user_id = user_id
        options: list[discord.SelectOption] = []
        for key, qty in inventory.items():
            info = ITEMS.get(key)
            if not info or info["kind"] == "material":
                continue
            if key == equipped:
                tag = "【装備中】"
            elif info["kind"] == "equip":
                tag = "【装備】"
            elif info["kind"] == "skill_book":
                tag = "【秘伝習得】"
            elif info["kind"] == "pet_crystal":
                tag = "【幻召喚】"
            else:
                tag = "【使用】"
            options.append(
                discord.SelectOption(
                    label=f"{tag}{info['name']} (x{qty})"[:100],
                    value=key,
                    description=str(info["desc"])[:100],
                    emoji=info["emoji"],
                )
            )
        super().__init__(
            placeholder="使うアイテム・装備する限定装備を選択",
            min_values=1,
            max_values=1,
            options=options[:25],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のバッグのみ操作できます。", ephemeral=True)
            return
        await self.cog.handle_bag_select(interaction, self.values[0])


def _rpg_battle_embed(session: RpgBattleSession, *, filename: str, footer_note: str | None = None) -> discord.Embed:
    boss = session.boss_info
    mode_label = "⚔️ ソロ専用RPGバトル" if session.mode == "solo" else f"👥 協力マルチRPGバトル（{len(session.party)}/4人）"
    color = 0x57F287 if session.phase == "victory" else (0xED4245 if session.phase == "defeat" else 0xD4AF37)
    embed = discord.Embed(
        title=f"{mode_label} — {boss['name']}",
        color=color,
    )
    if session.phase == "lobby":
        lines = [
            f"• {m.owner_name}：**{m.pet_name}**（{m.job_name} / Lv.{m.level}）"
            for m in session.party
        ]
        embed.description = (
            f"参加メンバー（{len(session.party)}/4人）:\n"
            + "\n".join(lines)
            + "\n\n「参加する」でパーティに加わり、リーダーが「バトル開始！」を押してください。"
        )
    else:
        status_parts = []
        for m in session.party:
            mark = "✅" if m.pending_action else ("💀" if not m.alive else "⏳")
            status_parts.append(f"{mark} **{m.pet_name}**({m.job_name}) HP {m.hp}/{m.max_hp} MP {m.mp}/{m.max_mp}")
        embed.description = "\n".join(status_parts)
    embed.set_image(url=f"attachment://{filename}")
    if footer_note:
        embed.set_footer(text=footer_note)
    elif session.phase == "active":
        embed.set_footer(text=f"ターン {max(1, session.turn)} ｜ 下のボタンでコマンドを選択してください")
    return embed


class _SafeRpgView(discord.ui.View):
    """コマンド選択時の予期せぬ例外を安全に吸収する基底ビュー。"""

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        logger.exception("RPGバトルUIの操作処理でエラーが発生しました: item=%s", getattr(item, "label", item))
        msg = "⚠️ コマンド処理中に一時的なエラーが発生しました。もう一度お試しください。"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass


class RpgSpellSelectView(_SafeRpgView):
    def __init__(self, cog: PetCog, session: RpgBattleSession, user_id: int) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.session = session
        self.user_id = user_id
        member = session.get_member(user_id)
        spells = list(RPG_JOBS[member.job_key]["spells"]) if member and member.job_key in RPG_JOBS else []  # type: ignore[arg-type]
        options = [
            discord.SelectOption(
                label=f"{sp['name']}（消費MP {sp['mp']}）"[:100],
                value=str(sp["key"]),
                description=str(sp["desc"])[:100],
            )
            for sp in spells
        ]
        if not options:
            options.append(discord.SelectOption(label="使えるまほうがありません", value="none"))
        select = discord.ui.Select(placeholder="使うまほうを選択してください", options=options)
        select.callback = self._on_select  # type: ignore[method-assign]
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみ選択できます。", ephemeral=True)
            return
        values = (interaction.data or {}).get("values") if isinstance(interaction.data, dict) else None
        if not values:
            await interaction.response.send_message("選択内容を読み取れませんでした。", ephemeral=True)
            return
        spell_key = str(values[0])
        self.stop()
        if spell_key == "none":
            await interaction.response.edit_message(content="使えるまほうがありません。", view=None)
            return
        await self.cog.submit_rpg_action(interaction, self.session, self.user_id, "magic", spell_key, selected_cmd=1)


class RpgItemSelectView(_SafeRpgView):
    def __init__(self, cog: PetCog, session: RpgBattleSession, user_id: int) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.session = session
        self.user_id = user_id
        member = session.get_member(user_id)
        options: list[discord.SelectOption] = []
        if member:
            for key, info in RPG_SUPPLIES.items():
                qty = member.supplies.get(key, 0)
                if qty > 0:
                    options.append(
                        discord.SelectOption(
                            label=f"{info['name']}（残り {qty}個）",
                            value=key,
                            description=str(info["desc"])[:100],
                        )
                    )
        if not options:
            options.append(discord.SelectOption(label="使えるどうぐがありません", value="none"))
        select = discord.ui.Select(placeholder="使うどうぐを選択してください", options=options)
        select.callback = self._on_select  # type: ignore[method-assign]
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみ選択できます。", ephemeral=True)
            return
        item_key = str(interaction.data["values"][0])  # type: ignore[index]
        self.stop()
        if item_key == "none":
            await interaction.response.edit_message(content="使えるどうぐが残っていません。", view=None)
            return
        await self.cog.submit_rpg_action(interaction, self.session, self.user_id, "item", item_key, selected_cmd=2)


class RpgTacticSelectView(_SafeRpgView):
    def __init__(self, cog: PetCog, session: RpgBattleSession, user_id: int) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.session = session
        self.user_id = user_id
        options = [
            discord.SelectOption(label=info["name"], value=key, description=info["desc"])
            for key, info in RPG_TACTICS.items()
        ]
        select = discord.ui.Select(placeholder="さくせんを選択してください", options=options)
        select.callback = self._on_select  # type: ignore[method-assign]
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("本人のみ選択できます。", ephemeral=True)
            return
        tactic_key = str(interaction.data["values"][0])  # type: ignore[index]
        self.stop()
        member = self.session.get_member(self.user_id)
        if member is None:
            await interaction.response.edit_message(content="バトルに参加していません。", view=None)
            return
        member.tactic = tactic_key
        tname = RPG_TACTICS[tactic_key]["name"]
        if tactic_key == "guard":
            await self.cog.submit_rpg_action(interaction, self.session, self.user_id, "guard", "", selected_cmd=3)
        else:
            await interaction.response.edit_message(
                content=f"📋 さくせんを **{tname}** に変更しました！（未選択時のオート行動に反映されます）",
                view=None,
            )


class RpgCoopLobbyView(_SafeRpgView):
    def __init__(self, cog: PetCog, session: RpgBattleSession) -> None:
        super().__init__(timeout=600)
        self.cog = cog
        self.session = session
        job_select = discord.ui.Select(
            placeholder="職業を変更する（参加メンバー用）",
            options=[
                discord.SelectOption(label=f"{ALL_JOBS[key]['name']}", value=key, emoji=str(ALL_JOBS[key]["emoji"]))
                for key in BASE_JOB_KEYS
            ],
            row=1,
        )
        job_select.callback = self._on_job_change  # type: ignore[method-assign]
        self.add_item(job_select)

    @discord.ui.button(label="参加する（最大4人）", emoji="🤝", style=discord.ButtonStyle.success, row=0)
    async def join_party(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.handle_rpg_coop_join(interaction, self.session)

    @discord.ui.button(label="バトル開始！", emoji="⚔️", style=discord.ButtonStyle.primary, row=0)
    async def start_battle(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.handle_rpg_coop_start(interaction, self.session)

    @discord.ui.button(label="解散", style=discord.ButtonStyle.secondary, row=0)
    async def cancel_lobby(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.session.leader_id:
            await interaction.response.send_message("解散できるのは募集したリーダーだけです。", ephemeral=True)
            return
        self.session.phase = "fled"
        self.cog._active_rpg_battles.pop(self.session.channel_id, None)
        self.stop()
        await interaction.response.edit_message(content="協力マルチRPGバトルの募集を解散しました。", embed=None, attachments=[], view=None)

    async def _on_job_change(self, interaction: discord.Interaction) -> None:
        await self.cog.handle_rpg_job_change(interaction, self.session, str(interaction.data["values"][0]))  # type: ignore[index]


class RpgBattleView(_SafeRpgView):
    def __init__(self, cog: PetCog, session: RpgBattleSession) -> None:
        super().__init__(timeout=900)
        self.cog = cog
        self.session = session
        if session.mode == "coop":
            btn = discord.ui.Button(
                label="ターン進行（未入力は自動行動）",
                emoji="⏩",
                style=discord.ButtonStyle.success,
                row=1,
            )
            btn.callback = self._on_force_turn  # type: ignore[method-assign]
            self.add_item(btn)

    def _check_member(self, interaction: discord.Interaction) -> bool:
        m = self.session.get_member(interaction.user.id)
        return m is not None and m.alive and self.session.phase == "active"

    @discord.ui.button(label="たたかう", emoji="⚔️", style=discord.ButtonStyle.primary, row=0)
    async def cmd_attack(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not self._check_member(interaction):
            await interaction.response.send_message("行動できる参加メンバーのみ操作できます。", ephemeral=True)
            return
        await self.cog.submit_rpg_action(interaction, self.session, interaction.user.id, "attack", "", selected_cmd=0)

    @discord.ui.button(label="まほう", emoji="✨", style=discord.ButtonStyle.primary, row=0)
    async def cmd_magic(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not self._check_member(interaction):
            await interaction.response.send_message("行動できる参加メンバーのみ操作できます。", ephemeral=True)
            return
        await interaction.response.send_message(
            "✨ 使うまほうを選んでください：",
            view=RpgSpellSelectView(self.cog, self.session, interaction.user.id),
            ephemeral=True,
        )

    @discord.ui.button(label="どうぐ", emoji="🎒", style=discord.ButtonStyle.secondary, row=0)
    async def cmd_item(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not self._check_member(interaction):
            await interaction.response.send_message("行動できる参加メンバーのみ操作できます。", ephemeral=True)
            return
        await interaction.response.send_message(
            "🎒 使うどうぐを選んでください：",
            view=RpgItemSelectView(self.cog, self.session, interaction.user.id),
            ephemeral=True,
        )

    @discord.ui.button(label="さくせん", emoji="📋", style=discord.ButtonStyle.secondary, row=0)
    async def cmd_tactic(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not self._check_member(interaction):
            await interaction.response.send_message("行動できる参加メンバーのみ操作できます。", ephemeral=True)
            return
        await interaction.response.send_message(
            "📋 さくせんを選んでください（`ぼうぎょ専念`は即座に防御します）：",
            view=RpgTacticSelectView(self.cog, self.session, interaction.user.id),
            ephemeral=True,
        )

    @discord.ui.button(label="にげる", emoji="🏃", style=discord.ButtonStyle.danger, row=0)
    async def cmd_flee(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.session.leader_id and self.session.mode == "coop":
            await interaction.response.send_message("マルチバトルで撤退できるのはリーダーだけです。", ephemeral=True)
            return
        if self.session.get_member(interaction.user.id) is None:
            await interaction.response.send_message("このバトルの参加者ではありません。", ephemeral=True)
            return
        await self.cog.handle_rpg_flee(interaction, self.session)

    async def _on_force_turn(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.session.leader_id:
            await interaction.response.send_message("強制ターン進行はリーダーのみ実行できます。", ephemeral=True)
            return
        await self.cog.resolve_rpg_turn_and_update(interaction, self.session)


class PetCog(commands.GroupCog, group_name="pet", group_description="ペットの飼育"):
    """ペットの迎え入れとお世話。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = PetStore()
        self._vc_tick = time.time()
        self._restored = False
        self._pvp_cooldowns: dict[tuple[int, int], float] = {}
        self._dungeon_cooldowns: dict[tuple[int, int], float] = {}
        self._scout_cooldowns: dict[tuple[int, int], float] = {}
        self._active_raids: dict[int, RaidSession] = {}
        self._raid_pet_slots: dict[tuple[int, int], int] = {}
        self._active_rpg_battles: dict[int, RpgBattleSession] = {}
        self._last_battle_announce: dict[int, str] = {}
        self._last_raid_spawn: dict[int, str] = {}
        self.vc_food_loop.start()
        self.event_schedule_loop.start()

    async def cog_unload(self) -> None:
        self.vc_food_loop.cancel()
        self.event_schedule_loop.cancel()
        self.store.close()

    def _require_guild_member(
        self, interaction: discord.Interaction
    ) -> tuple[discord.Guild, discord.Member] | None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return None
        return interaction.guild, interaction.user

    def _panel_notice(self, channel: discord.abc.Messageable, message: discord.Message) -> str:
        if isinstance(channel, discord.Thread):
            return f"あなた専用のペットパネルです。消えないように残してあります。\n{channel.mention}"
        if isinstance(channel, discord.DMChannel):
            return "あなた専用のペットパネルをDMに残してあります。"
        return f"あなた専用のペットパネルです。\n{message.jump_url}"

    async def _fetch_channel(self, channel_id: int) -> discord.abc.Messageable | None:
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except discord.HTTPException:
                return None
        if isinstance(channel, (discord.TextChannel, discord.Thread, discord.DMChannel)):
            return channel
        return None

    async def _fetch_panel_message(self, channel_id: int, message_id: int) -> discord.Message | None:
        channel = await self._fetch_channel(channel_id)
        if channel is None or not hasattr(channel, "fetch_message"):
            return None
        try:
            if isinstance(channel, discord.Thread) and channel.archived:
                await channel.edit(archived=False)
            return await channel.fetch_message(message_id)
        except discord.HTTPException:
            return None

    async def _create_owner_channel(
        self,
        guild: discord.Guild,
        member: discord.Member,
        hint: discord.abc.GuildChannel | discord.Thread | None,
    ) -> discord.Thread | discord.DMChannel | None:
        base = _base_text_channel(hint)
        if base is None:
            saved = self.store.get_select_panel(guild.id)
            if saved is not None:
                fetched = await self._fetch_channel(saved[0])
                base = _base_text_channel(fetched if isinstance(fetched, (discord.TextChannel, discord.Thread)) else None)
        if base is not None:
            try:
                thread = await base.create_thread(
                    name=f"{member.display_name}のペット"[:100],
                    type=discord.ChannelType.private_thread,
                    invitable=False,
                    auto_archive_duration=10080,
                    reason="本人専用のペットパネル",
                )
                await thread.add_user(member)
                return thread
            except discord.HTTPException:
                logger.warning("ペット用の個人スレッドを作れませんでした: user=%s", member.id, exc_info=True)
        try:
            return member.dm_channel or await member.create_dm()
        except discord.HTTPException:
            logger.warning("ペットパネル用のDMを開けませんでした: user=%s", member.id, exc_info=True)
            return None

    async def _prepare_owner_channel(
        self,
        guild: discord.Guild,
        member: discord.Member,
        channel: discord.abc.Messageable,
    ) -> None:
        if isinstance(channel, discord.Thread):
            try:
                if channel.archived:
                    await channel.edit(archived=False)
                await channel.add_user(member)
            except discord.HTTPException:
                logger.warning("ペット用スレッドを開けませんでした: user=%s", member.id, exc_info=True)

    def _remember_private_panel(self, interaction: discord.Interaction, member: discord.Member) -> None:
        message = interaction.message
        channel = interaction.channel
        if message is None or interaction.guild is None:
            return
        if not isinstance(channel, (discord.Thread, discord.DMChannel)):
            return
        self.store.save_owner_panel(interaction.guild.id, member.id, channel.id, message.id)

    async def refresh_owner_panel(
        self,
        guild: discord.Guild,
        member: discord.Member,
        pet: Pet | None,
        *,
        content: str | None = None,
        status: bool = False,
        hint: discord.abc.GuildChannel | discord.Thread | None = None,
    ) -> tuple[discord.abc.Messageable, discord.Message] | None:
        saved = self.store.get_owner_panel(guild.id, member.id)
        message = None
        channel: discord.abc.Messageable | None = None
        if saved is not None:
            message = await self._fetch_panel_message(saved[0], saved[1])
            if message is not None:
                channel = message.channel
                await self._prepare_owner_channel(guild, member, channel)

        if pet is None:
            if message is not None:
                try:
                    await message.edit(
                        content=content or "ペットとお別れしました。選択パネルから、また迎えられます。",
                        embed=None,
                        view=None,
                        attachments=[],
                    )
                except discord.HTTPException:
                    logger.warning("ペットパネルを更新できませんでした: user=%s", member.id, exc_info=True)
                return channel or message.channel, message
            return None

        acc = self.store.get_accessory(guild.id, member.id)
        equip = self.store.get_equipped(guild.id, member.id)
        jkey, jxp = self.store.get_job(guild.id, member.id, species=pet.species)
        jlv = job_level_progress(jxp)[0]
        jinfo = get_job_info(jkey)
        eq_skills = self.store.get_equipped_skill_levels(guild.id, member.id)
        stats = compute_combat_stats(pet, equip, job_key=jkey, job_level=jlv, equipped_skills=eq_skills)
        jlabel = f"{jinfo['emoji']} {jinfo['name']}（Lv.{jlv}）"
        embed = (
            pet_status_embed(member, pet, accessory=acc, stats=stats, job_label=jlabel)
            if status
            else pet_embed(member, pet, accessory=acc, stats=stats, job_label=jlabel)
        )
        view = pet_action_view(member.id)
        panel_content = content if content is not None else "ボタンでお世話できます。"

        if message is not None:
            try:
                await message.edit(
                    content=panel_content,
                    embed=embed,
                    view=view,
                    attachments=[pet_file(pet, accessory=acc)],
                )
                return message.channel, message
            except discord.HTTPException:
                logger.warning("ペットパネルを更新できませんでした: user=%s", member.id, exc_info=True)

        if channel is None:
            channel = await self._create_owner_channel(guild, member, hint)
        if channel is None:
            return None
        try:
            sent = await channel.send(
                content=panel_content,
                embed=embed,
                view=view,
                file=pet_file(pet, accessory=acc),
            )
        except discord.HTTPException:
            logger.warning("ペットパネルを送れませんでした: user=%s", member.id, exc_info=True)
            return None
        self.store.save_owner_panel(guild.id, member.id, sent.channel.id, sent.id)
        return sent.channel, sent

    async def _reply_panel_ready(
        self,
        interaction: discord.Interaction,
        opened: tuple[discord.abc.Messageable, discord.Message] | None,
    ) -> None:
        if opened is None:
            text = "ペットパネルを用意できませんでした。Botに個人スレッド作成かDMの権限があるか確認してください。"
        else:
            text = self._panel_notice(opened[0], opened[1])
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
            return
        await interaction.response.send_message(text, ephemeral=True)

    async def open_own_panel(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message(
                "まだペットがいません。種類のボタンから選んでください。",
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True)
        opened = await self.refresh_owner_panel(
            guild,
            member,
            pet,
            hint=interaction.channel if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)) else None,
        )
        await self._reply_panel_ready(interaction, opened)

    async def show_public_select(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=select_panel_embed(),
            view=pet_select_view(),
            file=select_panel_file(),
        )

    async def begin_adopt(self, interaction: discord.Interaction, species: str) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is not None:
            await interaction.response.defer(ephemeral=True)
            opened = await self.refresh_owner_panel(
                guild,
                member,
                pet,
                hint=interaction.channel if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)) else None,
            )
            await interaction.followup.send(
                "すでにペットがいます。あなた専用のパネルを開きました。\n"
                + (self._panel_notice(opened[0], opened[1]) if opened else "パネルを用意できませんでした。"),
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(PetNameModal(self, species))

    async def handle_button(self, interaction: discord.Interaction, owner_id: int, action: str) -> None:
        if action in ACTION_LABELS:
            await self.handle_action(interaction, owner_id, action, from_button=True)
            return
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if member.id != owner_id:
            await interaction.response.send_message("自分のペットだけ操作できます。", ephemeral=True)
            return
        if action == "status":
            pet = self.store.get(guild.id, member.id)
            if pet is None:
                await interaction.response.send_message("まだペットがいません。", ephemeral=True)
                return
            self._remember_private_panel(interaction, member)
            await interaction.response.defer()
            await self.refresh_owner_panel(guild, member, pet, content=None, status=True)
            return
        if action == "rename":
            if self.store.get(guild.id, member.id) is None:
                await interaction.response.send_message("まだペットがいません。", ephemeral=True)
                return
            await interaction.response.send_modal(PetNameModal(self, None, rename=True))
            return
        if action == "release":
            pet = self.store.get(guild.id, member.id)
            if pet is None:
                await interaction.response.send_message("まだペットがいません。", ephemeral=True)
                return
            await interaction.response.send_message(
                f"**{pet.name}** と本当にお別れしますか？ お別れすると、いまの成長はなくなります。",
                view=PetReleaseView(self, member.id),
                ephemeral=True,
            )

    async def handle_action(
        self,
        interaction: discord.Interaction,
        owner_id: int,
        action: str,
        *,
        from_button: bool,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if member.id != owner_id:
            await interaction.response.send_message("自分のペットだけお世話できます。", ephemeral=True)
            return

        result = self.store.care(guild.id, member.id, action)
        if not result.ok or result.pet is None:
            if interaction.response.is_done():
                await interaction.followup.send(result.message, ephemeral=True)
            else:
                await interaction.response.send_message(result.message, ephemeral=True)
            return
        try:
            from utils.pet_endgame import grant_sphere_points

            grant_sphere_points(guild.id, member.id, 1)
            care_msg = f"{result.message}（💠 +1 SP）"
        except Exception:
            care_msg = result.message
        if from_button:
            self._remember_private_panel(interaction, member)
            await interaction.response.defer()
        else:
            await interaction.response.defer(ephemeral=True)
        await self.refresh_owner_panel(guild, member, result.pet, content=care_msg)
        if interaction.response.is_done() and not from_button:
            await interaction.followup.send(care_msg, ephemeral=True)
        elif from_button:
            await interaction.followup.send(care_msg, ephemeral=True)

    async def finish_adopt(
        self,
        interaction: discord.Interaction,
        species: str,
        name: str,
        element: str | None = None,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        party = self.store.get_party(guild.id, member.id)
        if len(party) >= MAX_PARTY_SIZE:
            await interaction.response.send_message(
                f"すでに最大 **{MAX_PARTY_SIZE}匹** までペットを所持しています。新しく迎えるには `/pet release` で1匹とお別れしてください。",
                ephemeral=True,
            )
            return
        pet = self.store.adopt(guild.id, member.id, name, species, element=element)
        if pet is None:
            await interaction.response.send_message(
                f"名前は1〜{NAME_MAX}文字で、記号 @ # : ` は使えません。",
                ephemeral=True,
            )
            return
        info = pet.species_info
        await interaction.response.defer(ephemeral=True)
        opened = await self.refresh_owner_panel(
            guild,
            member,
            pet,
            content=f"{info['emoji']} **{pet.name}**（{element_label(pet.element)} / 枠{pet.slot}/{MAX_PARTY_SIZE} / Lv.1 {growth_stage(1, pet.species)}）を迎えました！",
            hint=interaction.channel if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)) else None,
        )
        from utils.pet_traits import format_trait_line
        trait_txt = format_trait_line(pet.nature, pet.is_shiny, pet.iv_bonus)
        shiny_banner = "🌈✨ **超レア！色違い（シャイニー）が出ました！！** ✨🌈\n" if pet.is_shiny else ""
        notice = (
            f"{shiny_banner}{info['emoji']} **{pet.display_name_with_shiny}**（{element_label(pet.element)} / 枠{pet.slot}/{MAX_PARTY_SIZE}）を迎えました！\n"
            f"{trait_txt}\n"
            f"`/pet_party` から最大{MAX_PARTY_SIZE}匹のペットをいつでも切り替えて育成できます。\n"
            + (self._panel_notice(opened[0], opened[1]) if opened else "")
        )
        await interaction.followup.send(notice, ephemeral=True)

    async def finish_rename(self, interaction: discord.Interaction, name: str) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.rename(guild.id, member.id, name)
        if pet is None:
            await interaction.response.send_message(
                f"名前は1〜{NAME_MAX}文字で、記号 @ # : ` は使えません。",
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True)
        await self.refresh_owner_panel(
            guild,
            member,
            pet,
            content=f"名前を **{pet.name}** に決めました。",
        )
        await interaction.followup.send(f"名前を **{pet.name}** に決めました。", ephemeral=True)

    async def finish_release(self, interaction: discord.Interaction, *, confirmed: bool) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if not confirmed:
            await interaction.response.edit_message(content="お別れするのをやめました。", view=None)
            return
        pet = self.store.release(guild.id, member.id)
        if pet is None:
            await interaction.response.edit_message(content="お別れするペットがいません。", view=None)
            return
        info = pet.species_info
        log = f"{info['emoji']} **{pet.name}** とお別れしました。また会いたくなったら、迎え直せます。"
        await interaction.response.edit_message(content=log, view=None)
        await self.refresh_owner_panel(guild, member, None, content=log)

    async def restore_panels(self) -> None:
        for guild_id, channel_id, message_id in self.store.list_select_panels():
            message = await self._fetch_panel_message(channel_id, message_id)
            if message is None:
                continue
            try:
                await message.edit(
                    embed=select_panel_embed(),
                    view=pet_select_view(),
                    attachments=[select_panel_file()],
                )
            except discord.HTTPException:
                logger.warning("ペット選択パネルを復元できませんでした: guild=%s", guild_id, exc_info=True)

        for guild_id, user_id, _channel_id, _message_id in self.store.list_owner_panels():
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue
            member = guild.get_member(user_id)
            if member is None:
                try:
                    member = await guild.fetch_member(user_id)
                except discord.HTTPException:
                    continue
            pet = self.store.get(guild_id, user_id)
            await self.refresh_owner_panel(guild, member, pet)

    @app_commands.command(name="panel", description="みんなに見えるペット選択パネルを設置します")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("テキストチャンネルで設置してください。", ephemeral=True)
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("設置できるのは管理者だけです。", ephemeral=True)
            return
        await interaction.response.send_message("ペット選択パネルを設置しました。", ephemeral=True)
        sent = await interaction.channel.send(
            embed=select_panel_embed(),
            view=pet_select_view(),
            file=select_panel_file(),
        )
        self.store.save_select_panel(interaction.guild.id, sent.channel.id, sent.id)

    @app_commands.command(name="menu", description="ペットの選択画面、または自分のパネルを開きます")
    @app_commands.guild_only()
    async def menu(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await self.show_public_select(interaction)
            return
        await self.open_own_panel(interaction)

    @app_commands.command(name="status", description="ペットの様子を見ます")
    @app_commands.describe(member="表示するメンバー（省略時は自分）")
    @app_commands.guild_only()
    async def status(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ) -> None:
        assert interaction.guild is not None
        target = member or interaction.user
        if getattr(target, "bot", False):
            await interaction.response.send_message("Botにペットはいません。", ephemeral=True)
            return
        pet = self.store.get(interaction.guild.id, target.id)
        if pet is None:
            if target.id == interaction.user.id:
                await self.show_public_select(interaction)
            else:
                await interaction.response.send_message(
                    f"{target.display_name} さんは、まだペットを飼っていません。",
                    ephemeral=True,
                )
            return
        if target.id == interaction.user.id and isinstance(target, discord.Member):
            await interaction.response.defer(ephemeral=True)
            opened = await self.refresh_owner_panel(
                interaction.guild,
                target,
                pet,
                status=True,
                hint=interaction.channel if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)) else None,
            )
            await self._reply_panel_ready(interaction, opened)
            return
        acc = self.store.get_accessory(interaction.guild.id, target.id)
        equip = self.store.get_equipped(interaction.guild.id, target.id)
        jkey, jxp = self.store.get_job(interaction.guild.id, target.id, species=pet.species)
        jlv = job_level_progress(jxp)[0]
        jinfo = get_job_info(jkey)
        eq_skills = self.store.get_equipped_skill_levels(interaction.guild.id, target.id)
        stats = compute_combat_stats(pet, equip, job_key=jkey, job_level=jlv, equipped_skills=eq_skills)
        jlabel = f"{jinfo['emoji']} {jinfo['name']}（Lv.{jlv}）"
        await interaction.response.send_message(
            embed=pet_status_embed(target, pet, accessory=acc, stats=stats, job_label=jlabel),
            file=pet_file(pet, accessory=acc),
        )

    @app_commands.command(name="adopt", description="ペットを迎えます（最大6匹まで所持可能）")
    @app_commands.describe(
        species="迎えるペットの種類",
        name="ペットの名前（16文字まで）",
        element="ペットの属性（省略時は種族の標準属性）",
    )
    @app_commands.choices(species=SPECIES_CHOICES, element=ELEMENT_CHOICES)
    @app_commands.guild_only()
    async def adopt(
        self,
        interaction: discord.Interaction,
        species: app_commands.Choice[str],
        name: str,
        element: app_commands.Choice[str] | None = None,
    ) -> None:
        await self.finish_adopt(interaction, species.value, name, element=element.value if element else None)

    @app_commands.command(name="feed", description="ペットに餌をあげます")
    @app_commands.guild_only()
    async def feed(self, interaction: discord.Interaction) -> None:
        await self.handle_action(interaction, interaction.user.id, "feed", from_button=False)

    @app_commands.command(name="play", description="ペットを愛でます")
    @app_commands.guild_only()
    async def play(self, interaction: discord.Interaction) -> None:
        await self.handle_action(interaction, interaction.user.id, "play", from_button=False)

    @app_commands.command(name="rest", description="ペットを休ませます")
    @app_commands.guild_only()
    async def rest(self, interaction: discord.Interaction) -> None:
        await self.handle_action(interaction, interaction.user.id, "rest", from_button=False)

    @app_commands.command(name="clean", description="ペットをブラッシングします")
    @app_commands.guild_only()
    async def clean(self, interaction: discord.Interaction) -> None:
        await self.handle_action(interaction, interaction.user.id, "clean", from_button=False)

    @app_commands.command(name="rename", description="ペットの名前を決めます")
    @app_commands.describe(name="新しい名前（16文字まで）")
    @app_commands.guild_only()
    async def rename(self, interaction: discord.Interaction, name: str) -> None:
        await self.finish_rename(interaction, name)

    @app_commands.command(name="release", description="ペットとお別れします")
    @app_commands.guild_only()
    async def release(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message(
                "まだペットがいません。選択パネルから迎えてください。",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            f"**{pet.name}** と本当にお別れしますか？ お別れすると、いまの成長はなくなります。",
            view=PetReleaseView(self, member.id),
            ephemeral=True,
        )

    async def _maybe_celebrate_final_evolution(
        self,
        guild: discord.Guild,
        member: discord.Member,
        pet: Pet | None,
        old_lv: int,
        new_lv: int,
        fallback_channel: discord.abc.Messageable | None = None,
    ) -> None:
        """レベルアップ・進化時に個人パネルを自動更新し、最終進化（Lv.50）到達時は記念カードを贈呈する。"""
        if pet is None:
            return
        if new_lv > old_lv:
            try:
                await self.refresh_owner_panel(guild, member, pet)
            except Exception:
                logger.warning("レベルアップ後のペットパネル更新に失敗しました: user=%s", member.id, exc_info=True)
        if evolution_stage(new_lv) != 3 or evolution_stage(old_lv) >= 3:
            return
        settings = self.store.get_pet_settings(guild.id)
        target_ch: discord.abc.Messageable | None = None
        if settings.reward_channel_id:
            ch = guild.get_channel(int(settings.reward_channel_id))
            if isinstance(ch, (discord.TextChannel, discord.Thread)):
                target_ch = ch
        if target_ch is None:
            target_ch = fallback_channel
        if target_ch is None:
            return

        avatar_bytes: bytes | None = None
        try:
            avatar_bytes = await member.display_avatar.replace(size=256, format="png").read()
        except discord.HTTPException:
            avatar_bytes = None

        try:
            png = render_final_evolution_card(
                owner_name=member.display_name,
                pet_name=pet.name,
                species=pet.species,
                level=pet.level,
                avatar_bytes=avatar_bytes,
            )
            form = growth_stage(pet.level, pet.species)
            embed = discord.Embed(
                title="👑 最終進化 特別報酬 達成！",
                description=(
                    f"{member.mention} さんの **{pet.name}** がついに最終進化 **{form}**（Lv.{pet.level}）に到達しました！\n"
                    "記念イラストカード（プレイヤー × 最終進化りすモン）をプレゼントします✨"
                ),
                color=0xD4AF37,
            )
            embed.set_image(url="attachment://final_evolution.png")
            await target_ch.send(
                content=member.mention,
                embed=embed,
                file=discord.File(io.BytesIO(png), filename="final_evolution.png"),
            )
        except Exception:
            logger.exception("最終進化記念カードの送信に失敗しました")

    async def run_pvp_battle(
        self,
        interaction: discord.Interaction,
        challenger: discord.Member,
        opponent: discord.Member,
    ) -> None:
        assert interaction.guild is not None
        guild = interaction.guild
        pet_a = self.store.get(guild.id, challenger.id)
        pet_b = self.store.get(guild.id, opponent.id)
        if pet_a is None or pet_b is None:
            await interaction.response.edit_message(
                content="⚠️ どちらかのペットが見つからなくなったため、バトルを中止しました。",
                embed=None,
                view=None,
            )
            return

        eq_a = self.store.get_equipped(guild.id, challenger.id)
        eq_b = self.store.get_equipped(guild.id, opponent.id)
        job_a, jxp_a = self.store.get_job(guild.id, challenger.id, species=pet_a.species)
        job_b, jxp_b = self.store.get_job(guild.id, opponent.id, species=pet_b.species)
        jlv_a = job_level_progress(jxp_a)[0]
        jlv_b = job_level_progress(jxp_b)[0]
        bt = is_battle_time(self.store.get_pet_settings(guild.id))
        result = simulate_pvp_battle(
            pet_a, pet_b, equip_a=eq_a, equip_b=eq_b,
            job_a=job_a, job_lv_a=jlv_a, job_b=job_b, job_lv_b=jlv_b,
            equipped_skills_a=self.store.get_equipped_skill_levels(guild.id, challenger.id),
            equipped_skills_b=self.store.get_equipped_skill_levels(guild.id, opponent.id),
        )
        winner_member = challenger if result.winner_id == challenger.id else opponent
        loser_member = opponent if result.winner_id == challenger.id else challenger
        winner_pet = pet_a if result.winner_id == challenger.id else pet_b
        loser_pet = pet_b if result.winner_id == challenger.id else pet_a

        w_food, w_xp = (3, 3) if bt else (2, 2)
        l_food, l_xp = (2, 2) if bt else (1, 1)
        w_jxp = 52 if bt else 35
        l_jxp = 30 if bt else 20

        w_updated, w_old, w_new = self.store.apply_adventure_result(
            guild.id,
            winner_member.id,
            xp_gain=w_xp,
            food_gain=w_food,
            energy_cost=8,
            hunger_cost=5,
            battle_win=1,
        )
        l_updated, l_old, l_new = self.store.apply_adventure_result(
            guild.id,
            loser_member.id,
            xp_gain=l_xp,
            food_gain=l_food,
            energy_cost=8,
            hunger_cost=5,
            battle_loss=1,
        )
        wj_key, _, wj_old, wj_new = self.store.add_job_xp(guild.id, winner_member.id, w_jxp, species=winner_pet.species)
        lj_key, _, lj_old, lj_new = self.store.add_job_xp(guild.id, loser_member.id, l_jxp, species=loser_pet.species)

        bt_tag = " 🔥【バトルタイム報酬UP中】" if bt else ""
        embed = discord.Embed(
            title=f"⚔️ ペットバトル決着！（{result.turns}ターン）{bt_tag}",
            description=(
                f"🏆 勝者: **{winner_member.display_name}** の "
                f"{winner_pet.species_info['emoji']} **{winner_pet.name}**！\n"
                f"• 勝利報酬: エサ+{w_food} / 成長+{w_xp}{_level_up_note(w_updated, w_old, w_new)}{_job_xp_note(wj_key, w_jxp, wj_old, wj_new)}\n"
                f"• 参加報酬（{loser_member.display_name}）: エサ+{l_food} / 成長+{l_xp}"
                f"{_level_up_note(l_updated, l_old, l_new)}{_job_xp_note(lj_key, l_jxp, lj_old, lj_new)}"
            ),
            color=0xF1C40F,
        )
        embed.add_field(
            name=f"{pet_a.species_info['emoji']} {pet_a.name}（Lv.{pet_a.level}）",
            value=f"`{hp_bar(result.hp_a, result.stats_a.max_hp, 10)}` {result.hp_a}/{result.stats_a.max_hp}",
            inline=True,
        )
        embed.add_field(
            name=f"{pet_b.species_info['emoji']} {pet_b.name}（Lv.{pet_b.level}）",
            value=f"`{hp_bar(result.hp_b, result.stats_b.max_hp, 10)}` {result.hp_b}/{result.stats_b.max_hp}",
            inline=True,
        )
        shown_logs = result.logs[-8:]
        embed.add_field(
            name="バトルハイライト",
            value="\n".join(shown_logs) or "決着！",
            inline=False,
        )
        await interaction.response.edit_message(content=None, embed=embed, view=None)
        fallback = interaction.channel if isinstance(interaction.channel, discord.abc.Messageable) else None
        await self._maybe_celebrate_final_evolution(guild, winner_member, w_updated, w_old, w_new, fallback)
        await self._maybe_celebrate_final_evolution(guild, loser_member, l_updated, l_old, l_new, fallback)

    async def start_interactive_pvp(
        self,
        interaction: discord.Interaction,
        challenger: discord.Member,
        opponent: discord.Member,
    ) -> None:
        assert interaction.guild is not None
        guild = interaction.guild
        party_a = self.store.get_party(guild.id, challenger.id)
        party_b = self.store.get_party(guild.id, opponent.id)
        if not party_a or not party_b:
            await interaction.response.edit_message(
                content="⚠️ どちらかのペットが見つからなくなったため、バトルを中止しました。",
                embed=None,
                view=None,
            )
            return
        view = SoloTeamSelectView(self, guild, challenger, opponent)
        view.btn_cmd.disabled = not view._ready()
        view.btn_auto.disabled = not view._ready()
        await interaction.response.edit_message(
            content=f"{challenger.mention} vs {opponent.mention} — ソロ 3vs3 チーム選出",
            embed=view.build_embed(),
            view=view,
        )
        view.message = await interaction.original_response()

    async def _finish_interactive_pvp(
        self,
        interaction: discord.Interaction,
        view: InteractivePvpView,
    ) -> None:
        assert interaction.guild is not None
        guild = interaction.guild
        session = view.session
        winner_member = view.challenger if session.winner_id == view.challenger.id else view.opponent
        loser_member = view.opponent if session.winner_id == view.challenger.id else view.challenger
        w_food, w_xp = (3, 3) if session.battle_time else (2, 2)
        l_food, l_xp = (2, 2) if session.battle_time else (1, 1)
        w_jxp = 52 if session.battle_time else 35
        l_jxp = 30 if session.battle_time else 20

        w_updated, w_old, w_new = self.store.apply_adventure_result(
            guild.id, winner_member.id, xp_gain=w_xp, food_gain=w_food, energy_cost=8, hunger_cost=5, battle_win=1
        )
        l_updated, l_old, l_new = self.store.apply_adventure_result(
            guild.id, loser_member.id, xp_gain=l_xp, food_gain=l_food, energy_cost=8, hunger_cost=5, battle_loss=1
        )
        w_sp = w_updated.species if w_updated else "dog"
        l_sp = l_updated.species if l_updated else "dog"
        wj_key, _, wj_old, wj_new = self.store.add_job_xp(guild.id, winner_member.id, w_jxp, species=w_sp)
        lj_key, _, lj_old, lj_new = self.store.add_job_xp(guild.id, loser_member.id, l_jxp, species=l_sp)
        embed = _interactive_pvp_embed(session)
        embed.add_field(
            name="🎁 対戦報酬",
            value=(
                f"• 勝利（{winner_member.display_name}）: エサ+{w_food} / 成長+{w_xp}{_level_up_note(w_updated, w_old, w_new)}{_job_xp_note(wj_key, w_jxp, wj_old, wj_new)}\n"
                f"• 参加（{loser_member.display_name}）: エサ+{l_food} / 成長+{l_xp}{_level_up_note(l_updated, l_old, l_new)}{_job_xp_note(lj_key, l_jxp, lj_old, lj_new)}"
            ),
            inline=False,
        )
        view.stop()
        if interaction.message is not None:
            await interaction.message.edit(embed=embed, view=None)
        fallback = interaction.channel if isinstance(interaction.channel, discord.abc.Messageable) else None
        await self._maybe_celebrate_final_evolution(guild, winner_member, w_updated, w_old, w_new, fallback)
        await self._maybe_celebrate_final_evolution(guild, loser_member, l_updated, l_old, l_new, fallback)

    async def handle_interactive_pvp_move(
        self,
        interaction: discord.Interaction,
        view: InteractivePvpView,
        move: str,
    ) -> None:
        session = view.session
        if session.finished:
            await interaction.response.send_message("この対戦はすでに終了しています。", ephemeral=True)
            return
        fighter = session.fighter_for(interaction.user.id)
        if fighter is None:
            await interaction.response.send_message("この対戦の参加者のみ操作できます。", ephemeral=True)
            return
        if move == "special" and fighter.sp < 50:
            await interaction.response.send_message(
                f"⚠️ SPが足りません（現在 {fighter.sp}/50）。他のコマンドを選んでください。",
                ephemeral=True,
            )
            return
        fighter.pending_move = move
        mv_info = PVP_MOVES[move]

        if not session.both_ready():
            await interaction.response.send_message(
                f"{mv_info['emoji']} **{mv_info['name']}** を選びました！（相手の選択を待っています…）",
                ephemeral=True,
            )
            if interaction.message is not None:
                try:
                    await interaction.message.edit(embed=_interactive_pvp_embed(session), view=view)
                except discord.HTTPException:
                    pass
            return

        session.resolve_turn()
        await interaction.response.defer()
        if session.finished:
            await self._finish_interactive_pvp(interaction, view)
        elif interaction.message is not None:
            await interaction.message.edit(embed=_interactive_pvp_embed(session), view=view)

    async def handle_interactive_pvp_surrender(
        self,
        interaction: discord.Interaction,
        view: InteractivePvpView,
    ) -> None:
        session = view.session
        if session.finished:
            await interaction.response.send_message("この対戦はすでに終了しています。", ephemeral=True)
            return
        fighter = session.fighter_for(interaction.user.id)
        if fighter is None:
            await interaction.response.send_message("参加者のみ操作できます。", ephemeral=True)
            return
        session.finished = True
        session.winner_id = session.opponent.user_id if fighter.user_id == session.challenger.user_id else session.challenger.user_id
        session.last_logs = [f"🏳️ {fighter.owner_name}（{fighter.pet.name}）が降参しました！"]
        await interaction.response.defer()
        await self._finish_interactive_pvp(interaction, view)

    @app_commands.command(name="battle", description="他ユーザーのペットとバトルします")
    @app_commands.describe(opponent="対戦を申し込む相手")
    @app_commands.guild_only()
    async def battle(
        self,
        interaction: discord.Interaction,
        opponent: discord.Member,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, challenger = ctx
        if opponent.bot or opponent.id == challenger.id:
            await interaction.response.send_message(
                "⚠️ 自分自身や Bot にはバトルを申し込めません。", ephemeral=True
            )
            return

        pet_a = self.store.get(guild.id, challenger.id)
        if pet_a is None:
            await interaction.response.send_message(
                "まだペットがいません。先にペットを迎えてください。", ephemeral=True
            )
            return
        pet_b = self.store.get(guild.id, opponent.id)
        if pet_b is None:
            await interaction.response.send_message(
                f"{opponent.display_name} さんはまだペットを飼っていません。", ephemeral=True
            )
            return

        bt = is_battle_time(self.store.get_pet_settings(guild.id))
        cd_sec = PVP_COOLDOWN_SEC // 2 if bt else PVP_COOLDOWN_SEC
        cd_key = (guild.id, challenger.id)
        now = time.monotonic()
        left = cd_sec - (now - self._pvp_cooldowns.get(cd_key, 0.0))
        if left > 0:
            mins, secs = divmod(int(left + 0.99), 60)
            await interaction.response.send_message(
                f"⏳ 次のバトル申し込みまであと **{mins}分{secs}秒** 待ってください。",
                ephemeral=True,
            )
            return
        self._pvp_cooldowns[cd_key] = now

        sa = compute_combat_stats(
            pet_a,
            self.store.get_equipped(guild.id, challenger.id),
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, challenger.id),
        )
        sb = compute_combat_stats(
            pet_b,
            self.store.get_equipped(guild.id, opponent.id),
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, opponent.id),
        )
        bt_note = "\n🔥 **バトルタイム開催中！** 報酬UP＆クールダウン半減！" if bt else ""
        embed = discord.Embed(
            title="⚔️ ペットバトルの挑戦状！",
            description=(
                f"{challenger.mention} が {opponent.mention} にペットバトルを申し込みました！\n"
                f"60秒以内に下のボタンで応答してください。{bt_note}"
            ),
            color=0xE74C3C,
        )
        embed.add_field(
            name=f"{pet_a.species_info['emoji']} {pet_a.name}（Lv.{pet_a.level} {sa.stage_name}）",
            value=f"HP {sa.max_hp} / 攻撃 {sa.atk} / 防御 {sa.defense} / 素早さ {sa.spd}\n装備: {sa.equip_label}",
            inline=True,
        )
        embed.add_field(
            name=f"{pet_b.species_info['emoji']} {pet_b.name}（Lv.{pet_b.level} {sb.stage_name}）",
            value=f"HP {sb.max_hp} / 攻撃 {sb.atk} / 防御 {sb.defense} / 素早さ {sb.spd}\n装備: {sb.equip_label}",
            inline=True,
        )
        await interaction.response.send_message(
            content=opponent.mention,
            embed=embed,
            view=PvpChallengeView(self, guild.id, challenger, opponent),
        )

    @app_commands.command(name="dungeon", description="ペットと一緒にダンジョンを探索します（素材・育成アイテム・限定装備ドロップ）")
    @app_commands.describe(difficulty="挑戦するダンジョン")
    @app_commands.choices(difficulty=DUNGEON_CHOICES)
    @app_commands.guild_only()
    async def dungeon(
        self,
        interaction: discord.Interaction,
        difficulty: app_commands.Choice[str],
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message(
                "まだペットがいません。先にペットを迎えてください。", ephemeral=True
            )
            return

        bt = is_battle_time(self.store.get_pet_settings(guild.id))
        cd_sec = DUNGEON_COOLDOWN_SEC // 2 if bt else DUNGEON_COOLDOWN_SEC
        cd_key = (guild.id, member.id)
        now = time.monotonic()
        left = cd_sec - (now - self._dungeon_cooldowns.get(cd_key, 0.0))
        if left > 0:
            mins, secs = divmod(int(left + 0.99), 60)
            await interaction.response.send_message(
                f"⏳ 次のダンジョン探索まであと **{mins}分{secs}秒** 待ってください。",
                ephemeral=True,
            )
            return
        self._dungeon_cooldowns[cd_key] = now

        party = self.store.get_party(guild.id, member.id)
        if len(party) >= 2:
            d_info = DUNGEONS[difficulty.value]
            d_el = DUNGEON_ELEMENTS.get(difficulty.value, "fire")
            adv_el = advantageous_element_against(d_el)
            embed = discord.Embed(
                title=f"🗺️ {d_info['name']} — 出撃ペット選択",
                description=(
                    f"ダンジョン属性: **{element_label(d_el)}**（有利属性: **{element_label(adv_el)}** ×2.0）\n"
                    f"所持ペット（{len(party)}匹）から出撃する **1匹** を選んでください！"
                ),
                color=0x3498DB,
            )
            await interaction.response.send_message(
                embed=embed,
                view=DungeonPetSelectView(self, guild.id, member.id, difficulty.value, bt, party),
            )
            return

        equipped = self.store.get_equipped(guild.id, member.id)
        jkey, jxp = self.store.get_job(guild.id, member.id, species=pet.species)
        session = DungeonExploreSession.create(
            guild.id,
            member.id,
            pet,
            difficulty.value,
            equipped_key=equipped,
            battle_time=bt,
            job_key=jkey,
            job_level=job_level_progress(jxp)[0],
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, member.id),
        )
        await interaction.response.send_message(
            embed=_dungeon_explore_embed(session),
            view=DungeonExploreView(self, session),
        )

    async def _finish_dungeon_session(
        self,
        interaction: discord.Interaction,
        session: DungeonExploreSession,
    ) -> None:
        assert interaction.guild is not None
        await interaction.response.defer()
        guild = interaction.guild
        xp_gain, food_gain, drops = session.finalize_rewards()
        updated, old_lv, new_lv = self.store.apply_adventure_result(
            guild.id,
            session.user_id,
            xp_gain=xp_gain,
            food_gain=food_gain,
            energy_cost=12,
            hunger_cost=8,
            dungeon_clear=1 if session.state == "cleared" else 0,
        )
        drop_labels: list[str] = []
        for item_key, qty in drops:
            self.store.add_item(guild.id, session.user_id, item_key, qty)
            info = ITEMS.get(item_key)
            if info:
                drop_labels.append(f"{info['emoji']} **{info['name']}** ×{qty}")
        mythical_banner = ""
        if session.state == "cleared":
            crystal_key = roll_dungeon_pet_drop(session.dungeon_key, battle_time=session.battle_time)
            if crystal_key and crystal_key in ITEMS:
                self.store.add_item(guild.id, session.user_id, crystal_key, 1)
                ci = ITEMS[crystal_key]
                drop_labels.append(f"{ci['emoji']} **{ci['name']}** ×1")
                mythical_banner = f"\n🌈🌠 **奇跡のドロップ！！ {ci['emoji']} {ci['name']} を獲得しました！**（`/pet bag` から召喚できます！）"
        jxp_gain = (68 if session.battle_time else 45) if session.state == "cleared" else (27 if session.battle_time else 18)
        jkey, _, j_old, j_new = self.store.add_job_xp(guild.id, session.user_id, jxp_gain, species=session.pet.species)
        reward_txt = (
            f"エサ **+{food_gain}** / 成長 **+{xp_gain}**{_level_up_note(updated, old_lv, new_lv)}"
            f"{_job_xp_note(jkey, jxp_gain, j_old, j_new)}\n"
            + ("ドロップ: " + "、".join(drop_labels) if drop_labels else "ドロップ: なし")
            + mythical_banner
        )
        await interaction.edit_original_response(
            embed=_dungeon_explore_embed(session, reward_summary=reward_txt),
            view=None,
        )
        member = guild.get_member(session.user_id)
        if member is not None:
            fallback = interaction.channel if isinstance(interaction.channel, discord.abc.Messageable) else None
            await self._maybe_celebrate_final_evolution(guild, member, updated, old_lv, new_lv, fallback)

    async def handle_dungeon_branch(
        self,
        interaction: discord.Interaction,
        session: DungeonExploreSession,
        idx: int,
    ) -> None:
        session.choose_branch(idx)
        await interaction.response.edit_message(
            embed=_dungeon_explore_embed(session),
            view=DungeonExploreView(self, session),
        )

    async def handle_dungeon_combat(
        self,
        interaction: discord.Interaction,
        session: DungeonExploreSession,
        action: str,
    ) -> None:
        if action == "special" and session.sp < 50:
            await interaction.response.send_message(
                f"⚠️ SPが足りません（現在 {session.sp}/50）。たたかう・ぼうぎょでSPを溜めてください。",
                ephemeral=True,
            )
            return
        if action == "unison" and session.sp < 80:
            await interaction.response.send_message(
                f"⚠️ 合体技には SP 80 必要です（現在 {session.sp}/80）。たたかう・ぼうぎょでSPを溜めてください。",
                ephemeral=True,
            )
            return
        if action == "unison" and getattr(session, "partner_pet", None) is None and interaction.guild is not None:
            party = self.store.get_party(interaction.guild.id, session.user_id)
            partner = next((p for p in party if p.slot != session.pet.slot), None)
            setattr(session, "partner_pet", partner)
        session.combat_action(action)
        if session.state in ("cleared", "defeated"):
            await self._finish_dungeon_session(interaction, session)
            return
        await interaction.response.edit_message(
            embed=_dungeon_explore_embed(session),
            view=DungeonExploreView(self, session),
        )

    async def handle_dungeon_flee(
        self,
        interaction: discord.Interaction,
        session: DungeonExploreSession,
    ) -> None:
        session.state = "fled"
        session.logs = ["🏃 ダンジョンから安全に帰還しました。道中で見つけた素材は持ち帰りました！"]
        await self._finish_dungeon_session(interaction, session)

    def _build_craft_embed(self, member: discord.Member, inventory: dict[str, int]) -> discord.Embed:
        embed = discord.Embed(
            title=f"🛠️ {member.display_name} の素材クラフト工房",
            description="ダンジョンで集めた素材を消費して、育成アイテムや限定装備をクラフトできます！",
            color=0xE67E22,
        )
        mat_keys = ("forest_crystal", "ancient_gear", "flame_stone", "star_shard")
        mat_lines = [
            f"{ITEMS[k]['emoji']} {ITEMS[k]['name']}: **{inventory.get(k, 0)}個**"
            for k in mat_keys
            if k in ITEMS
        ]
        embed.add_field(name="📦 所持素材", value="　".join(mat_lines), inline=False)

        recipe_lines: list[str] = []
        for rkey, rec in CRAFT_RECIPES.items():
            item_info = ITEMS.get(str(rec["result_item"]), {})
            status = "✅ 作成可能" if can_craft(inventory, rkey) else "🔒 素材不足"
            recipe_lines.append(
                f"{item_info.get('emoji', '🛠️')} **{item_info.get('name', rkey)}**（{status}）\n"
                f"　必要素材: {format_recipe_cost(rkey, inventory)}\n"
                f"　効果: {item_info.get('desc', '')}"
            )
        embed.add_field(name="📜 クラフトレシピ一覧", value="\n".join(recipe_lines)[:1024], inline=False)
        return embed

    async def handle_craft_execute(self, interaction: discord.Interaction, recipe_key: str) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        rec = CRAFT_RECIPES.get(recipe_key)
        if rec is None:
            await interaction.response.send_message("⚠️ レシピが見つかりません。", ephemeral=True)
            return
        inv = self.store.get_inventory(guild.id, member.id)
        if not can_craft(inv, recipe_key):
            await interaction.response.send_message(
                f"⚠️ 素材が足りません！必要素材: {format_recipe_cost(recipe_key, inv)}",
                ephemeral=True,
            )
            return
        mats: dict[str, int] = rec["materials"]  # type: ignore[assignment]
        for k, qty in mats.items():
            self.store.consume_item(guild.id, member.id, k, qty)
        res_item = str(rec["result_item"])
        res_qty = int(rec["result_qty"])
        self.store.add_item(guild.id, member.id, res_item, res_qty)
        item_info = ITEMS.get(res_item, {})
        new_inv = self.store.get_inventory(guild.id, member.id)
        embed = self._build_craft_embed(member, new_inv)
        await interaction.response.edit_message(
            content=f"🎉 {item_info.get('emoji', '🛠️')} **{item_info.get('name', res_item)}** ×{res_qty} をクラフトしました！（`/pet bag` で装備・使用できます）",
            embed=embed,
            view=CraftSelectView(self, member.id, new_inv),
        )

    @app_commands.command(name="craft", description="ダンジョン素材から限定装備や育成アイテムをクラフトします")
    @app_commands.guild_only()
    async def craft(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        inv = self.store.get_inventory(guild.id, member.id)
        await interaction.response.send_message(
            embed=self._build_craft_embed(member, inv),
            view=CraftSelectView(self, member.id, inv),
            ephemeral=True,
        )

    def _build_job_embed(self, member: discord.Member, pet: Pet, job_key: str, job_xp: int) -> discord.Embed:
        jinfo = get_job_info(job_key)
        jlv, into, need = job_level_progress(job_xp)
        tier_label = "🌟 上級ジョブ" if int(jinfo["tier"]) == 2 else "⚔️ 初期ジョブ"
        bar = f"`{stat_bar(into / need * 100)}` **{into}/{need}**" if need else "**MAX**"
        embed = discord.Embed(
            title=f"{jinfo['emoji']} {pet.name} のジョブ — {jinfo['name']}（{tier_label}）",
            description=(
                f"*{jinfo['flavor']}*\n"
                f"ジョブLv.**{jlv}**　次まで {bar}\n"
                f"（プレイヤー戦・ダンジョン・RPGバトルでジョブ経験値が貯まります）"
            ),
            color=0xD4AF37 if int(jinfo["tier"]) == 2 else 0x5865F2,
        )
        embed.add_field(
            name="✨ ジョブ専用スキル",
            value=(
                f"• 必殺技: **{jinfo['skill_name']}**\n"
                f"• 支援技: **{jinfo['support_skill']}**"
            ),
            inline=False,
        )
        embed.add_field(
            name="📊 ジョブ補正（ジョブLvボーナス含む）",
            value=(
                f"HP ×{jinfo['hp_mult']:.2f} ／ 攻撃 ×{jinfo['atk_mult']:.2f} ／ "
                f"防御 ×{jinfo['def_mult']:.2f} ／ 素早さ ×{jinfo['spd_mult']:.2f} ／ "
                f"会心 +{int(round(float(jinfo['crit_bonus']) * 100))}%"
            ),
            inline=False,
        )
        promos = available_promotions(job_key, jlv)
        if int(jinfo["tier"]) == 1:
            if promos:
                p_lines = [
                    f"• {ALL_JOBS[k]['emoji']} **{ALL_JOBS[k]['name']}**（{ALL_JOBS[k]['skill_name']} ／ {ALL_JOBS[k]['support_skill']}）"
                    for k in promos
                ]
                embed.add_field(
                    name="🌟 上級ジョブへ転職可能！（下のメニューから選択）",
                    value="\n".join(p_lines),
                    inline=False,
                )
            else:
                p_keys = list(jinfo["promotions"])  # type: ignore[arg-type]
                p_names = " / ".join(f"{ALL_JOBS[k]['emoji']}{ALL_JOBS[k]['name']}" for k in p_keys)
                embed.add_field(
                    name=f"🔒 上級ジョブ解放条件（ジョブLv.{PROMOTION_LEVEL}）",
                    value=f"あと **Lv.{PROMOTION_LEVEL - jlv}** 上げると {p_names} へ転職できます！",
                    inline=False,
                )
        return embed

    async def handle_job_change(self, interaction: discord.Interaction, target_job_key: str) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return
        cur_key, cur_xp = self.store.get_job(guild.id, member.id, species=pet.species)
        cur_lv = job_level_progress(cur_xp)[0]
        target_info = get_job_info(target_job_key)
        if int(target_info["tier"]) == 2 and cur_lv < PROMOTION_LEVEL:
            await interaction.response.send_message(
                f"🔒 上級ジョブへ転職するには **ジョブLv.{PROMOTION_LEVEL}** が必要です（現在 Lv.{cur_lv}）。",
                ephemeral=True,
            )
            return
        new_key, new_xp = self.store.set_job(guild.id, member.id, target_job_key)
        new_lv = job_level_progress(new_xp)[0]
        jinfo = get_job_info(new_key)
        prefix = "🌟 **上級ジョブへ転職しました！**" if int(jinfo["tier"]) == 2 else "✅ **ジョブを変更しました！**"
        await interaction.response.edit_message(
            content=f"{prefix} {pet.name} は {jinfo['emoji']} **{jinfo['name']}**（Lv.{new_lv}）になりました！",
            embed=self._build_job_embed(member, pet, new_key, new_xp),
            view=PetJobView(self, member.id, new_key, new_lv),
        )

    @app_commands.command(name="skill", description="スキルポイント（SP）を使ってスキルを習得・装備（最大3枠）します")
    @app_commands.guild_only()
    async def skill(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return
        embed = self._build_skill_embed(guild.id, member.id, pet)
        view = PetSkillView(self, guild.id, member.id, pet)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    def _build_skill_embed(
        self,
        guild_id: int,
        user_id: int,
        pet: Pet,
        category: str = "general",
        notice: str | None = None,
    ) -> discord.Embed:
        from utils.pet_skills import (
            JOB_FAMILY_LABELS,
            MAX_EQUIP_SKILLS,
            MAX_SKILL_LEVEL,
            PET_SKILLS,
            SKILL_CATEGORY_LABELS,
            available_skill_points,
            format_skill_effect,
            is_skill_usable_for_job,
            job_family_for,
            total_skill_points,
        )

        learned = self.store.get_learned_skill_levels(guild_id, user_id)
        equipped = self.store.get_equipped_skills(guild_id, user_id)
        jkey, _ = self.store.get_job(guild_id, user_id, species=pet.species)
        jinfo = get_job_info(jkey)
        fam = job_family_for(jkey)
        inv = self.store.get_inventory(guild_id, user_id)
        tot_sp = total_skill_points(pet.level)
        rem_sp = available_skill_points(pet.level, learned)

        eq_lines: list[str] = []
        for i, k in enumerate(equipped, 1):
            sk = PET_SKILLS[k]
            lv = learned.get(k, 1)
            warn = " ⚠️(現ジョブ対象外)" if not is_skill_usable_for_job(sk, jkey) else ""
            eq_lines.append(f"`枠{i}` {sk.emoji} **{sk.name} Lv.{lv}**{warn} — {format_skill_effect(sk, lv)}")
        if not eq_lines:
            eq_lines = ["まだスキルが装備されていません（習得後、下のメニューから最大3枠まで装備できます）"]

        cat_lines: list[str] = []
        for k, sk in PET_SKILLS.items():
            if sk.category != category:
                continue
            if k in learned:
                lv = learned[k]
                tag = f"⚡Lv.{lv}" if k in equipped else f"✅Lv.{lv}"
                up_info = "MAX" if lv >= MAX_SKILL_LEVEL else f"強化{sk.upgrade_sp_cost}SP"
                cat_lines.append(f"`[{tag}|{up_info}]` {sk.emoji} **{sk.name}** — {format_skill_effect(sk, lv)}")
            else:
                req = ""
                if sk.job_family:
                    req = f"/{JOB_FAMILY_LABELS.get(sk.job_family, '')}"
                elif sk.required_book:
                    has_b = inv.get(sk.required_book, 0) > 0
                    bname = str(ITEMS.get(sk.required_book, {}).get("name", sk.required_book))
                    req = f"/{'📖所持' if has_b else '🔒' + bname}"
                cat_lines.append(f"`[未|{sk.sp_cost}SP{req}]` {sk.emoji} **{sk.name}** — {sk.desc}")

        owned_books = [
            f"📖{ITEMS[k]['name']}×{qty}"
            for k, qty in inv.items()
            if qty > 0 and k in ITEMS and ITEMS[k].get("kind") == "skill_book"
        ]
        book_line = " / ".join(owned_books) if owned_books else "なし（ダンジョンボス撃破でドロップ！）"
        cat_title = SKILL_CATEGORY_LABELS.get(category, "📘 汎用スキル")

        header = f"{notice}\n\n" if notice else ""
        embed = discord.Embed(
            title=f"📘 {pet.name} のスキル習得・Lv強化＆装備（残りSP: {rem_sp} / 総SP: {tot_sp}）",
            description=(
                f"{header}現在ジョブ: {jinfo['emoji']} **{jinfo['name']}**（{JOB_FAMILY_LABELS.get(fam, '')}）\n"
                f"所持スキル書: {book_line}\n"
                f"習得スキルは **最大 Lv.{MAX_SKILL_LEVEL}（効果1.6倍）** まで強化でき、**最大 {MAX_EQUIP_SKILLS}枠** 装備できます！"
            ),
            color=0x5DADE2,
        )
        embed.add_field(
            name=f"⚡ 装備中スキル（{len(equipped)} / {MAX_EQUIP_SKILLS}枠）",
            value="\n".join(eq_lines)[:1024],
            inline=False,
        )
        embed.add_field(
            name=f"{cat_title}（全{len(cat_lines)}種）",
            value="\n".join(cat_lines)[:1024] or "なし",
            inline=False,
        )
        return embed

    @app_commands.command(name="job", description="ペットのジョブ確認・変更・上級ジョブへの転職を行います")
    @app_commands.guild_only()
    async def job(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return
        jkey, jxp = self.store.get_job(guild.id, member.id, species=pet.species)
        jlv = job_level_progress(jxp)[0]
        await interaction.response.send_message(
            embed=self._build_job_embed(member, pet, jkey, jxp),
            view=PetJobView(self, member.id, jkey, jlv),
            ephemeral=True,
        )

    async def handle_accessory_change(self, interaction: discord.Interaction, raw_key: str) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return
        new_acc = None if raw_key == "none" else self.store.set_accessory(guild.id, member.id, raw_key)
        if raw_key == "none":
            self.store.set_accessory(guild.id, member.id, None)
        await interaction.response.defer(ephemeral=True)
        fname = pet_gif_filename(pet, accessory=new_acc)
        label = f"{PET_ACCESSORIES[new_acc]['emoji']} **{PET_ACCESSORIES[new_acc]['name']}**" if new_acc else "なし（外しました）"
        embed = discord.Embed(
            title=f"🎀 {pet.name} の着せ替え",
            description=f"現在の装飾品: {label}",
            color=0xE8A0B8,
        )
        embed.set_image(url=f"attachment://{fname}")
        f = await asyncio.to_thread(pet_file, pet, accessory=new_acc)
        await interaction.edit_original_response(
            embed=embed,
            attachments=[f],
            view=PetAccessoryView(self, member.id, new_acc),
        )
        await self.refresh_owner_panel(guild, member, pet)

    @app_commands.command(name="accessory", description="ペットにリボン・王冠・メガネなどの装飾品を付けます")
    @app_commands.guild_only()
    async def accessory(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return
        cur_acc = self.store.get_accessory(guild.id, member.id)
        await interaction.response.defer(ephemeral=True)
        fname = pet_gif_filename(pet, accessory=cur_acc)
        label = f"{PET_ACCESSORIES[cur_acc]['emoji']} **{PET_ACCESSORIES[cur_acc]['name']}**" if cur_acc else "なし"
        embed = discord.Embed(
            title=f"🎀 {pet.name} の着せ替え",
            description=(
                f"現在の装飾品: {label}\n"
                "下のメニューから好きな装飾品を選ぶと、ペットのGIFと個人パネルに即反映されます！"
            ),
            color=0xE8A0B8,
        )
        embed.set_image(url=f"attachment://{fname}")
        f = await asyncio.to_thread(pet_file, pet, accessory=cur_acc)
        await interaction.followup.send(
            embed=embed,
            file=f,
            view=PetAccessoryView(self, member.id, cur_acc),
            ephemeral=True,
        )

    async def handle_raid_action(
        self,
        interaction: discord.Interaction,
        view: RaidBossView,
        action: str,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        chosen_slot = self._raid_pet_slots.get((view.session.channel_id, member.id))
        pet = (
            self.store.get_pet_slot(guild.id, member.id, chosen_slot)
            if chosen_slot is not None
            else self.store.get(guild.id, member.id)
        ) or self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message(
                "まだペットがいません。先にペットを迎えて参加してください！",
                ephemeral=True,
            )
            return

        equipped = self.store.get_equipped(guild.id, member.id)
        jkey, jxp = self.store.get_job(guild.id, member.id, species=pet.species)
        ok, msg = view.session.perform_action(
            pet,
            action,
            equipped_key=equipped,
            job_key=jkey,
            job_level=job_level_progress(jxp)[0],
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, member.id),
        )
        if not ok:
            await interaction.response.send_message(msg, ephemeral=True)
            return

        if view.session.finished and view.session.victory:
            await interaction.response.defer()
            await self.finalize_raid(view, victory=True)
            return

        await interaction.response.edit_message(
            embed=build_raid_embed(view.session, guild),
            view=view,
        )

    async def finalize_raid(self, view: RaidBossView, *, victory: bool) -> None:
        session = view.session
        session.finished = True
        session.victory = victory
        view.stop()
        for child in view.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

        self._active_raids.pop(session.channel_id, None)
        guild = self.bot.get_guild(session.guild_id)
        fallback = view.message.channel if view.message is not None else None

        top = session.top_contributors(len(session.damages) or 1)
        mvp_id = top[0][0] if (victory and top) else None
        level_notes: list[str] = []
        mythical_winners: list[str] = []
        final_evolutions: list[tuple[discord.Member, Pet, int, int]] = []

        for uid, dmg in session.damages.items():
            if victory:
                is_mvp = uid == mvp_id
                xp_gain = session.reward_xp + (session.mvp_xp if is_mvp else 0)
                food_gain = session.reward_food + (session.mvp_food if is_mvp else 0)
                updated, old_lv, new_lv = self.store.apply_adventure_result(
                    session.guild_id,
                    uid,
                    xp_gain=xp_gain,
                    food_gain=food_gain,
                    energy_cost=12,
                    hunger_cost=8,
                    raid_clear=1,
                    raid_damage=dmg,
                )
                if session.drop_item:
                    self.store.add_item(session.guild_id, uid, session.drop_item, 1)
                c_key = roll_raid_pet_drop(session.tier_key, is_mvp=is_mvp)
                if c_key and c_key in ITEMS:
                    self.store.add_item(session.guild_id, uid, c_key, 1)
                    ci = ITEMS[c_key]
                    m_u = guild.get_member(uid) if guild else None
                    u_name = m_u.display_name if m_u else f"ID:{uid}"
                    mythical_winners.append(f"• **{u_name}** → {ci['emoji']} **{ci['name']}**")
            else:
                updated, old_lv, new_lv = self.store.apply_adventure_result(
                    session.guild_id,
                    uid,
                    xp_gain=1,
                    food_gain=1,
                    energy_cost=8,
                    hunger_cost=5,
                    raid_damage=dmg,
                )
            note = _level_up_note(updated, old_lv, new_lv)
            if note and updated is not None:
                level_notes.append(f"• **{updated.name}**:{note}")
            if guild is not None and updated is not None and evolution_stage(new_lv) == 3 > evolution_stage(old_lv):
                m = guild.get_member(uid)
                if m is not None:
                    final_evolutions.append((m, updated, old_lv, new_lv))

        embed = build_raid_embed(session, guild)
        if victory and mvp_id is not None:
            mvp_member = guild.get_member(mvp_id) if guild else None
            mvp_name = mvp_member.display_name if mvp_member else f"ID:{mvp_id}"
            drop_line = ""
            if session.drop_item and session.drop_item in ITEMS:
                di = ITEMS[session.drop_item]
                drop_line = f"\n🎁 限定ドロップ（全員）: {di['emoji']} **{di['name']}** ×1"
            embed.add_field(
                name="🎁 討伐報酬",
                value=(
                    f"参加者全員: エサ **+{session.reward_food}** / 成長 **+{session.reward_xp}**\n"
                    f"👑 MVP（**{mvp_name}**）追加報酬: エサ **+{session.mvp_food}** / 成長 **+{session.mvp_xp}**"
                    f"{drop_line}"
                ),
                inline=False,
            )
            if mythical_winners:
                embed.add_field(
                    name="🌈🌠 奇跡の幻ペット召喚晶ドロップ！（`/pet bag` で召喚）",
                    value="\n".join(mythical_winners[:10]),
                    inline=False,
                )
        elif session.damages:
            embed.add_field(
                name="🎁 参加報酬",
                value="参加メンバー全員: エサ **+1** / 成長 **+1**",
                inline=False,
            )
        if level_notes:
            embed.add_field(
                name="✨ レベルアップ・進化",
                value="\n".join(level_notes[:10]),
                inline=False,
            )

        if view.message is not None:
            try:
                await view.message.edit(embed=embed, view=view)
            except discord.HTTPException:
                pass

        if guild is not None:
            for m, p, o_lv, n_lv in final_evolutions:
                await self._maybe_celebrate_final_evolution(guild, m, p, o_lv, n_lv, fallback)

    async def _spawn_raid_in_channel(
        self,
        guild: discord.Guild,
        channel: discord.TextChannel,
        tier_key: str,
        *,
        announce_text: str | None = None,
    ) -> RaidSession | None:
        existing = self._active_raids.get(channel.id)
        if existing is not None and not existing.finished and time.time() < existing.ends_at:
            return None
        session = RaidSession.create(guild.id, channel.id, tier_key)
        self._active_raids[channel.id] = session
        view = RaidBossView(self, session)
        bfile = raid_boss_file(tier_key)
        if bfile is not None:
            msg = await channel.send(
                content=announce_text,
                embed=build_raid_embed(session, guild),
                file=bfile,
                view=view,
            )
        else:
            msg = await channel.send(
                content=announce_text,
                embed=build_raid_embed(session, guild),
                view=view,
            )
        view.message = msg
        return session

    @app_commands.command(name="raid", description="レイドボス・記念日限定ボスを召喚してみんなで戦います")
    @app_commands.describe(tier="レイドボスまたは記念日限定ボスの種類")
    @app_commands.choices(tier=RAID_CHOICES)
    @app_commands.guild_only()
    async def raid(
        self,
        interaction: discord.Interaction,
        tier: app_commands.Choice[str],
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if interaction.channel is None:
            return

        if self.store.get(guild.id, member.id) is None:
            await interaction.response.send_message(
                "まだペットがいません。先にペットを迎えてください。", ephemeral=True
            )
            return

        existing = self._active_raids.get(interaction.channel.id)
        if existing is not None and not existing.finished and time.time() < existing.ends_at:
            await interaction.response.send_message(
                f"⚠️ このチャンネルでは現在 **{existing.boss_name}** とのレイド戦が進行中です！",
                ephemeral=True,
            )
            return

        session = RaidSession.create(guild.id, interaction.channel.id, tier.value)
        self._active_raids[interaction.channel.id] = session
        view = RaidBossView(self, session)
        bfile = raid_boss_file(tier.value)
        if bfile is not None:
            await interaction.response.send_message(
                embed=build_raid_embed(session, guild),
                file=bfile,
                view=view,
            )
        else:
            await interaction.response.send_message(
                embed=build_raid_embed(session, guild),
                view=view,
            )
        view.message = await interaction.original_response()

    @app_commands.command(name="scout", description="運とタイミングで特別なりすモンをスカウトします")
    @app_commands.guild_only()
    async def scout(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if self.store.get(guild.id, member.id) is None:
            await interaction.response.send_message(
                "まだペットがいません。先にペットを迎えてからスカウトに挑戦してください。",
                ephemeral=True,
            )
            return

        bt = is_battle_time(self.store.get_pet_settings(guild.id))
        cd_sec = SCOUT_COOLDOWN_SEC // 2 if bt else SCOUT_COOLDOWN_SEC
        cd_key = (guild.id, member.id)
        now = time.monotonic()
        left = cd_sec - (now - self._scout_cooldowns.get(cd_key, 0.0))
        if left > 0:
            mins, secs = divmod(int(left + 0.99), 60)
            hours, mins = divmod(mins, 60)
            wait = f"{hours}時間{mins}分" if hours else f"{mins}分{secs}秒"
            await interaction.response.send_message(
                f"⏳ 次のスカウトまであと **{wait}** 待ってください。", ephemeral=True
            )
            return
        self._scout_cooldowns[cd_key] = now

        res = roll_scout(battle_time=bt)
        if res.found_species is not None:
            info = SPECIAL_SPECIES[res.found_species]
            cur_pet = self.store.get(guild.id, member.id)
            preview_lv = cur_pet.level if cur_pet is not None else 1
            img_bytes = await asyncio.to_thread(render_pet_image, res.found_species, preview_lv)
            fname = f"scout_{res.found_species}_lv{preview_lv}.png"
            file = discord.File(io.BytesIO(img_bytes), filename=fname)
            embed = discord.Embed(
                title=f"🤝 スカウト遭遇！ {info['emoji']} {info['name']}",
                description=res.message,
                color=0xD4AF37,
            )
            embed.set_image(url=f"attachment://{fname}")
            await interaction.response.send_message(
                embed=embed,
                file=file,
                view=ScoutAcceptView(self, guild.id, member.id, res.found_species),
            )
            return

        if res.bonus_food:
            self.store.apply_adventure_result(guild.id, member.id, food_gain=res.bonus_food)
        if res.bonus_item:
            self.store.add_item(guild.id, member.id, res.bonus_item, 1)
        await interaction.response.send_message(res.message, ephemeral=True)

    async def handle_bag_select(self, interaction: discord.Interaction, item_key: str) -> None:
        assert interaction.guild is not None
        assert isinstance(interaction.user, discord.Member)
        guild = interaction.guild
        member = interaction.user
        info = ITEMS.get(item_key)
        if info is None:
            await interaction.response.send_message("⚠️ アイテムが見つかりません。", ephemeral=True)
            return

        if info["kind"] == "equip":
            inv = self.store.get_inventory(guild.id, member.id)
            if inv.get(item_key, 0) <= 0:
                await interaction.response.send_message("⚠️ その装備を所持していません。", ephemeral=True)
                return
            current = self.store.get_equipped(guild.id, member.id)
            if current == item_key:
                self.store.equip_item(guild.id, member.id, None)
                await interaction.response.edit_message(
                    content=f"➖ {info['emoji']} **{info['name']}** を外しました。",
                    embed=None,
                    view=None,
                )
            else:
                self.store.equip_item(guild.id, member.id, item_key)
                await interaction.response.edit_message(
                    content=f"✅ {info['emoji']} **{info['name']}** を装備しました！（{info['desc']}）",
                    embed=None,
                    view=None,
                )
            return

        if info["kind"] == "consumable":
            if not self.store.consume_item(guild.id, member.id, item_key, 1):
                await interaction.response.send_message("⚠️ アイテムが足りません。", ephemeral=True)
                return
            if item_key == "premium_food":
                updated, old_lv, new_lv = self.store.apply_adventure_result(
                    guild.id, member.id, xp_gain=3, hunger_cost=-50
                )
                msg = f"🍖 **特選おやつ** をあげました！ 成長+3 / まんぷく回復！{_level_up_note(updated, old_lv, new_lv)}"
                await interaction.response.edit_message(content=msg, embed=None, view=None)
                fallback = interaction.channel if isinstance(interaction.channel, discord.abc.Messageable) else None
                await self._maybe_celebrate_final_evolution(guild, member, updated, old_lv, new_lv, fallback)
                return
            if item_key == "energy_drink":
                self.store.apply_adventure_result(guild.id, member.id, energy_cost=-100)
                await interaction.response.edit_message(
                    content="🧪 **元気ドリンク** を使いました！ げんきが全回復しました！",
                    embed=None,
                    view=None,
                )
                return
            if item_key == "mc_golden_apple":
                updated, old_lv, new_lv = self.store.apply_adventure_result(
                    guild.id, member.id, xp_gain=5, hunger_cost=-100, energy_cost=-100
                )
                msg = f"🍎 **金のリンゴ** をあげました！ 成長+5 / まんぷく＆げんき全回復！{_level_up_note(updated, old_lv, new_lv)}"
                await interaction.response.edit_message(content=msg, embed=None, view=None)
                fallback = interaction.channel if isinstance(interaction.channel, discord.abc.Messageable) else None
                await self._maybe_celebrate_final_evolution(guild, member, updated, old_lv, new_lv, fallback)
                return

        if info["kind"] == "pet_crystal":
            import random as _rnd
            from utils.pet_traits import format_trait_line, roll_nature

            sp_key = str(info.get("species", ""))
            sp_info = MYTHICAL_SPECIES.get(sp_key) or MECHA_SPECIES.get(sp_key)
            if sp_info is None:
                await interaction.response.send_message("⚠️ 召喚対象の限定ペットが見つかりませんでした。", ephemeral=True)
                return
            party = self.store.get_party(guild.id, member.id)
            if len(party) >= MAX_PARTY_SIZE:
                await interaction.response.send_message(
                    f"⚠️ パーティが満員（{MAX_PARTY_SIZE}/{MAX_PARTY_SIZE}匹）です！\n"
                    "先に `/pet release` で空き枠を作ってから、もう一度 `/pet bag` で召喚してください（クリスタルは消費されません）。",
                    ephemeral=True,
                )
                return
            if not self.store.consume_item(guild.id, member.id, item_key, 1):
                await interaction.response.send_message("⚠️ 召喚クリスタルを所持していません。", ephemeral=True)
                return
            nat = roll_nature()
            is_shiny = _rnd.random() < 0.10  # 幻・SD機体召喚は色違い率10%
            iv = _rnd.randint(5, 10)         # 高個体値保証 (+5%〜+10%)
            summoned = self.store.adopt(
                guild.id,
                member.id,
                sp_info["name"][:NAME_MAX],
                sp_key,
                allow_special=True,
                nature=nat,
                is_shiny=is_shiny,
                iv_bonus=iv,
            )
            if summoned is None:
                self.store.add_item(guild.id, member.id, item_key, 1)
                await interaction.response.send_message("⚠️ 召喚処理に失敗しました（クリスタルを返還しました）。", ephemeral=True)
                return
            is_mecha = sp_key in MECHA_SPECIES
            title_pfx = "🤖 SD機体ロールアウト！" if is_mecha else "🌠 幻のりすモン降臨！"
            shiny_banner = "🌈✨ **さらに超レア！色違い（シャイニー）機体/幻が降臨しました！！** ✨🌈\n" if summoned.is_shiny else ""
            await interaction.response.edit_message(
                content=None,
                embed=discord.Embed(
                    title=f"{title_pfx} — {summoned.display_name_with_shiny}",
                    description=(
                        f"{shiny_banner}"
                        f"{sp_info['emoji']} **{summoned.display_name_with_shiny}**（{element_label(summoned.element)} / 枠{summoned.slot}/{MAX_PARTY_SIZE}）が仲間に加わりました！\n"
                        f"*{sp_info['flavor']}*\n"
                        f"{format_trait_line(summoned.nature, summoned.is_shiny, summoned.iv_bonus)}\n\n"
                        "👉 `/pet_party` でパーティを確認・`/pet_sphere` でスフィア盤を強化できます！"
                    ),
                    color=0xFFD700 if summoned.is_shiny else 0x9B59B6,
                ),
                view=None,
            )
            return

        if info["kind"] == "skill_book":
            from utils.pet_skills import PET_SKILLS

            inv = self.store.get_inventory(guild.id, member.id)
            if inv.get(item_key, 0) <= 0:
                await interaction.response.send_message("⚠️ その秘伝書を所持していません。", ephemeral=True)
                return
            target_sk = next((sk for sk in PET_SKILLS.values() if sk.required_book == item_key), None)
            if target_sk is None:
                await interaction.response.send_message("⚠️ 対応する秘伝スキルが見つかりませんでした。", ephemeral=True)
                return
            learned = self.store.get_learned_skill_levels(guild.id, member.id)
            if target_sk.key in learned:
                lv = learned[target_sk.key]
                await interaction.response.edit_message(
                    content=(
                        f"📖 {info['emoji']} **{info['name']}** のスキル {target_sk.emoji} **{target_sk.name}（Lv.{lv}）** はすでに習得済みです！\n"
                        f"👉 `/pet skill` から **Lv強化・装備** を行えます。"
                    ),
                    embed=None,
                    view=None,
                )
                return
            ok, msg = self.store.learn_skill(guild.id, member.id, target_sk.key)
            if ok:
                msg += "\n👉 `/pet skill` の「⚡装備 / 解除」からスキル枠へ装備してバトルで使えます！"
            await interaction.response.edit_message(content=msg, embed=None, view=None)
            return

    @app_commands.command(name="bag", description="所持している素材・育成アイテム・限定装備を確認・使用・装備します")
    @app_commands.guild_only()
    async def bag(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        inv = self.store.get_inventory(guild.id, member.id)
        equipped = self.store.get_equipped(guild.id, member.id)

        embed = discord.Embed(
            title=f"🎒 {member.display_name} のりすモンバッグ",
            color=0xD4AF37,
        )
        eq_lines, use_lines, book_lines, crystal_lines, mat_lines = [], [], [], [], []
        for k, qty in inv.items():
            info = ITEMS.get(k)
            if not info:
                continue
            line = f"{info['emoji']} **{info['name']}** ×{qty} — {info['desc']}"
            if info["kind"] == "equip":
                mark = " 🟢【装備中】" if k == equipped else ""
                eq_lines.append(line + mark)
            elif info["kind"] == "consumable":
                use_lines.append(line)
            elif info["kind"] == "skill_book":
                book_lines.append(line)
            elif info["kind"] == "pet_crystal":
                crystal_lines.append(line)
            else:
                mat_lines.append(line)

        if crystal_lines:
            embed.add_field(name="🌠 幻の召喚クリスタル（下のメニューから召喚可）", value="\n".join(crystal_lines)[:1024], inline=False)
        embed.add_field(name="🛡️ 限定装備", value="\n".join(eq_lines)[:1024] or "なし", inline=False)
        embed.add_field(name="🍖 育成アイテム", value="\n".join(use_lines)[:1024] or "なし", inline=False)
        if book_lines:
            embed.add_field(name="📖 秘伝スキル書（下のメニューから習得可）", value="\n".join(book_lines)[:1024], inline=False)
        embed.add_field(name="💠 素材", value="\n".join(mat_lines)[:1024] or "なし", inline=False)

        if eq_lines or use_lines or book_lines or crystal_lines:
            view = discord.ui.View(timeout=180)
            view.add_item(BagItemSelect(self, member.id, inv, equipped))
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="battle_time", description="バトルタイム（報酬UP＆CD半減の時間帯・日本時間）を設定します")
    @app_commands.describe(
        start_hour="開始時刻（0〜23、例: 20）",
        end_hour="終了時刻（0〜23、例: 22）",
        channel="開始時に自動告知を送るチャンネル（任意）",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def battle_time(
        self,
        interaction: discord.Interaction,
        start_hour: app_commands.Range[int, 0, 23],
        end_hour: app_commands.Range[int, 0, 23],
        channel: discord.TextChannel | None = None,
    ) -> None:
        assert interaction.guild is not None
        self.store.update_pet_settings(
            interaction.guild.id,
            battle_start_hour=int(start_hour),
            battle_end_hour=int(end_hour),
            battle_announce_channel_id=channel.id if channel else None,
        )
        ch_note = f"\n• 開始告知チャンネル: {channel.mention}" if channel else ""
        await interaction.response.send_message(
            f"✅ バトルタイムを **毎日 {start_hour:02d}:00 〜 {end_hour:02d}:00（日本時間）** に設定しました！{ch_note}\n"
            "開催中はバトル・ダンジョン報酬UP＆クールダウン半減、スカウト確率もアップします！",
            ephemeral=True,
        )

    @app_commands.command(name="raid_schedule", description="レイドボスの定日開催スケジュールを設定します（日本時間）")
    @app_commands.describe(
        weekday="開催曜日（毎日または月〜日）",
        hour="開催時刻（0〜23、例: 21）",
        tier="出現するレイドボス",
        channel="レイドボスが出現するチャンネル",
    )
    @app_commands.choices(weekday=WEEKDAY_CHOICES, tier=RAID_CHOICES)
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def raid_schedule(
        self,
        interaction: discord.Interaction,
        weekday: app_commands.Choice[int],
        hour: app_commands.Range[int, 0, 23],
        tier: app_commands.Choice[str],
        channel: discord.TextChannel,
    ) -> None:
        assert interaction.guild is not None
        self.store.update_pet_settings(
            interaction.guild.id,
            raid_weekday=int(weekday.value),
            raid_hour=int(hour),
            raid_tier=tier.value,
            raid_channel_id=channel.id,
        )
        await interaction.response.send_message(
            f"✅ レイド定日開催を設定しました！\n"
            f"• 開催日時: **{WEEKDAY_LABELS[weekday.value]} {hour:02d}:00（日本時間）**\n"
            f"• ボス: **{RAID_TIERS[tier.value]['name']}**\n"
            f"• 出現チャンネル: {channel.mention}",
            ephemeral=True,
        )

    @app_commands.command(name="reward_channel", description="最終進化（Lv.50）達成時の記念イラスト特典を送るチャンネルを設定します")
    @app_commands.describe(channel="最終進化の記念イラスト＆祝福を送るチャンネル")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def reward_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        assert interaction.guild is not None
        self.store.update_pet_settings(interaction.guild.id, reward_channel_id=channel.id)
        await interaction.response.send_message(
            f"✅ 最終進化（Lv.50）記念イラスト特典の送信先を {channel.mention} に設定しました！",
            ephemeral=True,
        )

    @app_commands.command(name="record", description="ペットの戦闘ステータスとバトル・ダンジョン・レイド戦績を表示します")
    @app_commands.describe(member="確認するメンバー（省略時は自分）")
    @app_commands.guild_only()
    async def record(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, actor = ctx
        target = member or actor
        if target.bot:
            await interaction.response.send_message("Botにペットはいません。", ephemeral=True)
            return
        pet = self.store.get(guild.id, target.id)
        if pet is None:
            await interaction.response.send_message(
                f"{target.display_name} さんはまだペットを飼っていません。", ephemeral=True
            )
            return

        equipped = self.store.get_equipped(guild.id, target.id)
        jkey, jxp = self.store.get_job(guild.id, target.id, species=pet.species)
        jlv = job_level_progress(jxp)[0]
        jinfo = get_job_info(jkey)
        stats = compute_combat_stats(
            pet,
            equipped,
            job_key=jkey,
            job_level=jlv,
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, target.id),
        )
        rec = self.store.get_record(guild.id, target.id)
        embed = discord.Embed(
            title=f"{pet.species_info['emoji']} {pet.name} の戦闘ステータス＆戦績",
            description=(
                f"{target.mention} の相棒　／　**Lv.{pet.level} {stats.stage_name}**\n"
                f"ジョブ: {jinfo['emoji']} **{jinfo['name']}**（ジョブLv.**{jlv}**）\n"
                f"装備スキル: {stats.equipped_skill_labels}"
            ),
            color=0xD4AF37,
        )
        embed.add_field(
            name="⚔️ 戦闘ステータス",
            value=(
                f"HP: **{stats.max_hp}**　／　攻撃: **{stats.atk}**\n"
                f"防御: **{stats.defense}**　／　素早さ: **{stats.spd}**\n"
                f"会心率: **{int(round(stats.crit_rate * 100))}%**\n"
                f"必殺技: {stats.skill_emoji} **{stats.skill_name}**\n"
                f"装備: **{stats.equip_label}**"
            ),
            inline=False,
        )
        embed.add_field(
            name="🏆 冒険・バトル戦績",
            value=(
                f"• バトル戦績: **{rec.battle_wins}勝 {rec.battle_losses}敗**\n"
                f"• ダンジョン制覇: **{rec.dungeon_clears}回**\n"
                f"• レイド討伐: **{rec.raid_clears}回**（累計 **{rec.raid_damage_total:,}** ダメージ）"
            ),
            inline=False,
        )
        await interaction.response.send_message(embed=embed)

    # ==========================================================================
    # RPGコマンドバトル（ソロ専用 ＆ 最大4人協力マルチ対応）
    # ==========================================================================
    async def _fetch_rpg_message(self, session: RpgBattleSession) -> discord.Message | None:
        if session.message_id is None:
            return None
        return await self._fetch_panel_message(session.channel_id, session.message_id)

    async def _grant_rpg_rewards(
        self,
        guild: discord.Guild,
        session: RpgBattleSession,
        fallback_channel: discord.abc.Messageable | None,
    ) -> str:
        boss = session.boss_info
        reward_xp = int(boss["reward_xp"])
        reward_food = int(boss["reward_food"])
        drop_pool = tuple(boss["drop_items"])  # type: ignore[arg-type]
        lines: list[str] = []

        for m in session.party:
            old_pet = self.store.get(guild.id, m.user_id)
            old_lv = old_pet.level if old_pet else 1
            updated_pet, old_lv, new_lv = self.store.apply_adventure_result(
                guild.id,
                m.user_id,
                xp_gain=reward_xp,
                food_gain=reward_food,
                dungeon_clear=1 if session.mode == "solo" else 0,
                raid_clear=1 if session.mode == "coop" else 0,
                raid_damage=m.total_damage if session.mode == "coop" else 0,
            )
            drop_key = drop_pool[hash((session.created_at, m.user_id)) % len(drop_pool)]
            self.store.add_item(guild.id, m.user_id, str(drop_key), 1)
            drop_info = ITEMS.get(str(drop_key))
            drop_name = f"{drop_info['emoji']} {drop_info['name']}" if drop_info else str(drop_key)
            jkey, _, j_old, j_new = self.store.add_job_xp(guild.id, m.user_id, 50, species=m.species)
            lines.append(
                f"• <@{m.user_id}>（**{m.pet_name}**）: 成長+{reward_xp} / エサ+{reward_food} / {drop_name}{_job_xp_note(jkey, 50, j_old, j_new)}（総ダメ {m.total_damage:,}）"
            )
            if updated_pet is not None:
                member = guild.get_member(m.user_id)
                if member is not None:
                    await self._maybe_celebrate_final_evolution(
                        guild, member, updated_pet, old_lv, updated_pet.level, fallback_channel=fallback_channel
                    )
        return "\n".join(lines)

    async def handle_rpg_coop_join(
        self,
        interaction: discord.Interaction,
        session: RpgBattleSession,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if session.phase != "lobby":
            await interaction.response.send_message("このバトルはすでに開始または終了しています。", ephemeral=True)
            return
        if session.get_member(member.id) is not None:
            await interaction.response.send_message("すでに参加しています！下のプルダウンから職業変更も可能です。", ephemeral=True)
            return
        if len(session.party) >= 4:
            await interaction.response.send_message("パーティは満員（4/4人）です。", ephemeral=True)
            return
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return

        equip = self.store.get_equipped(guild.id, member.id)
        jkey, jxp = self.store.get_job(guild.id, member.id, species=pet.species)
        pm = build_party_member(
            member.id, member.display_name, pet,
            equip_key=equip, job_key=jkey, job_level=job_level_progress(jxp)[0],
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, member.id),
        )
        session.party.append(pm)
        session.last_messages = (
            f"{pm.pet_name}（{pm.job_name} / Lv.{pm.level}）が パーティに くわわった！",
            f"現在 {len(session.party)}/4人 参加中！ リーダーの開始を待っています……",
        )
        await interaction.response.defer()
        png = await asyncio.to_thread(render_rpg_battle_png, session)
        embed = _rpg_battle_embed(session, filename="rpg_battle.png")
        await interaction.edit_original_response(
            embed=embed,
            attachments=[discord.File(io.BytesIO(png), filename="rpg_battle.png")],
            view=RpgCoopLobbyView(self, session),
        )

    async def handle_rpg_job_change(
        self,
        interaction: discord.Interaction,
        session: RpgBattleSession,
        job_key: str,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None or session.phase != "lobby":
            await interaction.response.send_message("現在は職業変更できません。", ephemeral=True)
            return
        guild, member = ctx
        existing = session.get_member(member.id)
        if existing is None:
            await interaction.response.send_message("先に「参加する」ボタンを押してください。", ephemeral=True)
            return
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            return
        equip = self.store.get_equipped(guild.id, member.id)
        rebuilt = build_party_member(
            member.id, member.display_name, pet,
            equip_key=equip, job_key=job_key,
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, member.id),
        )
        idx = session.party.index(existing)
        session.party[idx] = rebuilt
        session.last_messages = (
            f"{rebuilt.pet_name} は 職業を『{rebuilt.job_name}』に 変更した！",
            f"現在 {len(session.party)}/4人 参加中！ リーダーの開始を待っています……",
        )
        await interaction.response.defer()
        png = await asyncio.to_thread(render_rpg_battle_png, session)
        embed = _rpg_battle_embed(session, filename="rpg_battle.png")
        await interaction.edit_original_response(
            embed=embed,
            attachments=[discord.File(io.BytesIO(png), filename="rpg_battle.png")],
            view=RpgCoopLobbyView(self, session),
        )

    async def handle_rpg_coop_start(
        self,
        interaction: discord.Interaction,
        session: RpgBattleSession,
    ) -> None:
        if interaction.user.id != session.leader_id:
            await interaction.response.send_message("バトルを開始できるのはリーダーだけです。", ephemeral=True)
            return
        if session.phase != "lobby":
            await interaction.response.send_message("すでに開始されています。", ephemeral=True)
            return
        session.phase = "active"
        session.turn = 1
        intro = session.boss_info["intro"]
        session.last_messages = (str(intro[0]), str(intro[1]))  # type: ignore[index]
        await interaction.response.defer()
        png = await asyncio.to_thread(render_rpg_battle_png, session)
        embed = _rpg_battle_embed(session, filename="rpg_battle.png")
        await interaction.edit_original_response(
            embed=embed,
            attachments=[discord.File(io.BytesIO(png), filename="rpg_battle.png")],
            view=RpgBattleView(self, session),
        )

    async def submit_rpg_action(
        self,
        interaction: discord.Interaction,
        session: RpgBattleSession,
        user_id: int,
        kind: str,
        detail: str,
        *,
        selected_cmd: int,
    ) -> None:
        if session.phase != "active":
            if interaction.response.is_done():
                await interaction.followup.send("このバトルはすでに終了しています。", ephemeral=True)
            else:
                await interaction.response.send_message("このバトルはすでに終了しています。", ephemeral=True)
            return
        member = session.get_member(user_id)
        if member is None or not member.alive:
            if not interaction.response.is_done():
                await interaction.response.send_message("現在行動できません。", ephemeral=True)
            return
        member.pending_action = (kind, detail)
        session.selected_cmd = selected_cmd

        if session.mode == "solo" or session.all_alive_ready():
            await self.resolve_rpg_turn_and_update(interaction, session)
            return

        # マルチで他メンバーの入力待ち
        waiting = [m.pet_name for m in session.party if m.alive and m.pending_action is None]
        if interaction.response.is_done():
            await interaction.followup.send(f"✅ 行動を予約しました！（入力待ち: {', '.join(waiting)}）", ephemeral=True)
        else:
            await interaction.response.send_message(
                f"✅ 行動を予約しました！（入力待ち: {', '.join(waiting)}）",
                ephemeral=True,
            )
        msg = await self._fetch_rpg_message(session)
        if msg is not None:
            png = await asyncio.to_thread(render_rpg_battle_png, session)
            try:
                await msg.edit(
                    embed=_rpg_battle_embed(session, filename="rpg_battle.png"),
                    attachments=[discord.File(io.BytesIO(png), filename="rpg_battle.png")],
                    view=RpgBattleView(self, session),
                )
            except discord.HTTPException:
                pass

    async def resolve_rpg_turn_and_update(
        self,
        interaction: discord.Interaction,
        session: RpgBattleSession,
    ) -> None:
        if session.phase != "active":
            return
        is_from_ephemeral_menu = (
            interaction.message is not None
            and session.message_id is not None
            and interaction.message.id != session.message_id
        )
        if not interaction.response.is_done():
            await interaction.response.defer()

        outcome: TurnOutcome = session.resolve_turn()
        filename = "rpg_turn.gif"
        try:
            media_bytes = await asyncio.to_thread(render_rpg_turn_gif, session, outcome)
            if not media_bytes.startswith(b"GIF"):
                filename = "rpg_battle.png"
        except Exception:
            logger.exception("モーションGIFの生成に失敗したため静止画へフォールバックします")
            filename = "rpg_battle.png"
            media_bytes = await asyncio.to_thread(render_rpg_battle_png, session)

        view: discord.ui.View | None = RpgBattleView(self, session) if session.phase == "active" else None
        footer: str | None = None
        reward_text = ""
        if session.phase == "victory":
            self._active_rpg_battles.pop(session.channel_id, None)
            footer = "🎉 勝利！ 報酬を全員に配布しました！"
            if interaction.guild is not None:
                ch = interaction.channel if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)) else None
                reward_text = await self._grant_rpg_rewards(interaction.guild, session, ch)
        elif session.phase == "defeat":
            self._active_rpg_battles.pop(session.channel_id, None)
            footer = "💀 敗北… 育成や職業編成を見直して再挑戦しよう！"

        embed = _rpg_battle_embed(session, filename=filename, footer_note=footer)
        if outcome.log_lines:
            embed.add_field(name=f"📜 ターン {session.turn} ログ", value="\n".join(outcome.log_lines)[:1024], inline=False)
        if reward_text:
            embed.add_field(name="🎁 討伐報酬", value=reward_text[:1024], inline=False)

        msg = await self._fetch_rpg_message(session)
        if msg is not None:
            try:
                await msg.edit(
                    embed=embed,
                    attachments=[discord.File(io.BytesIO(media_bytes), filename=filename)],
                    view=view,
                )
            except discord.HTTPException:
                logger.warning("RPGバトル画面の更新に失敗しました", exc_info=True)
        elif not is_from_ephemeral_menu:
            try:
                await interaction.edit_original_response(
                    embed=embed,
                    attachments=[discord.File(io.BytesIO(media_bytes), filename=filename)],
                    view=view,
                )
            except discord.HTTPException:
                logger.warning("RPGバトル画面の更新に失敗しました", exc_info=True)

        if is_from_ephemeral_menu:
            try:
                await interaction.edit_original_response(content="✅ コマンドを実行しました！", view=None)
            except discord.HTTPException:
                pass

    async def handle_rpg_flee(
        self,
        interaction: discord.Interaction,
        session: RpgBattleSession,
    ) -> None:
        session.phase = "fled"
        session.selected_cmd = 4
        session.last_messages = ("パーティは すばやく にげだした！", "また 体制を整えて 挑戦しよう！")
        self._active_rpg_battles.pop(session.channel_id, None)
        await interaction.response.defer()
        png = await asyncio.to_thread(render_rpg_battle_png, session)
        embed = _rpg_battle_embed(session, filename="rpg_battle.png", footer_note="🏃 バトルから撤退しました")
        await interaction.edit_original_response(
            embed=embed,
            attachments=[discord.File(io.BytesIO(png), filename="rpg_battle.png")],
            view=None,
        )

    @app_commands.command(name="rpg_solo", description="ソロ専用のRPGコマンドバトルに挑戦します")
    @app_commands.describe(boss="挑戦するボス（省略時はソロ試練）", job="職業（省略時は種族の標準職）")
    @app_commands.choices(boss=RPG_SOLO_BOSS_CHOICES, job=RPG_JOB_CHOICES)
    @app_commands.guild_only()
    async def rpg_solo(
        self,
        interaction: discord.Interaction,
        boss: app_commands.Choice[str] | None = None,
        job: app_commands.Choice[str] | None = None,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return

        ch_id = interaction.channel_id or 0
        existing = self._active_rpg_battles.get(ch_id)
        if existing is not None and existing.phase in ("lobby", "active") and (time.time() - existing.created_at) < 1200:
            await interaction.response.send_message("このチャンネルでは別のRPGバトルが進行中です。", ephemeral=True)
            return

        boss_key = boss.value if boss else "solo_trial"
        boss_info = RPG_BOSSES[boss_key]
        equip = self.store.get_equipped(guild.id, member.id)
        saved_jkey, saved_jxp = self.store.get_job(guild.id, member.id, species=pet.species)
        pm = build_party_member(
            member.id, member.display_name, pet,
            equip_key=equip,
            job_key=job.value if job else saved_jkey,
            job_level=job_level_progress(saved_jxp)[0],
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, member.id),
        )
        intro = boss_info["intro"]
        session = RpgBattleSession(
            guild_id=guild.id,
            channel_id=ch_id,
            leader_id=member.id,
            mode="solo",
            boss_key=boss_key,
            boss_hp=int(boss_info["max_hp"]),
            boss_max_hp=int(boss_info["max_hp"]),
            party=[pm],
            phase="active",
            turn=1,
            last_messages=(str(intro[0]), str(intro[1])),  # type: ignore[index]
        )
        self._active_rpg_battles[ch_id] = session
        await interaction.response.defer()
        try:
            png = await asyncio.to_thread(render_rpg_battle_png, session)
            embed = _rpg_battle_embed(session, filename="rpg_battle.png")
            sent = await interaction.followup.send(
                embed=embed,
                file=discord.File(io.BytesIO(png), filename="rpg_battle.png"),
                view=RpgBattleView(self, session),
                wait=True,
            )
            session.message_id = sent.id
        except Exception as e:
            self._active_rpg_battles.pop(ch_id, None)
            logger.exception("ソロRPGバトルの起動に失敗しました")
            await interaction.followup.send(f"⚠️ ソロRPGバトルの起動に失敗しました: `{type(e).__name__}: {e}`", ephemeral=True)

    @app_commands.command(name="rpg_coop", description="最大4人で協力するRPGコマンドバトルを募集します")
    @app_commands.describe(boss="挑戦するボス（省略時はラスボス）", job="自分の職業（省略時は種族の標準職）")
    @app_commands.choices(boss=RPG_COOP_BOSS_CHOICES, job=RPG_JOB_CHOICES)
    @app_commands.guild_only()
    async def rpg_coop(
        self,
        interaction: discord.Interaction,
        boss: app_commands.Choice[str] | None = None,
        job: app_commands.Choice[str] | None = None,
    ) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message("先に `/pet menu` でペットを迎えてください。", ephemeral=True)
            return

        ch_id = interaction.channel_id or 0
        existing = self._active_rpg_battles.get(ch_id)
        if existing is not None and existing.phase in ("lobby", "active") and (time.time() - existing.created_at) < 1200:
            await interaction.response.send_message("このチャンネルでは別のRPGバトルが進行中です。", ephemeral=True)
            return

        boss_key = boss.value if boss else "coop_final"
        boss_info = RPG_BOSSES[boss_key]
        equip = self.store.get_equipped(guild.id, member.id)
        saved_jkey, saved_jxp = self.store.get_job(guild.id, member.id, species=pet.species)
        pm = build_party_member(
            member.id, member.display_name, pet,
            equip_key=equip,
            job_key=job.value if job else saved_jkey,
            job_level=job_level_progress(saved_jxp)[0],
            equipped_skills=self.store.get_equipped_skill_levels(guild.id, member.id),
        )
        session = RpgBattleSession(
            guild_id=guild.id,
            channel_id=ch_id,
            leader_id=member.id,
            mode="coop",
            boss_key=boss_key,
            boss_hp=int(boss_info["max_hp"]),
            boss_max_hp=int(boss_info["max_hp"]),
            party=[pm],
            phase="lobby",
            turn=0,
            last_messages=(
                f"{boss_info['name']} 討伐パーティ募集中！（現在 1/4人）",
                "「参加する」ボタンで仲間に加わろう！",
            ),
        )
        self._active_rpg_battles[ch_id] = session
        await interaction.response.defer()
        try:
            png = await asyncio.to_thread(render_rpg_battle_png, session)
            embed = _rpg_battle_embed(session, filename="rpg_battle.png")
            sent = await interaction.followup.send(
                embed=embed,
                file=discord.File(io.BytesIO(png), filename="rpg_battle.png"),
                view=RpgCoopLobbyView(self, session),
                wait=True,
            )
            session.message_id = sent.id
        except Exception as e:
            self._active_rpg_battles.pop(ch_id, None)
            logger.exception("協力マルチRPGバトルの起動に失敗しました")
            await interaction.followup.send(f"⚠️ 協力マルチRPGバトルの起動に失敗しました: `{type(e).__name__}: {e}`", ephemeral=True)

    @tasks.loop(seconds=60)
    async def event_schedule_loop(self) -> None:
        now = datetime.now(JST)
        date_key = now.strftime("%Y-%m-%d-%H")
        for guild_id, settings in self.store.list_pet_settings():
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue

            # バトルタイム開始告知
            if (
                settings.battle_start_hour is not None
                and settings.battle_end_hour is not None
                and settings.battle_announce_channel_id is not None
                and now.hour == settings.battle_start_hour
                and now.minute == 0
                and self._last_battle_announce.get(guild_id) != date_key
            ):
                ch = guild.get_channel(int(settings.battle_announce_channel_id))
                if isinstance(ch, discord.TextChannel):
                    self._last_battle_announce[guild_id] = date_key
                    try:
                        await ch.send(
                            f"🔥 **りすモン バトルタイム開始！**（{settings.battle_start_hour:02d}:00〜{settings.battle_end_hour:02d}:00）\n"
                            "開催中は `/pet battle`・`/pet dungeon` の報酬UP＆クールダウン半減、`/pet scout` の特別遭遇率もアップ中！"
                        )
                    except discord.HTTPException:
                        pass

            # 定日開催レイドボス自動出現
            if (
                settings.raid_weekday is not None
                and settings.raid_hour is not None
                and settings.raid_tier in RAID_TIERS
                and settings.raid_channel_id is not None
                and (settings.raid_weekday == -1 or now.weekday() == settings.raid_weekday)
                and now.hour == settings.raid_hour
                and now.minute == 0
                and self._last_raid_spawn.get(guild_id) != date_key
            ):
                ch = guild.get_channel(int(settings.raid_channel_id))
                if isinstance(ch, discord.TextChannel):
                    self._last_raid_spawn[guild_id] = date_key
                    try:
                        await self._spawn_raid_in_channel(
                            guild,
                            ch,
                            str(settings.raid_tier),
                            announce_text="🚨 **定時レイドボスが出現しました！** みんなで協力して討伐しよう！",
                        )
                    except discord.HTTPException:
                        pass

    @event_schedule_loop.before_loop
    async def before_event_schedule_loop(self) -> None:
        await self.bot.wait_until_ready()

    def _voice_user_ids(self, guild: discord.Guild) -> set[int]:
        user_ids: set[int] = set()
        channels = [*guild.voice_channels, *guild.stage_channels]
        for channel in channels:
            for user_id, state in channel.voice_states.items():
                member = guild.get_member(user_id)
                if member is not None and member.bot:
                    continue
                if state.channel is None:
                    continue
                user_ids.add(user_id)
        return user_ids

    @tasks.loop(seconds=60)
    async def vc_food_loop(self) -> None:
        try:
            now = time.time()
            elapsed = max(0.0, now - self._vc_tick)
            self._vc_tick = now
            if elapsed <= 0:
                return
            for guild in self.bot.guilds:
                for user_id in self._voice_user_ids(guild):
                    before = self.store.get(guild.id, user_id)
                    pet = self.store.add_vc_seconds(guild.id, user_id, elapsed)
                    if pet is None or before is None or pet.food <= before.food:
                        continue
                    member = guild.get_member(user_id)
                    if member is None:
                        try:
                            member = await guild.fetch_member(user_id)
                        except discord.HTTPException:
                            continue
                    await self.refresh_owner_panel(guild, member, pet)
        except Exception:
            logger.exception("VCのエサ加算に失敗しました")

    @vc_food_loop.before_loop
    async def before_vc_food_loop(self) -> None:
        await self.bot.wait_until_ready()
        self._vc_tick = time.time()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._restored:
            return
        self._restored = True
        await self.restore_panels()

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot:
            return
        if before.channel is None and after.channel is not None:
            self.store.add_vc_seconds(member.guild.id, member.id, 0)


class PetPartyCog(commands.Cog):
    """6匹パーティ管理（/pet_party）と2on2タッグバトル（/pet_tag_battle）用トップレベルコマンド。"""

    def __init__(self, bot: commands.Bot, pet_cog: PetCog) -> None:
        self.bot = bot
        self.pet_cog = pet_cog

    @app_commands.command(name="pet_party", description="所持ペット（最大6匹）の確認・育成対象の切替・属性変更を行います")
    @app_commands.guild_only()
    async def pet_party(self, interaction: discord.Interaction) -> None:
        ctx = self.pet_cog._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        embed = build_party_embed(self.pet_cog, guild.id, member.id, member.display_name)
        view = PetPartyView(self.pet_cog, guild.id, member.id, member.display_name)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="pet_tag_battle", description="2on2 タッグバトル（チームA 2人 vs チームB 2人）を募集します")
    @app_commands.guild_only()
    async def pet_tag_battle(self, interaction: discord.Interaction) -> None:
        ctx = self.pet_cog._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if not self.pet_cog.store.get_party(guild.id, member.id):
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください。", ephemeral=True)
            return
        lobby = TagBattleLobbyView(self.pet_cog, guild, member)
        await interaction.response.send_message(embed=lobby.build_embed(), view=lobby)
        lobby.message = await interaction.original_response()


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(
        PetActionButton,
        PetPickButton,
        PetOpenButton,
        PetAdoptButton,
        PetMenuButton,
    )
    pet_cog = PetCog(bot)
    await bot.add_cog(pet_cog)
    await bot.add_cog(PetPartyCog(bot, pet_cog))
