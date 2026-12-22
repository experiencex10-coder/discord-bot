"""ペット飼育。公開の選択パネルと、本人専用のお世話パネル。"""

from __future__ import annotations

import io
import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.pet_image import render_pet_image, render_species_board
from utils.pets import (
    ACTION_LABELS,
    FOOD_MAX,
    NAME_MAX,
    SPECIES,
    Pet,
    PetStore,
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


def _fmt_stat(label: str, value: float) -> str:
    shown = int(round(value))
    return f"{label} `{stat_bar(value)}` **{shown}**"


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
            f"エサ: **{pet.food}** / {FOOD_MAX}　VCにいると増えます"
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
    embed.set_image(url="attachment://pet.png")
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
    embed.set_image(url="attachment://pet.png")
    embed.set_footer(text="愛着度は、愛でると上がります")
    return embed


def pet_file(pet: Pet) -> discord.File:
    species = pet.species if pet.species in SPECIES else "dog"
    image = render_pet_image(species, pet.level)
    return discord.File(io.BytesIO(image), filename="pet.png")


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
    for action in ("feed", "play", "rename", "release", "status"):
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


class PetCog(commands.GroupCog, group_name="pet", group_description="ペットの飼育"):
    """ペットの迎え入れとお世話。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = PetStore()
        self._vc_tick = time.time()
        self._restored = False
        self.vc_food_loop.start()

    async def cog_unload(self) -> None:
        self.vc_food_loop.cancel()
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

    @app_commands.command(name="clean", description="ペットのお手入れをします")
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

    @tasks.loop(seconds=60)
    async def vc_food_loop(self) -> None:
        now = time.time()
        elapsed = max(0.0, now - self._vc_tick)
        self._vc_tick = now
        if elapsed <= 0:
            return
        for guild in self.bot.guilds:
            seen: set[int] = set()
            channels = list(guild.voice_channels) + list(guild.stage_channels)
            for channel in channels:
                for member in channel.members:
                    if member.bot or member.id in seen:
                        continue
                    seen.add(member.id)
                    self.store.add_vc_seconds(guild.id, member.id, elapsed)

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
