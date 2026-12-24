"""マイルーム。家具ショップ、模様替え、訪問、ペアルーム。コインはVC接続で貯まる。"""

from __future__ import annotations

import io
import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.myroom import (
    CATEGORIES,
    COINS_PER_MINUTE,
    FLOORS,
    GACHA_COST,
    GACHA_COST_10,
    ITEMS,
    LAYOUTS,
    NAME_MAX,
    SLOTS,
    THEME_LOOKS,
    THEMES,
    VISIBILITY,
    WALLPAPERS,
    Room,
    RoomStore,
    can_use_floor,
    can_use_wallpaper,
    shop_items,
    slot_limit,
)
from utils.myroom_image import render_room_image
from utils.homepage import homepage_url
from utils.pairs import get_partner
from utils.pets import PetStore

logger = logging.getLogger("discord_bot")

PANEL_ACTIONS = (
    ("home", "マイルーム", discord.ButtonStyle.primary),
    ("shop", "家具ショップ", discord.ButtonStyle.success),
    ("deco", "模様替え", discord.ButtonStyle.secondary),
    ("visit", "部屋を訪問", discord.ButtonStyle.secondary),
    ("gift", "プレゼント", discord.ButtonStyle.success),
    ("pair", "ペアルーム", discord.ButtonStyle.secondary),
    ("gacha", "ガチャ", discord.ButtonStyle.success),
    ("coins", "コイン", discord.ButtonStyle.secondary),
    ("login", "ログイン確認", discord.ButtonStyle.secondary),
)


def panel_embed() -> discord.Embed:
    return discord.Embed(
        title="マイルーム",
        description=(
            "自分の部屋を飾ったり、家具を買ったり、指定した人の部屋を訪問したり、家具をプレゼントできます。\n"
            "パネルでもホームページでも使えます。\n"
            f"ホームページ: {homepage_url()}\n"
            f"コインはボイスチャンネルにいると **1分ごとに {COINS_PER_MINUTE}** 貯まります。\n"
            f"家具は **100〜800コイン**、ガチャは **1回 {GACHA_COST}コイン** です。"
        ),
        color=0xE8A0B8,
    )


def site_panel_embed() -> discord.Embed:
    return discord.Embed(
        title="ホームページ",
        description=(
            "サーバーの人は、下のリンクからマイルームのホームページに入れます。\n"
            f"{homepage_url()}\n"
            "開いたら **ログイン** を押し、出た番号をこのパネルの **ログイン確認** に入れてください。"
        ),
        color=0xE8A0B8,
    )


def panel_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for action, _label, _style in PANEL_ACTIONS:
        view.add_item(MyRoomPanelButton(action))
    view.add_item(
        discord.ui.Button(
            label="ホームページを開く",
            style=discord.ButtonStyle.link,
            url=homepage_url(),
        )
    )
    return view


def site_panel_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="ホームページを開く",
            style=discord.ButtonStyle.link,
            url=homepage_url(),
        )
    )
    view.add_item(MyRoomPanelButton("login"))
    return view


def room_file(image: bytes) -> discord.File:
    return discord.File(io.BytesIO(image), filename="room.png")


class MyRoomPanelButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"myroom:panel:(?P<action>home|shop|deco|visit|gift|pair|gacha|coins|login)",
):
    def __init__(self, action: str) -> None:
        self.action = action
        label = next(item[1] for item in PANEL_ACTIONS if item[0] == action)
        style = next(item[2] for item in PANEL_ACTIONS if item[0] == action)
        super().__init__(
            discord.ui.Button(
                label=label,
                style=style,
                custom_id=f"myroom:panel:{action}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
    ) -> MyRoomPanelButton:
        return cls(match["action"])

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("MyRoomCog")
        if not isinstance(cog, MyRoomCog):
            await interaction.response.send_message("マイルームを利用できません。", ephemeral=True)
            return
        await cog.handle_panel(interaction, self.action)


class HomepageLoginModal(discord.ui.Modal, title="ホームページのログイン確認"):
    code = discord.ui.TextInput(label="ホームページに出た番号", max_length=6, min_length=6, required=True)

    def __init__(self, cog: MyRoomCog) -> None:
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if self.cog.store.confirm_homepage_login(str(self.code.value), interaction.user.id):
            await interaction.response.send_message(
                "ログインを確認しました。ホームページに戻ると入れます。",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "番号が違うか、期限が切れています。ホームページでもう一度ログインを押してください。",
            ephemeral=True,
        )


class RenameModal(discord.ui.Modal, title="部屋の名前"):
    name = discord.ui.TextInput(label="部屋名", max_length=NAME_MAX, required=True)

    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__()
        self.cog = cog
        self.owner_id = owner_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.owner_id or interaction.guild is None:
            await interaction.response.send_message("自分の部屋だけ変えられます。", ephemeral=True)
            return
        room = self.cog.store.update_room(
            interaction.guild.id,
            interaction.user.id,
            name=str(self.name.value).strip()[:NAME_MAX] or "マイルーム",
        )
        await interaction.response.send_message(
            f"部屋の名前を **{room.name if room else 'マイルーム'}** にしました。",
            ephemeral=True,
        )


class CommentModal(discord.ui.Modal, title="部屋にコメント"):
    body = discord.ui.TextInput(label="コメント", max_length=80, required=True)

    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__()
        self.cog = cog
        self.owner_id = owner_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        self.cog.store.add_comment(
            interaction.guild.id,
            self.owner_id,
            interaction.user.id,
            str(self.body.value),
        )
        await interaction.response.send_message("コメントを残しました。", ephemeral=True)


class HomeManageView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたの部屋メニューです。", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="名前を変える", style=discord.ButtonStyle.secondary)
    async def rename(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.send_modal(RenameModal(self.cog, self.owner_id))

    @discord.ui.button(label="ペットを置く", style=discord.ButtonStyle.primary)
    async def pet(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.toggle_pet(interaction)

    @discord.ui.button(label="訪問履歴", style=discord.ButtonStyle.secondary)
    async def history(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.show_history(interaction)

    @discord.ui.button(label="招待する", style=discord.ButtonStyle.secondary)
    async def invite(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.send_message(
            "招待する人を選んでください。",
            view=InviteSelectView(self.cog, self.owner_id),
            ephemeral=True,
        )

    @discord.ui.button(label="公開設定", style=discord.ButtonStyle.secondary)
    async def visibility(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.send_message(
            "公開範囲を選んでください。",
            view=VisibilitySelectView(self.cog, self.owner_id),
            ephemeral=True,
        )


class ShopView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int, category: str | None = None) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.owner_id = owner_id
        self.category = category
        cat_select = discord.ui.Select(
            placeholder="種類を選ぶ",
            options=[
                discord.SelectOption(label=label, value=key, default=key == category)
                for key, label in CATEGORIES.items()
            ],
        )
        cat_select.callback = self._pick_category
        self.add_item(cat_select)
        items = [
            (item_id, info)
            for item_id, info in shop_items().items()
            if category is not None and str(info.get("category")) == category
        ]
        if items:
            item_select = discord.ui.Select(
                placeholder="買う家具を選ぶ",
                options=[
                    discord.SelectOption(
                        label=f"{info['name']}  {info['price']}コイン",
                        value=item_id,
                        description=f"レア度 {info['rarity']}",
                    )
                    for item_id, info in items[:25]
                ],
            )
            item_select.callback = self._buy
            self.add_item(item_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたのショップです。", ephemeral=True)
            return False
        return True

    async def _pick_category(self, interaction: discord.Interaction) -> None:
        category = str(interaction.data["values"][0])  # type: ignore[index]
        await interaction.response.edit_message(
            content=f"**{CATEGORIES.get(category, category)}** の家具です。",
            view=ShopView(self.cog, self.owner_id, category),
        )

    async def _buy(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        item_id = interaction.data["values"][0]  # type: ignore[index]
        ok, message = self.cog.store.buy(interaction.guild.id, interaction.user.id, str(item_id))
        room = self.cog.store.get_room(interaction.guild.id, interaction.user.id)
        coins = room.coins if room else 0
        await interaction.response.send_message(f"{message}\n所持コイン: **{coins}**", ephemeral=True)


class GachaView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたのガチャです。", ephemeral=True)
            return False
        return True

    async def _pull(self, interaction: discord.Interaction, count: int) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        ok, message, _won = self.cog.store.gacha(interaction.guild.id, interaction.user.id, count)
        room = self.cog.store.get_room(interaction.guild.id, interaction.user.id)
        coins = room.coins if room else 0
        await interaction.response.send_message(f"{message}\n所持コイン: **{coins}**", ephemeral=True)

    @discord.ui.button(label="1回まわす", style=discord.ButtonStyle.success)
    async def once(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pull(interaction, 1)

    @discord.ui.button(label="10回まわす", style=discord.ButtonStyle.primary)
    async def ten(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pull(interaction, 10)


class DecoView(discord.ui.View):
    def __init__(
        self,
        cog: MyRoomCog,
        owner_id: int,
        pair: bool = False,
        extra_slots: list[str] | None = None,
        owned: dict[str, int] | None = None,
    ) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.owner_id = owner_id
        self.pair = pair
        self.slot: str | None = None
        slots = list(SLOTS)
        for slot in extra_slots or []:
            if slot not in slots:
                slots.append(slot)
        slot_select = discord.ui.Select(
            placeholder="置き場所を選ぶ",
            options=[discord.SelectOption(label=slot, value=str(slot)[:100]) for slot in slots[:25]],
        )
        slot_select.callback = self._pick_slot
        self.add_item(slot_select)
        owned_items = [
            (item_id, ITEMS[item_id], qty)
            for item_id, qty in (owned or {}).items()
            if item_id in ITEMS and qty > 0
        ]
        if owned_items:
            item_options = [
                discord.SelectOption(label=f"{info['name']} ×{qty}", value=item_id)
                for item_id, info, qty in owned_items[:25]
            ]
        else:
            item_options = [discord.SelectOption(label="持っている家具がありません", value="none")]
        item_select = discord.ui.Select(
            placeholder="置く家具を選ぶ",
            options=item_options,
        )
        item_select.callback = self._pick_item
        self.add_item(item_select)
        if not pair:
            layout_select = discord.ui.Select(
                placeholder="レイアウトを選ぶ",
                options=[
                    discord.SelectOption(label=str(info["name"]), value=layout_id)
                    for layout_id, info in LAYOUTS.items()
                ],
            )
            layout_select.callback = self._pick_layout
            self.add_item(layout_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたの模様替えです。", ephemeral=True)
            return False
        return True

    async def _pick_slot(self, interaction: discord.Interaction) -> None:
        self.slot = str(interaction.data["values"][0])  # type: ignore[index]
        await interaction.response.send_message(f"置き場所を **{self.slot}** にしました。家具も選んでください。", ephemeral=True)

    async def _pick_item(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if self.slot is None:
            await interaction.response.send_message("先に置き場所を選んでください。", ephemeral=True)
            return
        item_id = str(interaction.data["values"][0])  # type: ignore[index]
        if item_id == "none" or item_id not in ITEMS:
            await interaction.response.send_message("先にショップで家具を買ってください。", ephemeral=True)
            return
        if self.pair:
            partner_id = get_partner(interaction.guild.id, interaction.user.id)
            if partner_id is None:
                await interaction.response.send_message("いまはペアがいません。", ephemeral=True)
                return
            ok, message = self.cog.store.place_pair(
                interaction.guild.id,
                interaction.user.id,
                partner_id,
                self.slot,
                item_id,
            )
        else:
            ok, message = self.cog.store.place(
                interaction.guild.id,
                interaction.user.id,
                self.slot,
                item_id,
            )
        await interaction.response.send_message(message, ephemeral=True)

    @discord.ui.button(label="しまう", style=discord.ButtonStyle.secondary)
    async def unplace(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None or self.slot is None:
            await interaction.response.send_message("先に置き場所を選んでください。", ephemeral=True)
            return
        if self.pair:
            partner_id = get_partner(interaction.guild.id, interaction.user.id)
            if partner_id is None:
                await interaction.response.send_message("いまはペアがいません。", ephemeral=True)
                return
            ok, message = self.cog.store.pair_unplace(
                interaction.guild.id,
                interaction.user.id,
                partner_id,
                self.slot,
            )
            await interaction.response.send_message(message, ephemeral=True)
            return
        ok, message = self.cog.store.unplace(interaction.guild.id, interaction.user.id, self.slot)
        await interaction.response.send_message(message, ephemeral=True)

    async def _pick_layout(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        layout_id = str(interaction.data["values"][0])  # type: ignore[index]
        ok, message = self.cog.store.apply_layout(interaction.guild.id, interaction.user.id, layout_id)
        await interaction.response.send_message(message, ephemeral=True)

    @discord.ui.button(label="壁紙と床", style=discord.ButtonStyle.primary)
    async def theme(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.open_theme(interaction, pair=self.pair)


class ThemeSelectView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int, pair: bool = False) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.owner_id = owner_id
        self.pair = pair
        theme_select = discord.ui.Select(
            placeholder="テーマを選ぶ",
            options=[discord.SelectOption(label=label, value=key) for key, label in THEMES.items()],
        )
        theme_select.callback = self._pick_theme
        self.add_item(theme_select)
        wall_select = discord.ui.Select(
            placeholder="壁紙を選ぶ",
            options=[
                discord.SelectOption(
                    label=str(info["name"]) + ("（高級）" if info["luxury"] else ""),
                    value=key,
                )
                for key, info in WALLPAPERS.items()
            ],
        )
        wall_select.callback = self._pick_wallpaper
        self.add_item(wall_select)
        floor_select = discord.ui.Select(
            placeholder="床を選ぶ",
            options=[
                discord.SelectOption(
                    label=str(info["name"]) + ("（高級）" if info["luxury"] else ""),
                    value=key,
                )
                for key, info in FLOORS.items()
            ],
        )
        floor_select.callback = self._pick_floor
        self.add_item(floor_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたの設定です。", ephemeral=True)
            return False
        return True

    async def _pick_theme(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        theme = str(interaction.data["values"][0])  # type: ignore[index]
        if self.pair:
            await interaction.response.send_message("ペアルームの内装はピンクです。", ephemeral=True)
            return
        room = self.cog.ensure(interaction.guild, interaction.user)
        if room.level < 3 and theme != "natural":
            await interaction.response.send_message("テーマ変更は部屋レベル3から使えます。", ephemeral=True)
            return
        wallpaper, floor = THEME_LOOKS[theme]
        ok_wall, wall_msg = can_use_wallpaper(room.level, wallpaper)
        ok_floor, floor_msg = can_use_floor(room.level, floor)
        if not ok_wall:
            await interaction.response.send_message(wall_msg, ephemeral=True)
            return
        if not ok_floor:
            await interaction.response.send_message(floor_msg, ephemeral=True)
            return
        self.cog.store.update_room(
            interaction.guild.id,
            interaction.user.id,
            theme=theme,
            wallpaper=wallpaper,
            floor=floor,
        )
        await interaction.response.send_message(f"テーマを **{THEMES[theme]}** にしました。", ephemeral=True)

    async def _pick_wallpaper(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if self.pair:
            await interaction.response.send_message("ペアルームの内装はピンクです。", ephemeral=True)
            return
        wallpaper = str(interaction.data["values"][0])  # type: ignore[index]
        room = self.cog.ensure(interaction.guild, interaction.user)
        ok, message = can_use_wallpaper(room.level, wallpaper)
        if not ok:
            await interaction.response.send_message(message, ephemeral=True)
            return
        self.cog.store.update_room(interaction.guild.id, interaction.user.id, wallpaper=wallpaper)
        await interaction.response.send_message(
            f"壁紙を **{WALLPAPERS[wallpaper]['name']}** にしました。",
            ephemeral=True,
        )

    async def _pick_floor(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if self.pair:
            await interaction.response.send_message("ペアルームの内装はピンクです。", ephemeral=True)
            return
        floor = str(interaction.data["values"][0])  # type: ignore[index]
        room = self.cog.ensure(interaction.guild, interaction.user)
        ok, message = can_use_floor(room.level, floor)
        if not ok:
            await interaction.response.send_message(message, ephemeral=True)
            return
        self.cog.store.update_room(interaction.guild.id, interaction.user.id, floor=floor)
        await interaction.response.send_message(
            f"床を **{FLOORS[floor]['name']}** にしました。",
            ephemeral=True,
        )


class VisibilitySelectView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.owner_id = owner_id
        select = discord.ui.Select(
            placeholder="公開範囲を選ぶ",
            options=[discord.SelectOption(label=label, value=key) for key, label in VISIBILITY.items()],
        )
        select.callback = self._pick
        self.add_item(select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたの設定です。", ephemeral=True)
            return False
        return True

    async def _pick(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        visibility = str(interaction.data["values"][0])  # type: ignore[index]
        self.cog.store.update_room(interaction.guild.id, interaction.user.id, visibility=visibility)
        await interaction.response.send_message(
            f"公開範囲を **{VISIBILITY[visibility]}** にしました。",
            ephemeral=True,
        )


class VisitUserSelect(discord.ui.UserSelect):
    def __init__(self, cog: MyRoomCog) -> None:
        super().__init__(placeholder="訪問する人を選ぶ", min_values=1, max_values=1)
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        target = self.values[0]
        await self.cog.visit_room(interaction, target)


class VisitSelectView(discord.ui.View):
    def __init__(self, cog: MyRoomCog) -> None:
        super().__init__(timeout=120)
        self.add_item(VisitUserSelect(cog))


class GiftUserSelect(discord.ui.UserSelect):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(placeholder="プレゼントする人を選ぶ", min_values=1, max_values=1)
        self.cog = cog
        self.owner_id = owner_id

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたのプレゼントです。", ephemeral=True)
            return
        target = self.values[0]
        await self.cog.open_gift_item(interaction, target)


class GiftUserSelectView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(timeout=120)
        self.add_item(GiftUserSelect(cog, owner_id))


class GiftItemSelect(discord.ui.Select):
    def __init__(self, cog: MyRoomCog, owner_id: int, target_id: int, owned: dict[str, int]) -> None:
        options = [
            discord.SelectOption(label=f"{ITEMS[item_id]['name']} ×{qty}", value=item_id)
            for item_id, qty in owned.items()
            if item_id in ITEMS and qty > 0
        ][:25]
        super().__init__(placeholder="プレゼントする家具を選ぶ", min_values=1, max_values=1, options=options)
        self.cog = cog
        self.owner_id = owner_id
        self.target_id = target_id

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.user.id != self.owner_id:
            await interaction.response.send_message("これはあなたのプレゼントです。", ephemeral=True)
            return
        item_id = str(self.values[0])
        ok, message = self.cog.store.gift_item(
            interaction.guild.id,
            interaction.user.id,
            self.target_id,
            item_id,
        )
        await interaction.response.send_message(message, ephemeral=True)
        if ok:
            target = interaction.guild.get_member(self.target_id)
            if target is not None:
                try:
                    await target.send(
                        f"{interaction.user.display_name} から **{ITEMS[item_id]['name']}** が届きました。"
                    )
                except discord.HTTPException:
                    pass


class GiftItemSelectView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int, target_id: int, owned: dict[str, int]) -> None:
        super().__init__(timeout=120)
        self.add_item(GiftItemSelect(cog, owner_id, target_id, owned))


class InviteUserSelect(discord.ui.UserSelect):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(placeholder="招待する人を選ぶ", min_values=1, max_values=1)
        self.cog = cog
        self.owner_id = owner_id

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.user.id != self.owner_id:
            await interaction.response.send_message("自分の部屋だけ招待できます。", ephemeral=True)
            return
        guest = self.values[0]
        self.cog.store.add_invite(interaction.guild.id, self.owner_id, guest.id)
        await interaction.response.send_message(f"{guest.mention} を部屋に招待しました。", ephemeral=True)


class InviteSelectView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(timeout=120)
        self.add_item(InviteUserSelect(cog, owner_id))


class VisitActionView(discord.ui.View):
    def __init__(self, cog: MyRoomCog, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.owner_id = owner_id

    @discord.ui.button(label="いいね", style=discord.ButtonStyle.success)
    async def like(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        ok, message = self.cog.store.add_like(interaction.guild.id, self.owner_id, interaction.user.id)
        await interaction.response.send_message(message, ephemeral=True)

    @discord.ui.button(label="コメント", style=discord.ButtonStyle.secondary)
    async def comment(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.send_modal(CommentModal(self.cog, self.owner_id))


class MyRoomCog(commands.GroupCog, group_name="myroom", group_description="マイルーム"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = RoomStore()
        self.pets = PetStore()
        self._vc_tick = time.time()
        self._restored = False
        self.vc_coin_loop.start()

    async def cog_unload(self) -> None:
        self.vc_coin_loop.cancel()
        self.store.close()
        self.pets.close()

    def ensure(self, guild: discord.Guild, user: discord.abc.User) -> Room:
        name = f"{getattr(user, 'display_name', user.name)}の部屋"
        return self.store.ensure_room(guild.id, user.id, name)

    def _pet_info(self, guild_id: int, user_id: int) -> tuple[str | None, int, tuple[str, ...]]:
        pet = self.pets.get(guild_id, user_id)
        if pet is None:
            return None, 1, ()
        return pet.species, pet.level, pet.equipped

    def _room_image(self, guild: discord.Guild, owner: discord.abc.User, room: Room) -> bytes:
        species, level, accessories = (None, 1, ())
        if room.pet_placed and room.level >= 4:
            species, level, accessories = self._pet_info(guild.id, owner.id)
        return render_room_image(
            title=room.name,
            theme=room.theme,
            placements=self.store.placed_items(guild.id, owner.id),
            pet_species=species,
            pet_level=level,
            pet_accessories=accessories,
            wallpaper=room.wallpaper,
            floor=room.floor,
        )

    def _pair_image(self, guild: discord.Guild, user_id: int, partner_id: int) -> tuple[str, bytes]:
        name, theme = self.store.ensure_pair_room(guild.id, user_id, partner_id)
        left_species, left_level, left_accessories = self._pet_info(guild.id, user_id)
        right_species, right_level, right_accessories = self._pet_info(guild.id, partner_id)
        wallpaper, floor = THEME_LOOKS.get(theme, THEME_LOOKS["pink"])
        image = render_room_image(
            title=name,
            theme=theme,
            placements=self.store.pair_placed_items(guild.id, user_id, partner_id),
            pet_species=left_species,
            pet_level=left_level,
            pet_accessories=left_accessories,
            pair_pet_species=right_species,
            pair_pet_level=right_level,
            pair_pet_accessories=right_accessories,
            wallpaper=wallpaper,
            floor=floor,
        )
        return name, image

    def can_visit(self, guild: discord.Guild, owner_id: int, visitor_id: int, room: Room) -> bool:
        if owner_id == visitor_id:
            return True
        if room.visibility == "public":
            return True
        if room.visibility == "private":
            return False
        if room.visibility == "pair":
            return get_partner(guild.id, owner_id) == visitor_id
        if room.visibility == "invite":
            return self.store.is_invited(guild.id, owner_id, visitor_id)
        return False

    def room_embed(self, owner: discord.abc.User, room: Room, *, visiting: bool = False) -> discord.Embed:
        likes = self.store.like_count(room.guild_id, room.user_id)
        visits = self.store.visit_count(room.guild_id, room.user_id)
        placed = len(self.store.placed_items(room.guild_id, room.user_id))
        embed = discord.Embed(
            title=room.name,
            description=f"{owner.mention} の部屋",
            color=0xE8A0B8,
        )
        embed.add_field(name="部屋レベル", value=f"**Lv.{room.level}**", inline=True)
        embed.add_field(name="家具", value=f"**{placed}** / {slot_limit(room.level)}", inline=True)
        embed.add_field(name="コイン", value=f"**{room.coins}**", inline=True)
        embed.add_field(name="訪問", value=f"**{visits}**", inline=True)
        embed.add_field(name="いいね", value=f"**{likes}**", inline=True)
        embed.add_field(name="公開", value=VISIBILITY.get(room.visibility, room.visibility), inline=True)
        wall_name = WALLPAPERS.get(room.wallpaper, {}).get("name", room.wallpaper)
        floor_name = FLOORS.get(room.floor, {}).get("name", room.floor)
        embed.add_field(name="壁紙", value=str(wall_name), inline=True)
        embed.add_field(name="床", value=str(floor_name), inline=True)
        if not visiting:
            seconds = int(room.vc_seconds)
            embed.set_footer(text=f"VC接続でコインが貯まります。次のコインまで {seconds}/60秒")
        embed.set_image(url="attachment://room.png")
        comments = self.store.recent_comments(room.guild_id, room.user_id)
        if comments:
            lines = [f"<@{visitor_id}> {body}" for visitor_id, body in comments]
            embed.add_field(name="コメント", value="\n".join(lines), inline=False)
        return embed

    async def handle_panel(self, interaction: discord.Interaction, action: str) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if action == "home":
            await self.show_home(interaction)
            return
        if action == "shop":
            await self.show_shop(interaction)
            return
        if action == "deco":
            await self.show_deco(interaction)
            return
        if action == "visit":
            await interaction.response.send_message(
                "訪問する人を選んでください。",
                view=VisitSelectView(self),
                ephemeral=True,
            )
            return
        if action == "gift":
            await self.show_gift(interaction)
            return
        if action == "pair":
            await self.show_pair(interaction)
            return
        if action == "gacha":
            await self.show_gacha(interaction)
            return
        if action == "login":
            await interaction.response.send_modal(HomepageLoginModal(self))
            return
        await self.show_coins(interaction)

    async def show_home(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        user = interaction.user
        if guild is None:
            return
        room = self.ensure(guild, user)
        image = self._room_image(guild, user, room)
        await interaction.response.send_message(
            embed=self.room_embed(user, room),
            file=room_file(image),
            view=HomeManageView(self, user.id),
            ephemeral=True,
        )

    async def show_shop(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        room = self.ensure(interaction.guild, interaction.user)
        grouped: dict[str, list[str]] = {key: [] for key in CATEGORIES}
        for info in shop_items().values():
            grouped.setdefault(str(info.get("category", "decor")), []).append(
                f"{info['name']}　**{info['price']}**コイン　{info['rarity']}"
            )
        blocks = []
        for key, label in CATEGORIES.items():
            if grouped.get(key):
                blocks.append(f"**{label}**\n" + "\n".join(grouped[key]))
        embed = discord.Embed(
            title="家具ショップ",
            description=f"所持コイン: **{room.coins}**\n種類を選んでから家具を買えます。\n\n" + "\n\n".join(blocks),
            color=0xE8A0B8,
        )
        await interaction.response.send_message(
            embed=embed,
            view=ShopView(self, interaction.user.id),
            ephemeral=True,
        )

    async def show_deco(self, interaction: discord.Interaction, pair: bool = False) -> None:
        if interaction.guild is None:
            return
        room = self.ensure(interaction.guild, interaction.user)
        bag = self.store.inventory(interaction.guild.id, interaction.user.id)
        if bag:
            owned = "、".join(f"{ITEMS[item_id]['name']}×{qty}" for item_id, qty in bag.items() if item_id in ITEMS)
        else:
            owned = "まだ家具を持っていません。ショップで買えます。"
        await interaction.response.send_message(
            f"模様替えできます。所持家具: {owned}\n置ける数: **{slot_limit(room.level)}**\nレイアウトを選ぶと、持っている家具で並べ替えます。",
            view=DecoView(
                self,
                interaction.user.id,
                pair=pair,
                extra_slots=list(
                    (
                        self.store.pair_placements(interaction.guild.id, interaction.user.id, get_partner(interaction.guild.id, interaction.user.id) or 0)
                        if pair
                        else self.store.placements(interaction.guild.id, interaction.user.id)
                    ).keys()
                ),
                owned=bag,
            ),
            ephemeral=True,
        )

    async def show_pair(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        partner_id = get_partner(interaction.guild.id, interaction.user.id)
        if partner_id is None:
            await interaction.response.send_message("ペアになるとペアルームが作れます。", ephemeral=True)
            return
        name, image = self._pair_image(interaction.guild, interaction.user.id, partner_id)
        embed = discord.Embed(
            title=name,
            description=f"{interaction.user.mention} と <@{partner_id}> の共同ルームです。",
            color=0xE8A0B8,
        )
        embed.set_image(url="attachment://room.png")
        await interaction.response.send_message(
            embed=embed,
            file=room_file(image),
            view=DecoView(
                self,
                interaction.user.id,
                pair=True,
                extra_slots=list(self.store.pair_placements(interaction.guild.id, interaction.user.id, partner_id).keys()),
                owned=self.store.inventory(interaction.guild.id, interaction.user.id),
            ),
            ephemeral=True,
        )

    async def show_gacha(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        room = self.ensure(interaction.guild, interaction.user)
        embed = discord.Embed(
            title="家具ガチャ",
            description=(
                f"所持コイン: **{room.coins}**\n"
                f"1回 **{GACHA_COST}**コイン　／　10回 **{GACHA_COST_10}**コイン\n"
                "N 70%　R 22%　SR 7%　SSR 1%\n"
                "SSRの家具はガチャだけで手に入ります。"
            ),
            color=0xE8A0B8,
        )
        await interaction.response.send_message(
            embed=embed,
            view=GachaView(self, interaction.user.id),
            ephemeral=True,
        )

    async def show_coins(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        room = self.ensure(interaction.guild, interaction.user)
        seconds = int(room.vc_seconds)
        await interaction.response.send_message(
            (
                f"所持コイン: **{room.coins}**\n"
                f"ボイスチャンネルにいると、1分ごとに **{COINS_PER_MINUTE}** コイン貯まります。\n"
                f"安い家具は約20分、ガチャ1回は約30分、高級家具は約5〜6時間で届きます。\n"
                f"次のコインまで **{seconds}/60秒**"
            ),
            ephemeral=True,
        )

    async def toggle_pet(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        room = self.ensure(interaction.guild, interaction.user)
        if room.level < 4:
            await interaction.response.send_message("ペット配置は部屋レベル4から使えます。", ephemeral=True)
            return
        pet = self.pets.get(interaction.guild.id, interaction.user.id)
        if pet is None:
            await interaction.response.send_message("先にペットを迎えてください。", ephemeral=True)
            return
        placed = not room.pet_placed
        self.store.update_room(interaction.guild.id, interaction.user.id, pet_placed=int(placed))
        await interaction.response.send_message(
            "ペットを部屋に置きました。" if placed else "ペットを部屋から戻しました。",
            ephemeral=True,
        )

    async def show_history(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        visits = self.store.recent_visits(interaction.guild.id, interaction.user.id)
        if not visits:
            await interaction.response.send_message("まだ訪問はありません。", ephemeral=True)
            return
        lines = [f"<@{visitor_id}>" for visitor_id, _created in visits]
        await interaction.response.send_message("最近の訪問\n" + "\n".join(lines), ephemeral=True)

    async def open_theme(self, interaction: discord.Interaction, pair: bool = False) -> None:
        await interaction.response.send_message(
            "テーマ、壁紙、床を選べます。壁紙と床は部屋レベル3から、高級な内装はレベル5からです。",
            view=ThemeSelectView(self, interaction.user.id, pair=pair),
            ephemeral=True,
        )

    async def show_gift(self, interaction: discord.Interaction, target: discord.abc.User | None = None) -> None:
        if interaction.guild is None:
            return
        self.ensure(interaction.guild, interaction.user)
        if target is None:
            await interaction.response.send_message(
                "プレゼントする人を選んでください。",
                view=GiftUserSelectView(self, interaction.user.id),
                ephemeral=True,
            )
            return
        await self.open_gift_item(interaction, target)

    async def open_gift_item(self, interaction: discord.Interaction, target: discord.abc.User) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if target.bot:
            await interaction.response.send_message("Botにはプレゼントできません。", ephemeral=True)
            return
        if target.id == interaction.user.id:
            await interaction.response.send_message("自分にはプレゼントできません。", ephemeral=True)
            return
        self.ensure(interaction.guild, target)
        owned = self.store.inventory(interaction.guild.id, interaction.user.id)
        if not owned:
            await interaction.response.send_message(
                "プレゼントできる家具がありません。置いている家具は先にしまってください。",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            f"{target.mention} にプレゼントする家具を選んでください。",
            view=GiftItemSelectView(self, interaction.user.id, target.id, owned),
            ephemeral=True,
        )

    async def visit_room(self, interaction: discord.Interaction, target: discord.abc.User) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("サーバー内でのみ使えます。", ephemeral=True)
            return
        if target.bot:
            await interaction.response.send_message("その部屋は訪問できません。", ephemeral=True)
            return
        member = interaction.guild.get_member(target.id) or target
        room = self.ensure(interaction.guild, member)
        if not self.can_visit(interaction.guild, target.id, interaction.user.id, room):
            await interaction.response.send_message("この部屋はいま訪問できません。", ephemeral=True)
            return
        self.store.add_visit(interaction.guild.id, target.id, interaction.user.id)
        room = self.store.get_room(interaction.guild.id, target.id) or room
        image = self._room_image(interaction.guild, member, room)
        await interaction.response.send_message(
            embed=self.room_embed(member, room, visiting=True),
            file=room_file(image),
            view=VisitActionView(self, target.id),
        )

    @app_commands.command(name="panel", description="マイルームのボタンを設置します")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("テキストチャンネルで設置してください。", ephemeral=True)
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("設置できるのは管理者だけです。", ephemeral=True)
            return
        await interaction.response.send_message("マイルームパネルを設置しました。", ephemeral=True)
        sent = await interaction.channel.send(embed=panel_embed(), view=panel_view())
        self.store.save_panel(interaction.guild.id, sent.channel.id, sent.id)

    @app_commands.command(name="sitepanel", description="ホームページのリンクパネルを設置します")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def sitepanel(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("テキストチャンネルで設置してください。", ephemeral=True)
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("設置できるのは管理者だけです。", ephemeral=True)
            return
        await interaction.response.send_message("ホームページのパネルを設置しました。", ephemeral=True)
        sent = await interaction.channel.send(embed=site_panel_embed(), view=site_panel_view())
        self.store.save_site_panel(interaction.guild.id, sent.channel.id, sent.id)

    @app_commands.command(name="home", description="自分のマイルームを見ます")
    @app_commands.guild_only()
    async def home(self, interaction: discord.Interaction) -> None:
        await self.show_home(interaction)

    async def show_site(self, interaction: discord.Interaction) -> None:
        homepage = homepage_url()
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="ホームページを開く", style=discord.ButtonStyle.link, url=homepage))
        await interaction.response.send_message(
            f"ホームページでもマイルームを使えます。\n{homepage}\n開いたらログインを押し、パネルのログイン確認に番号を入れてください。",
            view=view,
            ephemeral=True,
        )

    @app_commands.command(name="site", description="マイルームのホームページを開きます")
    @app_commands.guild_only()
    async def site(self, interaction: discord.Interaction) -> None:
        await self.show_site(interaction)

    @app_commands.command(name="coins", description="所持コインを見ます")
    @app_commands.guild_only()
    async def coins(self, interaction: discord.Interaction) -> None:
        await self.show_coins(interaction)

    @app_commands.command(name="visit", description="指定した人のマイルームに遊びに行きます")
    @app_commands.guild_only()
    @app_commands.describe(user="訪問する人")
    async def visit(self, interaction: discord.Interaction, user: discord.Member) -> None:
        await self.visit_room(interaction, user)

    @app_commands.command(name="gift", description="指定した人に家具をプレゼントします")
    @app_commands.guild_only()
    @app_commands.describe(user="プレゼントする人")
    async def gift(self, interaction: discord.Interaction, user: discord.Member) -> None:
        await self.show_gift(interaction, user)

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
    async def vc_coin_loop(self) -> None:
        try:
            now = time.time()
            elapsed = max(0.0, now - self._vc_tick)
            self._vc_tick = now
            if elapsed <= 0:
                return
            for guild in self.bot.guilds:
                for user_id in self._voice_user_ids(guild):
                    member = guild.get_member(user_id)
                    name = f"{member.display_name}の部屋" if member is not None else "マイルーム"
                    self.store.add_vc_rewards(guild.id, user_id, elapsed, name)
        except Exception:
            logger.exception("VCのコイン加算に失敗しました")

    @vc_coin_loop.before_loop
    async def before_vc_coin_loop(self) -> None:
        await self.bot.wait_until_ready()
        self._vc_tick = time.time()

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot:
            return
        self.store.ensure_room(member.guild.id, member.id, f"{member.display_name}の部屋")

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._restored:
            return
        self._restored = True
        for guild in self.bot.guilds:
            for member in guild.members:
                if member.bot:
                    continue
                self.store.ensure_room(guild.id, member.id, f"{member.display_name}の部屋")
            panel = self.store.get_panel(guild.id)
            if panel is not None:
                channel_id, message_id = panel
                channel = guild.get_channel(channel_id)
                if isinstance(channel, (discord.TextChannel, discord.Thread)):
                    try:
                        message = await channel.fetch_message(message_id)
                        await message.edit(embed=panel_embed(), view=panel_view())
                    except discord.HTTPException:
                        logger.warning("マイルームパネルを復元できませんでした guild=%s", guild.id)
            site_panel = self.store.get_site_panel(guild.id)
            if site_panel is None:
                continue
            channel_id, message_id = site_panel
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                continue
            try:
                message = await channel.fetch_message(message_id)
                await message.edit(embed=site_panel_embed(), view=site_panel_view())
            except discord.HTTPException:
                logger.warning("ホームページパネルを復元できませんでした guild=%s", guild.id)


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(MyRoomPanelButton)
    await bot.add_cog(MyRoomCog(bot))
