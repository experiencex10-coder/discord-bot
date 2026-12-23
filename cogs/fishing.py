"""釣り＆図鑑ゲーム Cog（`/fish`）。"""

from __future__ import annotations

import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.fishing import FISH_AREAS, FISH_BY_KEY, FISH_LIST, CatchResult, FishingStore
from utils.myroom import RoomStore
from utils.pets import PetStore

FISH_COOLDOWN_SEC = 6.0


class FishingView(discord.ui.View):
    def __init__(self, cog: FishingCog, owner_id: int, area: str = "pond", last_catch: CatchResult | None = None) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.owner_id = owner_id
        self.area = area
        self.last_catch = last_catch

        options = [
            discord.SelectOption(
                label=str(info["name"]),
                value=key,
                emoji=str(info["emoji"]),
                description=str(info["desc"])[:100],
                default=(key == area),
            )
            for key, info in FISH_AREAS.items()
        ]
        sel = discord.ui.Select(placeholder="釣り場エリアを選択", options=options, row=0)
        sel.callback = self._on_area
        self.add_item(sel)

        cast_btn = discord.ui.Button(label="釣り糸を垂らす", style=discord.ButtonStyle.primary, emoji="🎣", row=1)
        cast_btn.callback = self._on_cast
        self.add_item(cast_btn)

        if last_catch is not None:
            feed_btn = discord.ui.Button(label="釣った魚をペットにあげる", style=discord.ButtonStyle.success, emoji="🐾", row=1)
            feed_btn.callback = self._on_feed_pet
            self.add_item(feed_btn)

        dex_btn = discord.ui.Button(label="図鑑", style=discord.ButtonStyle.secondary, emoji="📖", row=1)
        dex_btn.callback = self._on_dex
        self.add_item(dex_btn)

        rec_btn = discord.ui.Button(label="サーバー最大記録", style=discord.ButtonStyle.secondary, emoji="🏆", row=1)
        rec_btn.callback = self._on_records
        self.add_item(rec_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("本人のみ操作できます。`/fish play` で開いてください。", ephemeral=True)
            return False
        return True

    async def _on_area(self, interaction: discord.Interaction) -> None:
        self.area = interaction.data["values"][0]  # type: ignore[index]
        info = FISH_AREAS[self.area]
        embed = discord.Embed(
            title=f"🎣 釣り場移動 — {info['emoji']} {info['name']}",
            description=f"{info['desc']}\n\n「🎣 釣り糸を垂らす」ボタンを押して釣りを始めよう！",
            color=0x3FA7D6,
        )
        await interaction.response.edit_message(embed=embed, view=FishingView(self.cog, self.owner_id, self.area))

    async def _on_cast(self, interaction: discord.Interaction) -> None:
        await self.cog.handle_cast(interaction, self.owner_id, self.area)

    async def _on_feed_pet(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or self.last_catch is None:
            return
        pstore = self.cog._pet_store()
        pet = pstore.get(interaction.guild.id, self.owner_id)
        if pet is None:
            await interaction.response.send_message("ペットがいません。`/pet adopt` で迎えてください！", ephemeral=True)
            return
        xp = self.last_catch.fish.pet_xp
        updated, old_lv, new_lv = pstore.apply_adventure_result(
            interaction.guild.id,
            self.owner_id,
            xp_gain=xp,
            food_gain=1,
            energy_cost=-15.0,
            hunger_cost=-25.0,
        )
        msg = (
            f"🐾 **{pet.name}** に **{self.last_catch.fish.emoji} {self.last_catch.fish.name}（{self.last_catch.size_cm}cm）** をあげました！\n"
            f"✨ 成長 **+{xp}** / 🍖 エサ **+1** / まんぷく＆げんき回復！"
        )
        if updated and new_lv > old_lv:
            msg += f"\n🎉 **Lv.{new_lv} にレベルアップ！**"
        self.last_catch = None
        await interaction.response.edit_message(view=FishingView(self.cog, self.owner_id, self.area, last_catch=None))
        await interaction.followup.send(msg, ephemeral=True)

    async def _on_dex(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        embed = self.cog.build_dex_embed(interaction.guild.id, self.owner_id)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def _on_records(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        embed = self.cog.build_records_embed(interaction.guild)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class FishingCog(
    commands.GroupCog,
    group_name="fish",
    group_description="釣り＆魚図鑑ゲーム（ペットおやつ・マイルームコイン連動）",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self.store = FishingStore()
        self._fallback_room: RoomStore | None = None
        self._fallback_pet: PetStore | None = None
        self._cd: dict[tuple[int, int], float] = {}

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

    async def handle_cast(self, interaction: discord.Interaction, owner_id: int, area: str) -> None:
        if interaction.guild is None:
            return
        key = (interaction.guild.id, owner_id)
        now = time.monotonic()
        left = FISH_COOLDOWN_SEC - (now - self._cd.get(key, 0.0))
        if left > 0:
            await interaction.response.send_message(f"🎣 仕掛けを準備中です（あと **{left:.1f}秒**）。", ephemeral=True)
            return
        self._cd[key] = now

        pet = self._pet_store().get(interaction.guild.id, owner_id)
        pet_lv = pet.level if pet else 0
        res = self.store.roll_and_record(interaction.guild.id, owner_id, area, pet_level=pet_lv)
        bal = self._room_store().add_coins(interaction.guild.id, owner_id, res.coins)

        tags = []
        if res.is_new_dex:
            tags.append("🆕 **図鑑登録！**")
        if res.is_server_record:
            tags.append("🏆 **サーバー最大記録更新！**")
        elif res.is_personal_best:
            tags.append("✨ 自己ベスト更新！")

        color_map = {"N": 0x6EC1E4, "R": 0x56B870, "SR": 0x9B59B6, "SSR": 0xF5B041, "幻": 0xFF4F8B}
        info = FISH_AREAS[area]
        lines = [
            f"### {res.fish.emoji} **[{res.fish.rarity}] {res.fish.name}** — **{res.size_cm} cm**",
            " ".join(tags) if tags else "",
            f"🪙 釣果報酬: マイルームコイン **+{res.coins}**（所持 {bal}）",
            "🐾 下のボタンで釣った魚をそのままペットにあげることもできます！",
        ]
        embed = discord.Embed(
            title=f"🎣 釣り上げた！ — {info['emoji']} {info['name']}",
            description="\n".join(line for line in lines if line),
            color=color_map.get(res.fish.rarity, 0x3FA7D6),
        )
        await interaction.response.edit_message(
            embed=embed,
            view=FishingView(self, owner_id, area, last_catch=res),
        )

    def build_dex_embed(self, guild_id: int, user_id: int) -> discord.Embed:
        dex = self.store.get_dex(guild_id, user_id)
        lines = []
        for f in FISH_LIST:
            if f.key in dex:
                cnt, mx = dex[f.key]
                lines.append(f"✅ {f.emoji} `[{f.rarity}]` **{f.name}** — 最大 **{mx}cm**（{cnt}匹）")
            else:
                lines.append(f"⬜ ❓ `[{f.rarity}]` ？？？")
        return discord.Embed(
            title=f"📖 釣り図鑑（{len(dex)} / {len(FISH_LIST)} 種コンプリート）",
            description="\n".join(lines),
            color=0x3FA7D6,
        )

    def build_records_embed(self, guild: discord.Guild) -> discord.Embed:
        recs = self.store.get_server_records(guild.id)
        if not recs:
            desc = "まだ記録がありません。`/fish play` で最初の大物を釣り上げよう！"
        else:
            lines = []
            for idx, (fkey, uid, mx) in enumerate(recs, 1):
                f = FISH_BY_KEY.get(fkey)
                if not f:
                    continue
                m = guild.get_member(uid)
                uname = m.display_name if m else f"User {uid}"
                lines.append(f"`{idx}.` {f.emoji} **{f.name}** `[{f.rarity}]` — **{mx}cm**（{uname}）")
            desc = "\n".join(lines)
        return discord.Embed(title="🏆 サーバー最大サイズ記録", description=desc, color=0xF5B041)

    @app_commands.command(name="play", description="釣り＆図鑑ミニゲームを開きます")
    @app_commands.guild_only()
    async def play(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        info = FISH_AREAS["pond"]
        embed = discord.Embed(
            title=f"🎣 釣り＆図鑑ゲーム — {info['emoji']} {info['name']}",
            description=(
                "エリアを選んで釣り糸を垂らそう！\n"
                "釣った魚はコイン報酬になり、ペットにおやつとしてあげることもできます。"
            ),
            color=0x3FA7D6,
        )
        await interaction.response.send_message(embed=embed, view=FishingView(self, interaction.user.id))

    @app_commands.command(name="dex", description="自分の釣り図鑑を確認します")
    @app_commands.guild_only()
    async def dex(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        await interaction.response.send_message(
            embed=self.build_dex_embed(interaction.guild.id, interaction.user.id),
            ephemeral=True,
        )

    @app_commands.command(name="records", description="サーバー内の最大魚サイズ記録を確認します")
    @app_commands.guild_only()
    async def records(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        await interaction.response.send_message(embed=self.build_records_embed(interaction.guild))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(FishingCog(bot))
