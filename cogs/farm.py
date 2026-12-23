"""農園・牧場スローライフ Cog（`/farm`）。"""

from __future__ import annotations

import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.farm import CROPS, PLOT_COUNT, FarmStore
from utils.myroom import RoomStore
from utils.pets import PetStore


class FarmView(discord.ui.View):
    def __init__(self, cog: FarmCog, owner_id: int) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.owner_id = owner_id
        options = [
            discord.SelectOption(
                label=f"{c.name}（{c.grow_sec // 60}分 / {c.sell_coins}コイン）",
                value=c.key,
                emoji=c.emoji,
                description=f"レア度:{c.rarity} / ペット料理XP+{c.pet_xp}",
            )
            for c in CROPS.values()
        ]
        sel = discord.ui.Select(placeholder="🌱 種を選んで植える", options=options, row=0)
        sel.callback = self._on_plant
        self.add_item(sel)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("本人のみ操作できます。`/farm` で自分の農園を開いてください。", ephemeral=True)
            return False
        return True

    async def _on_plant(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        crop_key = interaction.data["values"][0]  # type: ignore[index]
        _ok, msg = self.cog.store.plant(interaction.guild.id, self.owner_id, crop_key)
        embed = self.cog.build_farm_embed(interaction.guild.id, self.owner_id, notice=msg)
        await interaction.response.edit_message(embed=embed, view=FarmView(self.cog, self.owner_id))

    @discord.ui.button(label="水やり（時間短縮）", style=discord.ButtonStyle.primary, emoji="💧", row=1)
    async def water_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        _cnt, msg = self.cog.store.water_all(interaction.guild.id, self.owner_id)
        embed = self.cog.build_farm_embed(interaction.guild.id, self.owner_id, notice=msg)
        await interaction.response.edit_message(embed=embed, view=FarmView(self.cog, self.owner_id))

    @discord.ui.button(label="一括収穫", style=discord.ButtonStyle.success, emoji="🌾", row=1)
    async def harvest_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        harvested = self.cog.store.harvest_ready(interaction.guild.id, self.owner_id)
        if not harvested:
            notice = "まだ収穫できる作物がありません。水やりで成長を早めよう！"
        else:
            parts = [f"{c.emoji}**{c.name}**×{q}" for c, q in harvested]
            notice = f"🎉 収穫完了！ {' / '.join(parts)} をカゴに入れました！"
        embed = self.cog.build_farm_embed(interaction.guild.id, self.owner_id, notice=notice)
        await interaction.response.edit_message(embed=embed, view=FarmView(self.cog, self.owner_id))

    @discord.ui.button(label="作物をコイン売却", style=discord.ButtonStyle.secondary, emoji="🪙", row=1)
    async def sell_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        bag = self.cog.store.clear_bag(interaction.guild.id, self.owner_id)
        if not bag:
            notice = "売却できる収穫物がありません。"
        else:
            total = sum(CROPS[k].sell_coins * q for k, q in bag.items() if k in CROPS)
            bal = self.cog._room_store().add_coins(interaction.guild.id, self.owner_id, total)
            notice = f"🪙 収穫物をすべて出荷し、マイルームコイン **+{total}** を獲得しました！（所持 {bal}）"
        embed = self.cog.build_farm_embed(interaction.guild.id, self.owner_id, notice=notice)
        await interaction.response.edit_message(embed=embed, view=FarmView(self.cog, self.owner_id))

    @discord.ui.button(label="ペット料理を作る", style=discord.ButtonStyle.success, emoji="🍲", row=1)
    async def cook_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        pstore = self.cog._pet_store()
        pet = pstore.get(interaction.guild.id, self.owner_id)
        if pet is None:
            await interaction.response.send_message("ペットがいません。`/pet adopt` で迎えてください！", ephemeral=True)
            return
        bag = self.cog.store.clear_bag(interaction.guild.id, self.owner_id)
        if not bag:
            notice = "料理に使える収穫物がありません。先に収穫しよう！"
        else:
            xp = sum(CROPS[k].pet_xp * q for k, q in bag.items() if k in CROPS)
            count = sum(bag.values())
            updated, old_lv, new_lv = pstore.apply_adventure_result(
                interaction.guild.id,
                self.owner_id,
                xp_gain=xp,
                food_gain=count,
                energy_cost=-40.0,
                hunger_cost=-50.0,
            )
            notice = f"🍲 特製農園シチューを **{pet.name}** に振る舞いました！成長 **+{xp}** / エサ **+{count}** / まんぷく＆げんき大回復！"
            if updated and new_lv > old_lv:
                notice += f" 🎉 **Lv.{new_lv} に成長！**"
        embed = self.cog.build_farm_embed(interaction.guild.id, self.owner_id, notice=notice)
        await interaction.response.edit_message(embed=embed, view=FarmView(self.cog, self.owner_id))


class FarmCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = FarmStore()
        self._fallback_room: RoomStore | None = None
        self._fallback_pet: PetStore | None = None

    def _room_store(self) -> RoomStore:
        cog = self.bot.get_cog("MyRoomCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_room is None:
            self._fallback_room = RoomStore()
        return self._fallback_room

    def _pet_store(self) -> PetStore:
        cog = self.bot.get_cog("PetCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_pet is None:
            self._fallback_pet = PetStore()
        return self._fallback_pet

    async def cog_unload(self) -> None:
        self.store.close()
        if self._fallback_room is not None:
            self._fallback_room.close()
        if self._fallback_pet is not None:
            self._fallback_pet.close()

    def build_farm_embed(self, guild_id: int, user_id: int, notice: str | None = None) -> discord.Embed:
        plots = self.store.get_plots(guild_id, user_id)
        bag = self.store.get_bag(guild_id, user_id)
        now = time.time()

        plot_lines = []
        for slot in range(1, PLOT_COUNT + 1):
            p = plots.get(slot)
            if p is None:
                plot_lines.append(f"`区画{slot}` 🟫 空き地（種をまけます）")
            else:
                c = CROPS[p.crop_key]
                rem = max(0, int(p.ready_at - now))
                if rem == 0:
                    plot_lines.append(f"`区画{slot}` {c.emoji} **{c.name}** — ✨ **収穫可能！**")
                else:
                    mins, secs = divmod(rem, 60)
                    w = "💧済" if p.watered else "未水やり"
                    plot_lines.append(f"`区画{slot}` {c.emoji} **{c.name}** — あと {mins}分{secs}秒（{w}）")

        bag_text = (
            " / ".join(f"{CROPS[k].emoji}{CROPS[k].name}×{q}" for k, q in bag.items())
            if bag
            else "まだ収穫物がありません"
        )
        embed = discord.Embed(
            title="🌾 スローライフ農園",
            description=notice or "種をまいて水やり＆収穫！収穫物はコイン売却やペット料理に使えます。",
            color=0x7BC96F,
        )
        embed.add_field(name="🌱 畑のようす（4区画）", value="\n".join(plot_lines), inline=False)
        embed.add_field(name="🧺 収穫カゴ", value=bag_text, inline=False)
        embed.set_footer(text=f"累計収穫数: {self.store.get_harvest_count(guild_id, user_id)}回")
        return embed

    @app_commands.command(name="farm", description="スローライフ農園を開きます（種まき・水やり・収穫・ペット料理）")
    @app_commands.guild_only()
    async def farm(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        embed = self.build_farm_embed(interaction.guild.id, interaction.user.id)
        await interaction.response.send_message(embed=embed, view=FarmView(self, interaction.user.id))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(FarmCog(bot))
