"""ペット飼育。迎える、様子を見る、ごはん、あそぶ、やすむ、お手入れ。"""

from __future__ import annotations

import re

import discord
from discord import app_commands
from discord.ext import commands

from utils.pets import (
    ACTION_LABELS,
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
            f"ようす: **{mood_text(pet)}**"
        ),
        color=0xD4AF37,
    )
    if need:
        xp_line = f"Lv.**{level}**　`{stat_bar(into / need * 100)}` {into}/{need}"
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
    embed.set_footer(text="時間とともに、おなかや元気は少しずつ減ります")
    return embed


class PetActionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"pet:act:(?P<action>feed|play|rest|clean):(?P<owner_id>[0-9]+)",
):
    STYLES = {
        "feed": discord.ButtonStyle.success,
        "play": discord.ButtonStyle.primary,
        "rest": discord.ButtonStyle.secondary,
        "clean": discord.ButtonStyle.secondary,
    }

    def __init__(self, action: str, owner_id: int) -> None:
        self.action = action
        self.owner_id = owner_id
        super().__init__(
            discord.ui.Button(
                label=ACTION_LABELS[action],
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
        await cog.handle_action(interaction, self.owner_id, self.action, from_button=True)


def pet_action_view(owner_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for action in ("feed", "play", "rest", "clean"):
        view.add_item(PetActionButton(action, owner_id))
    return view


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

    @discord.ui.button(label="手放す", style=discord.ButtonStyle.danger)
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

    async def cog_unload(self) -> None:
        self.store.close()

    def _require_guild_member(
        self, interaction: discord.Interaction
    ) -> tuple[discord.Guild, discord.Member] | None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return None
        return interaction.guild, interaction.user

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

        embed = pet_embed(member, result.pet)
        view = pet_action_view(member.id)
        if from_button:
            await interaction.response.edit_message(
                content=result.message,
                embed=embed,
                view=view,
            )
        else:
            await interaction.response.send_message(
                result.message,
                embed=embed,
                view=view,
            )

    async def finish_release(self, interaction: discord.Interaction, *, confirmed: bool) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if not confirmed:
            await interaction.response.edit_message(content="手放すのをやめました。", view=None)
            return
        pet = self.store.release(guild.id, member.id)
        if pet is None:
            await interaction.response.edit_message(content="手放すペットがいません。", view=None)
            return
        info = pet.species_info
        await interaction.response.edit_message(
            content=f"{info['emoji']} **{pet.name}** を見送りました。また会いたくなったら、迎え直せます。",
            view=None,
        )

    @app_commands.command(name="status", description="ペットの様子を表示します")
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
                text = "まだペットがいません。`/pet adopt` で迎えてください。"
            else:
                text = f"{target.display_name} さんは、まだペットを飼っていません。"
            await interaction.response.send_message(text, ephemeral=True)
            return
        view = pet_action_view(target.id) if target.id == interaction.user.id else None
        await interaction.response.send_message(embed=pet_embed(target, pet), view=view)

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
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        if self.store.get(guild.id, member.id) is not None:
            await interaction.response.send_message(
                "すでにペットがいます。別の子を迎えるときは、先に `/pet release` で見送ってください。",
                ephemeral=True,
            )
            return
        pet = self.store.adopt(guild.id, member.id, name, species.value)
        if pet is None:
            await interaction.response.send_message(
                f"名前は1〜{NAME_MAX}文字で、記号 @ # : ` は使えません。",
                ephemeral=True,
            )
            return
        info = pet.species_info
        await interaction.response.send_message(
            f"{info['emoji']} **{pet.name}**（{info['name']}）を迎えました。`/pet status` で様子を見られます。",
            embed=pet_embed(member, pet),
            view=pet_action_view(member.id),
        )

    @app_commands.command(name="feed", description="ペットにごはんをあげます")
    @app_commands.guild_only()
    async def feed(self, interaction: discord.Interaction) -> None:
        await self.handle_action(interaction, interaction.user.id, "feed", from_button=False)

    @app_commands.command(name="play", description="ペットと遊びます")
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

    @app_commands.command(name="rename", description="ペットの名前を変えます")
    @app_commands.describe(name="新しい名前（16文字まで）")
    @app_commands.guild_only()
    async def rename(self, interaction: discord.Interaction, name: str) -> None:
        ctx = self._require_guild_member(interaction)
        if ctx is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        guild, member = ctx
        pet = self.store.rename(guild.id, member.id, name)
        if pet is None:
            current = self.store.get(guild.id, member.id)
            if current is None:
                await interaction.response.send_message(
                    "まだペットがいません。`/pet adopt` で迎えてください。",
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    f"名前は1〜{NAME_MAX}文字で、記号 @ # : ` は使えません。",
                    ephemeral=True,
                )
            return
        await interaction.response.send_message(
            f"名前を **{pet.name}** に変えました。",
            embed=pet_embed(member, pet),
            view=pet_action_view(member.id),
        )

    @app_commands.command(name="release", description="ペットを見送ります")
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
                "まだペットがいません。`/pet adopt` で迎えてください。",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            f"**{pet.name}** を本当に見送りますか？ 見送ると、いまの成長はなくなります。",
            view=PetReleaseView(self, member.id),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(PetActionButton)
    await bot.add_cog(PetCog(bot))
