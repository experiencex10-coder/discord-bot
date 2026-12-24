"""サーバー内フリーマーケット＆交換所 Cog（`/trade`：マイクラ鉱石・ペット装備/素材をコイン売買）。"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from utils.minecraft import MC_MATERIALS, MinecraftStore
from utils.myroom import RoomStore
from utils.pet_adventure import ITEMS as PET_ITEMS
from utils.pets import PetStore

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MARKET_DB = DATA_DIR / "market.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    seller_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    item_key TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    price INTEGER NOT NULL,
    created_at REAL NOT NULL
);
"""


@dataclass(frozen=True)
class Listing:
    id: int
    guild_id: int
    seller_id: int
    source: str  # "mc" | "pet"
    item_key: str
    quantity: int
    price: int
    created_at: float


def _item_display(source: str, item_key: str) -> tuple[str, str]:
    if source == "mc":
        info = MC_MATERIALS.get(item_key, {"emoji": "📦", "name": item_key})
        return str(info["emoji"]), str(info["name"])
    info = PET_ITEMS.get(item_key, {"emoji": "🎒", "name": item_key})
    return str(info["emoji"]), str(info["name"])


class MarketStore:
    def __init__(self, path: Path = MARKET_DB) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def add_listing(
        self, guild_id: int, seller_id: int, source: str, item_key: str, quantity: int, price: int
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO listings (guild_id, seller_id, source, item_key, quantity, price, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (guild_id, seller_id, source, item_key, quantity, price, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_open(self, guild_id: int, limit: int = 20) -> list[Listing]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, guild_id, seller_id, source, item_key, quantity, price, created_at FROM listings WHERE guild_id = ? ORDER BY id DESC LIMIT ?",
                (guild_id, limit),
            ).fetchall()
        return [Listing(*r) for r in rows]

    def pop_listing(self, guild_id: int, listing_id: int) -> Listing | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, guild_id, seller_id, source, item_key, quantity, price, created_at FROM listings WHERE guild_id = ? AND id = ?",
                (guild_id, listing_id),
            ).fetchone()
            if row is None:
                return None
            self._conn.execute("DELETE FROM listings WHERE id = ?", (listing_id,))
            self._conn.commit()
        return Listing(*row)


class MarketBuyView(discord.ui.View):
    def __init__(self, cog: TradeCog, listings: list[Listing]) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        options: list[discord.SelectOption] = []
        for lst in listings[:25]:
            em, name = _item_display(lst.source, lst.item_key)
            tag = "マイクラ" if lst.source == "mc" else "ペット"
            options.append(
                discord.SelectOption(
                    label=f"#{lst.id} {name} ×{lst.quantity} — {lst.price}コイン"[:100],
                    value=str(lst.id),
                    emoji=em,
                    description=f"[{tag}] 出品者ID: {lst.seller_id}",
                )
            )
        sel = discord.ui.Select(placeholder="🛒 購入する出品を選択してください", options=options)
        sel.callback = self._on_buy
        self.add_item(sel)

    async def _on_buy(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        lid = int(interaction.data["values"][0])  # type: ignore[index]
        await self.cog.handle_buy(interaction, lid)


class TradeCog(
    commands.GroupCog,
    group_name="trade",
    group_description="サーバー内マーケット＆交換所（マイクラ鉱石・ペット装備をコイン売買）",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self.store = MarketStore()
        self._fallback_room: RoomStore | None = None
        self._fallback_pet: PetStore | None = None
        self._fallback_mc: MinecraftStore | None = None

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

    def _mc_store(self) -> MinecraftStore:
        cog = self.bot.get_cog("MinecraftCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_mc is None:
            self._fallback_mc = MinecraftStore()
        return self._fallback_mc

    async def cog_unload(self) -> None:
        self.store.close()
        if self._fallback_room is not None:
            self._fallback_room.close()
        if self._fallback_pet is not None:
            self._fallback_pet.close()
        if self._fallback_mc is not None:
            self._fallback_mc.close()

    async def handle_buy(self, interaction: discord.Interaction, listing_id: int) -> None:
        if interaction.guild is None:
            return
        gid = interaction.guild.id
        buyer_id = interaction.user.id

        # 先に在庫を確認（自分が購入可能か）
        listings = {l.id: l for l in self.store.list_open(gid, 50)}
        target = listings.get(listing_id)
        if target is None:
            await interaction.response.send_message("その出品はすでに売り切れまたは取り下げられました。", ephemeral=True)
            return
        if target.seller_id == buyer_id:
            await interaction.response.send_message("自分の出品は購入できません（取り下げは `/trade cancel`）。", ephemeral=True)
            return

        ok, bal = self._room_store().deduct_coins(gid, buyer_id, target.price)
        if not ok:
            await interaction.response.send_message(f"コインが足りません（必要: {target.price} / 所持: **{bal}**）。", ephemeral=True)
            return

        popped = self.store.pop_listing(gid, listing_id)
        if popped is None:
            self._room_store().add_coins(gid, buyer_id, target.price)
            await interaction.response.send_message("タッチの差で売り切れました（コイン返却済み）。", ephemeral=True)
            return

        self._room_store().add_coins(gid, popped.seller_id, popped.price)
        if popped.source == "mc":
            self._mc_store().add_material(gid, buyer_id, popped.item_key, popped.quantity)
        else:
            self._pet_store().add_item(gid, buyer_id, popped.item_key, popped.quantity)

        em, name = _item_display(popped.source, popped.item_key)
        await interaction.response.send_message(
            f"🛒 **{em} {name} ×{popped.quantity}** を **{popped.price} コイン** で購入しました！（残高 **{bal}**）",
            ephemeral=True,
        )

    @app_commands.command(name="list", description="出品中のアイテム一覧を表示し、その場で購入できます")
    @app_commands.guild_only()
    async def list_cmd(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        listings = self.store.list_open(interaction.guild.id)
        if not listings:
            await interaction.response.send_message(
                "🛒 現在マーケットに出品されているアイテムはありません。`/trade sell` で出品してみよう！",
                ephemeral=True,
            )
            return
        lines = []
        for lst in listings:
            em, name = _item_display(lst.source, lst.item_key)
            tag = "マイクラ" if lst.source == "mc" else "ペット"
            lines.append(f"`#{lst.id}` [{tag}] {em} **{name}** ×{lst.quantity} — 🪙 **{lst.price}**（<@{lst.seller_id}>）")
        embed = discord.Embed(
            title="🛒 サーバー内マーケット＆交換所",
            description="\n".join(lines),
            color=0x3498DB,
        )
        await interaction.response.send_message(embed=embed, view=MarketBuyView(self, listings))

    @app_commands.command(name="sell", description="マイクラ鉱石やペットアイテムをマーケットに出品します")
    @app_commands.choices(
        category=[
            app_commands.Choice(name="⛏️ マイクラ鉱石・素材", value="mc"),
            app_commands.Choice(name="🐾 ペット装備・素材（/pet bag）", value="pet"),
        ]
    )
    @app_commands.describe(
        category="出品するカテゴリ",
        item_key="アイテムキー（例: diamond, iron, dragon_scale, mc_diamond_sword, dragon_fang 等）",
        quantity="出品個数",
        price="販売価格（マイルームコイン）",
    )
    @app_commands.guild_only()
    async def sell_cmd(
        self,
        interaction: discord.Interaction,
        category: app_commands.Choice[str],
        item_key: str,
        quantity: int = 1,
        price: int = 100,
    ) -> None:
        if interaction.guild is None:
            return
        if quantity < 1 or quantity > 99 or price < 10 or price > 50000:
            await interaction.response.send_message("個数は1〜99、価格は10〜50,000コインで指定してください。", ephemeral=True)
            return
        gid, uid = interaction.guild.id, interaction.user.id
        src = category.value

        if src == "mc":
            if item_key not in MC_MATERIALS:
                keys = ", ".join(MC_MATERIALS.keys())
                await interaction.response.send_message(f"存在しないマイクラ素材キーです。一覧: `{keys}`", ephemeral=True)
                return
            if not self._mc_store().consume_materials(gid, uid, {item_key: quantity}):
                await interaction.response.send_message("所持数が足りません。", ephemeral=True)
                return
        else:
            if item_key not in PET_ITEMS:
                keys = ", ".join(PET_ITEMS.keys())
                await interaction.response.send_message(f"存在しないペットアイテムキーです。一覧: `{keys}`", ephemeral=True)
                return
            if not self._pet_store().consume_item(gid, uid, item_key, quantity):
                await interaction.response.send_message("所持数が足りません。", ephemeral=True)
                return

        lid = self.store.add_listing(gid, uid, src, item_key, quantity, price)
        em, name = _item_display(src, item_key)
        await interaction.response.send_message(
            f"🏷️ 出品完了（`#{lid}`）: {em} **{name} ×{quantity}** を **🪙 {price} コイン** でマーケットに出品しました！"
        )

    @app_commands.command(name="cancel", description="自分の出品を取り下げてアイテムを返却します")
    @app_commands.describe(listing_id="取り下げる出品番号（#なしの数字）")
    @app_commands.guild_only()
    async def cancel_cmd(self, interaction: discord.Interaction, listing_id: int) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        listings = {l.id: l for l in self.store.list_open(gid, 100)}
        target = listings.get(listing_id)
        if target is None or target.seller_id != uid:
            await interaction.response.send_message("あなたの出品が見つかりません。", ephemeral=True)
            return
        popped = self.store.pop_listing(gid, listing_id)
        if popped is None:
            await interaction.response.send_message("すでに取り下げまたは購入済みです。", ephemeral=True)
            return
        if popped.source == "mc":
            self._mc_store().add_material(gid, uid, popped.item_key, popped.quantity)
        else:
            self._pet_store().add_item(gid, uid, popped.item_key, popped.quantity)
        em, name = _item_display(popped.source, popped.item_key)
        await interaction.response.send_message(
            f"↩️ 出品 `#{listing_id}` を取り下げ、{em} **{name} ×{popped.quantity}** を返却しました。",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(TradeCog(bot))
