"""ペット飼育。ボタンで迎え、お世話する。"""

from __future__ import annotations

import io
import re
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.pet_image import render_pet_image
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
    stage = growth_stage(level)
    embed = discord.Embed(
        title=f"{info['emoji']} {pet.name}",
        description=(
            f"{owner.mention} の{info['name']}　／　{stage}\n"
            f"*{info['flavor']}*\n"
            f"ようす: **{mood_text(pet)}**\n"
            f"エサ: **{pet.food}** / {FOOD_MAX}　VCにいると増えます"
        ),
        color=0xD4AF37,
    )
    if need:
        xp_line = f"Lv.**{level}**　餌 `{stat_bar(into / need * 100)}` **{into}/{need}**"
    else:
        xp_line = f"Lv.**{level}**　最大レベル"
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
    embed.set_footer(text="時間とともに、おなかや元気は少しずつ減ります")
    return embed


def pet_status_embed(owner: discord.abc.User, pet: Pet) -> discord.Embed:
    info = pet.species_info
    level, into, need = level_progress(pet.xp)
    stage = growth_stage(level)
    affection = int(round(pet.happiness))
    if need:
        level_line = f"**Lv.{level}**　次まで餌 **{into}/{need}**"
    else:
        level_line = f"**Lv.{level}**　最大レベル"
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
        value=f"**{stage}** の{info['name']}",
        inline=False,
    )
    embed.set_image(url="attachment://pet.png")
    embed.set_footer(text="愛着度は、愛でると上がります")
    return embed


def pet_file(pet: Pet) -> discord.File:
    species = pet.species if pet.species in SPECIES else "dog"
    image = render_pet_image(species, pet.level)
    return discord.File(io.BytesIO(image), filename="pet.png")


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
        await cog.open_adopt_modal(interaction, self.owner_id, self.species)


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
        await cog.show_species_buttons(interaction, self.owner_id)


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


def pet_adopt_view(owner_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(PetMenuButton(owner_id))
    return view


def pet_species_view(owner_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for species in SPECIES:
        view.add_item(PetAdoptButton(species, owner_id))
    return view


class PetReleaseView(discord.ui.View):
    def __init__(
        self,
        cog: PetCog,
        owner_id: int,
        panel_message: discord.Message | None = None,
    ) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.owner_id = owner_id
        self.panel_message = panel_message

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたの確認ではありません。", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="お別れする", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.finish_release(interaction, confirmed=True, panel_message=self.panel_message)
        self.stop()

    @discord.ui.button(label="やめる", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.finish_release(interaction, confirmed=False, panel_message=self.panel_message)
        self.stop()


class PetCog(commands.GroupCog, group_name="pet", group_description="ペットの飼育"):
    """ペットの迎え入れとお世話。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = PetStore()
        self._vc_tick = time.time()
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

    async def _send_private_log(self, interaction: discord.Interaction, log: str) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(log, ephemeral=True)
            return
        await interaction.response.send_message(log, ephemeral=True)

    async def _send_pet(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        pet: Pet,
        content: str | None = None,
        *,
        edit: bool = False,
        status: bool = False,
        log: str | None = None,
    ) -> None:
        embed = pet_status_embed(member, pet) if status else pet_embed(member, pet)
        view = pet_action_view(member.id) if member.id == interaction.user.id else None
        file = pet_file(pet)
        if edit:
            await interaction.response.edit_message(
                content=content,
                embed=embed,
                view=view,
                attachments=[file],
            )
        else:
            await interaction.response.send_message(
                content=content,
                embed=embed,
                view=view,
                file=file,
            )
        if log:
            await self._send_private_log(interaction, log)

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
            await self._send_pet(interaction, member, pet, edit=True, status=True)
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
                view=PetReleaseView(self, member.id, interaction.message),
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
        await self._send_pet(
            interaction,
            member,
            result.pet,
            "ボタンでお世話できます。",
            edit=from_button,
            log=result.message,
        )

    async def show_species_buttons(self, interaction: discord.Interaction, owner_id: int) -> None:
        if interaction.user.id != owner_id:
            await interaction.response.send_message("自分用のボタンです。", ephemeral=True)
            return
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if self.store.get(interaction.guild.id, owner_id) is not None:
            await interaction.response.send_message("すでにペットがいます。", ephemeral=True)
            return
        await interaction.response.send_message(
            "迎えるペットを選んでください。最初は赤ちゃんです。",
            view=pet_species_view(owner_id),
        )

    async def open_adopt_modal(self, interaction: discord.Interaction, owner_id: int, species: str) -> None:
        if interaction.user.id != owner_id:
            await interaction.response.send_message("自分用のボタンです。", ephemeral=True)
            return
        await interaction.response.send_modal(PetNameModal(self, species))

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
        await self._send_pet(
            interaction,
            member,
            pet,
            "ボタンでお世話できます。",
            edit=interaction.message is not None,
            log=f"{info['emoji']} **{pet.name}**（{info['name']}の赤ちゃん）を迎えました。エサは5個あります。",
        )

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
        await self._send_pet(
            interaction,
            member,
            pet,
            "ボタンでお世話できます。",
            edit=interaction.message is not None,
            log=f"名前を **{pet.name}** に決めました。",
        )

    async def finish_release(
        self,
        interaction: discord.Interaction,
        *,
        confirmed: bool,
        panel_message: discord.Message | None = None,
    ) -> None:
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
        await interaction.response.edit_message(
            content=f"{info['emoji']} **{pet.name}** とお別れしました。また会いたくなったら、迎え直せます。",
            view=None,
        )
        if panel_message is not None:
            try:
                await panel_message.edit(
                    content="ペットを迎えるか、種類のボタンから選んでください。",
                    embed=None,
                    view=pet_species_view(member.id),
                    attachments=[],
                )
            except discord.HTTPException:
                pass

    @app_commands.command(name="menu", description="ペットのボタンメニューを開きます")
    @app_commands.guild_only()
    async def menu(self, interaction: discord.Interaction) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.get(guild.id, member.id)
        if pet is None:
            await interaction.response.send_message(
                "ペットを迎えるか、種類のボタンから選んでください。",
                view=pet_species_view(member.id),
            )
            return
        await self._send_pet(interaction, member, pet, "ボタンでお世話できます。")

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
                await interaction.response.send_message(
                    "まだペットがいません。ボタンから迎えてください。",
                    view=pet_species_view(interaction.user.id),
                )
            else:
                await interaction.response.send_message(
                    f"{target.display_name} さんは、まだペットを飼っていません。",
                    ephemeral=True,
                )
            return
        await self._send_pet(
            interaction,
            target,
            pet,
            status=True,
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
                "まだペットがいません。ボタンから迎えてください。",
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
    bot.add_dynamic_items(PetActionButton, PetAdoptButton, PetMenuButton)
    await bot.add_cog(PetCog(bot))
