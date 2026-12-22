"""ペット飼育。公開の選択パネルと、本人専用のお世話パネル。"""

from __future__ import annotations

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
    RaidSession,
    compute_combat_stats,
    hp_bar,
    is_battle_time,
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
from utils.pets import (
    ACTION_LABELS,
    FOOD_MAX,
    NAME_MAX,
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

logger = logging.getLogger("discord_bot")

SPECIES_CHOICES = [
    app_commands.Choice(name=f"{info['emoji']} {info['name']}", value=key)
    for key, info in SPECIES.items()
]

DUNGEON_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（推奨 Lv.{info['rec_level']}〜）", value=key)
    for key, info in DUNGEONS.items()
]

RAID_CHOICES = [
    app_commands.Choice(name=f"{info['name']}（HP {info['max_hp']:,}）", value=key)
    for key, info in RAID_TIERS.items()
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
DUNGEON_COOLDOWN_SEC = 10 * 60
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


def pet_embed(owner: discord.abc.User, pet: Pet) -> discord.Embed:
    info = pet.species_info
    level, into, need = level_progress(pet.xp)
    stage = growth_stage(level, pet.species)
    embed = discord.Embed(
        title=f"{info['emoji']} {pet.name}",
        description=(
            f"{owner.mention} の{info['name']}　／　**{stage}**\n"
            f"*{info['flavor']}*\n"
            f"ようす: **{mood_text(pet)}**\n"
            f"{_food_line(pet)}"
        ),
        color=0xD4AF37,
    )
    if need:
        xp_line = f"Lv.**{level}**　**{stage}**　次まで `{stat_bar(into / need * 100)}` **{into}/{need}**"
    else:
        xp_line = f"Lv.**{level}**　**{stage}**　最大レベル"
    embed.add_field(name="成長", value=xp_line, inline=False)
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
    embed.set_image(url="attachment://pet.gif")
    embed.set_footer(text="このパネルは本人だけが見られます。時間とともに、おなかや元気は少しずつ減ります")
    return embed


def pet_status_embed(owner: discord.abc.User, pet: Pet) -> discord.Embed:
    info = pet.species_info
    level, into, need = level_progress(pet.xp)
    stage = growth_stage(level, pet.species)
    affection = int(round(pet.happiness))
    if need:
        level_line = f"**Lv.{level}**　**{stage}**　次まで **{into}/{need}**"
    else:
        level_line = f"**Lv.{level}**　**{stage}**　最大レベル"
    embed = discord.Embed(
        title=f"{info['emoji']} {pet.name} の様子",
        description=f"{owner.mention} の{info['name']}",
        color=0xD4AF37,
    )
    embed.add_field(name="レベル", value=level_line, inline=False)
    embed.add_field(
        name="愛着度",
        value=f"`{stat_bar(pet.happiness)}` **{affection}** / 100",
        inline=False,
    )
    embed.add_field(
        name="現在の姿",
        value=f"**Lv.{level} {stage}**",
        inline=False,
    )
    embed.set_image(url="attachment://pet.gif")
    embed.set_footer(text="愛着度は、愛でると上がります")
    return embed


def pet_file(pet: Pet) -> discord.File:
    species = pet.species if (pet.species in SPECIES or pet.species in SPECIAL_SPECIES) else "dog"
    gif_bytes = render_pet_gif(species, pet.level)
    return discord.File(io.BytesIO(gif_bytes), filename="pet.gif")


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
    embed.set_footer(text="通常攻撃: 8秒 / 必殺技: 25秒 / 応援: 20秒 クールダウン")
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

    @discord.ui.button(label="バトルを受ける", emoji="⚔️", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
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

    async def on_timeout(self) -> None:
        if not self.session.finished:
            await self.cog.finalize_raid(self, victory=False)


class ScoutAcceptView(discord.ui.View):
    """スカウトで出会った特別りすモンを仲間に迎えるビュー。"""

    def __init__(self, cog: PetCog, user_id: int, species: str) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.user_id = user_id
        self.species = species

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "このスカウトは発見した本人だけが操作できます。", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="スカウトして仲間にする", emoji="🤝", style=discord.ButtonStyle.success)
    async def recruit(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert interaction.guild is not None
        updated = self.cog.store.set_species(interaction.guild.id, self.user_id, self.species)
        self.stop()
        if updated is None:
            await interaction.response.edit_message(
                content="⚠️ スカウトに失敗しました。", view=None
            )
            return
        info = SPECIAL_SPECIES[self.species]
        await interaction.response.edit_message(
            content=(
                f"🎉 {info['emoji']} **{info['name']}** をスカウトしました！\n"
                f"相棒 **{updated.name}**（Lv.{updated.level}）が新たな姿になりました！"
            ),
            embed=None,
            view=None,
        )

    @discord.ui.button(label="今回は見送る", style=discord.ButtonStyle.secondary)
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
            tag = "【装備中】" if key == equipped else ("【装備】" if info["kind"] == "equip" else "【使用】")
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

        embed = pet_status_embed(member, pet) if status else pet_embed(member, pet)
        view = pet_action_view(member.id)
        panel_content = content if content is not None else "ボタンでお世話できます。"

        if message is not None:
            try:
                await message.edit(
                    content=panel_content,
                    embed=embed,
                    view=view,
                    attachments=[pet_file(pet)],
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
                file=pet_file(pet),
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
        if from_button:
            self._remember_private_panel(interaction, member)
            await interaction.response.defer()
        else:
            await interaction.response.defer(ephemeral=True)
        await self.refresh_owner_panel(guild, member, result.pet, content=result.message)
        if interaction.response.is_done() and not from_button:
            await interaction.followup.send(result.message, ephemeral=True)
        elif from_button:
            await interaction.followup.send(result.message, ephemeral=True)

    async def finish_adopt(self, interaction: discord.Interaction, species: str, name: str) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if self.store.get(guild.id, member.id) is not None:
            await interaction.response.send_message("すでにペットがいます。", ephemeral=True)
            return
        pet = self.store.adopt(guild.id, member.id, name, species)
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
            content=f"{info['emoji']} **{pet.name}**（Lv.1 {growth_stage(1, pet.species)}）を迎えました。エサは5個あります。",
            hint=interaction.channel if isinstance(interaction.channel, (discord.TextChannel, discord.Thread)) else None,
        )
        notice = (
            f"{info['emoji']} **{pet.name}** を迎えました。\n"
            + (self._panel_notice(opened[0], opened[1]) if opened else "パネルを用意できませんでした。")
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
        await interaction.response.send_message(
            embed=pet_status_embed(target, pet),
            file=pet_file(pet),
        )

    @app_commands.command(name="adopt", description="ペットを迎えます")
    @app_commands.describe(species="迎えるペットの種類", name="ペットの名前（16文字まで）")
    @app_commands.choices(species=SPECIES_CHOICES)
    @app_commands.guild_only()
    async def adopt(
        self,
        interaction: discord.Interaction,
        species: app_commands.Choice[str],
        name: str,
    ) -> None:
        await self.finish_adopt(interaction, species.value, name)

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
        """最終進化（Lv.50 / Stage 3）到達時に記念イラストカードを自動生成・贈呈する。"""
        if pet is None or evolution_stage(new_lv) != 3 or evolution_stage(old_lv) >= 3:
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
        bt = is_battle_time(self.store.get_pet_settings(guild.id))
        result = simulate_pvp_battle(pet_a, pet_b, equip_a=eq_a, equip_b=eq_b)
        winner_member = challenger if result.winner_id == challenger.id else opponent
        loser_member = opponent if result.winner_id == challenger.id else challenger
        winner_pet = pet_a if result.winner_id == challenger.id else pet_b

        w_food, w_xp = (3, 3) if bt else (2, 2)
        l_food, l_xp = (2, 2) if bt else (1, 1)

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

        bt_tag = " 🔥【バトルタイム報酬UP中】" if bt else ""
        embed = discord.Embed(
            title=f"⚔️ ペットバトル決着！（{result.turns}ターン）{bt_tag}",
            description=(
                f"🏆 勝者: **{winner_member.display_name}** の "
                f"{winner_pet.species_info['emoji']} **{winner_pet.name}**！\n"
                f"• 勝利報酬: エサ+{w_food} / 成長+{w_xp}{_level_up_note(w_updated, w_old, w_new)}\n"
                f"• 参加報酬（{loser_member.display_name}）: エサ+{l_food} / 成長+{l_xp}"
                f"{_level_up_note(l_updated, l_old, l_new)}"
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

        sa = compute_combat_stats(pet_a, self.store.get_equipped(guild.id, challenger.id))
        sb = compute_combat_stats(pet_b, self.store.get_equipped(guild.id, opponent.id))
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

        equipped = self.store.get_equipped(guild.id, member.id)
        res = simulate_dungeon(pet, difficulty.value, equipped_key=equipped, battle_time=bt)
        updated, old_lv, new_lv = self.store.apply_adventure_result(
            guild.id,
            member.id,
            xp_gain=res.xp_gain,
            food_gain=res.food_gain,
            energy_cost=14,
            hunger_cost=10,
            dungeon_clear=1 if res.cleared else 0,
        )
        drop_labels: list[str] = []
        for item_key, qty in res.dropped_items:
            self.store.add_item(guild.id, member.id, item_key, qty)
            info = ITEMS.get(item_key)
            if info:
                drop_labels.append(f"{info['emoji']} **{info['name']}** ×{qty}")

        bt_tag = " 🔥【バトルタイム】" if bt else ""
        if res.cleared:
            title = f"🏆 ダンジョン制覇！ {res.dungeon_name}{bt_tag}"
            color = 0x2ECC71
            summary = (
                f"{pet.species_info['emoji']} **{pet.name}** はボス **{res.boss_name}** を撃破しました！\n"
                f"🎁 報酬: エサ **+{res.food_gain}** / 成長 **+{res.xp_gain}**"
                f"{_level_up_note(updated, old_lv, new_lv)}"
            )
        else:
            title = f"💨 ダンジョン撤退… {res.dungeon_name}"
            color = 0xE67E22
            reward_part = (
                f"🎁 参加報酬: エサ **+{res.food_gain}** / 成長 **+{res.xp_gain}**"
                f"{_level_up_note(updated, old_lv, new_lv)}"
                if (res.xp_gain or res.food_gain)
                else "次回はレベルや装備を整えて再挑戦しよう！"
            )
            summary = (
                f"{pet.species_info['emoji']} **{pet.name}** は "
                f"{res.waves_cleared}/{res.total_waves} 層まで到達しました。\n{reward_part}"
            )

        embed = discord.Embed(title=title, description=summary, color=color)
        if drop_labels:
            embed.add_field(
                name="🎒 獲得アイテム（`/pet bag` で確認・装備）",
                value=" / ".join(drop_labels),
                inline=False,
            )
        embed.add_field(
            name=f"{pet.name} の残HP",
            value=f"`{hp_bar(res.remaining_hp, res.max_hp, 12)}` {res.remaining_hp}/{res.max_hp}",
            inline=False,
        )
        embed.add_field(name="探索ログ", value="\n".join(res.logs), inline=False)
        await interaction.response.send_message(embed=embed)
        fallback = interaction.channel if isinstance(interaction.channel, discord.abc.Messageable) else None
        await self._maybe_celebrate_final_evolution(guild, member, updated, old_lv, new_lv, fallback)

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
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message(
                "まだペットがいません。先にペットを迎えて参加してください！",
                ephemeral=True,
            )
            return

        equipped = self.store.get_equipped(guild.id, member.id)
        ok, msg = view.session.perform_action(pet, action, equipped_key=equipped)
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
            embed = discord.Embed(
                title=f"🤝 スカウト遭遇！ {info['emoji']} {info['name']}",
                description=res.message,
                color=0xD4AF37,
            )
            await interaction.response.send_message(
                embed=embed,
                view=ScoutAcceptView(self, member.id, res.found_species),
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
        eq_lines, use_lines, mat_lines = [], [], []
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
            else:
                mat_lines.append(line)

        embed.add_field(name="🛡️ 限定装備", value="\n".join(eq_lines) or "なし", inline=False)
        embed.add_field(name="🍖 育成アイテム", value="\n".join(use_lines) or "なし", inline=False)
        embed.add_field(name="💠 素材", value="\n".join(mat_lines) or "なし", inline=False)

        if eq_lines or use_lines:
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
        stats = compute_combat_stats(pet, equipped)
        rec = self.store.get_record(guild.id, target.id)
        embed = discord.Embed(
            title=f"{pet.species_info['emoji']} {pet.name} の戦闘ステータス＆戦績",
            description=f"{target.mention} の相棒　／　**Lv.{pet.level} {stats.stage_name}**",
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


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(
        PetActionButton,
        PetPickButton,
        PetOpenButton,
        PetAdoptButton,
        PetMenuButton,
    )
    await bot.add_cog(PetCog(bot))
