"""クリスマス限定イベント Cog（`/xmas gift`, `/xmas gacha`, `/xmas raid`）。"""

from __future__ import annotations

import asyncio
import io
import logging
import random
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.christmas_event import (
    BOSS_NAME,
    GACHA_COST,
    ChristmasEventStore,
    RaidState,
    TreeState,
    XmasDrop,
    render_snowfall_banner_gif,
    render_xmas_raid_scene,
    render_xmas_tree_gif,
    roll_xmas_present,
)
from utils.minecraft import MC_MATERIALS, MinecraftStore
from utils.myroom import RoomStore
from utils.pet_adventure import compute_combat_stats
from utils.pet_jobs import job_level_progress
from utils.pets import PET_ACCESSORIES, PetStore

logger = logging.getLogger("discord_bot.christmas_event")
RAID_COOLDOWN_SEC = 10.0


def _raid_filename(raid: RaidState) -> str:
    return f"xmas_raid_{raid.raid_id}_{raid.boss_hp}_{int(time.time() * 1000) % 100000}.png"


def _tree_filename(tree: TreeState) -> str:
    return f"xmas_tree_lv{tree.level}_{tree.ornaments}_{tree.snow_power}_{int(time.time() * 1000) % 100000}.gif"


class XmasTreeView(discord.ui.View):
    """サーバーみんなで育てる動く雪降りクリスマスツリーの操作ボタン。"""

    def __init__(self, cog: ChristmasEventCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="オーナメントを飾る", style=discord.ButtonStyle.success, emoji="🎄", custom_id="xmas:tree:decorate")
    async def decorate_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.handle_tree_action(interaction, snow_only=False)

    @discord.ui.button(label="雪を降らせる", style=discord.ButtonStyle.primary, emoji="❄️", custom_id="xmas:tree:snow")
    async def snow_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.handle_tree_action(interaction, snow_only=True)

    @discord.ui.button(label="ツリー下のプレゼント", style=discord.ButtonStyle.danger, emoji="🎁", custom_id="xmas:tree:gift")
    async def gift_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.handle_tree_gift(interaction)


class XmasSnowOffView(discord.ui.View):
    """雪景色GIFメッセージに付属するワンクリックOFF（削除）ボタン（Bot再起動後も動作）。"""

    def __init__(self, cog: ChristmasEventCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="雪景色GIFをOFF（消す）", style=discord.ButtonStyle.secondary, emoji="☀️", custom_id="xmas:snow:gif_off")
    async def off_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None or interaction.message is None:
            return
        self.cog.store.remove_snow_message(interaction.guild.id, interaction.message.channel.id, interaction.message.id)
        try:
            await interaction.message.delete()
            await interaction.response.send_message("☀️ 雪景色GIFをOFFにしました。", ephemeral=True)
        except (discord.Forbidden, discord.HTTPException):
            await interaction.response.send_message("⚠️ メッセージを削除できませんでした。", ephemeral=True)


class XmasGiftView(discord.ui.View):
    """プレゼント開封後のサンタガチャ連打＆装飾品装着ボタン。"""

    def __init__(self, cog: ChristmasEventCog, owner_id: int, won_accessory: str | None = None) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.owner_id = owner_id
        self.won_accessory = won_accessory

        gacha_btn = discord.ui.Button(
            label=f"サンタガチャを回す（{GACHA_COST}コイン）",
            style=discord.ButtonStyle.danger,
            emoji="🎅",
        )
        gacha_btn.callback = self._on_gacha
        self.add_item(gacha_btn)

        if won_accessory and won_accessory in PET_ACCESSORIES:
            acc = PET_ACCESSORIES[won_accessory]
            equip_btn = discord.ui.Button(
                label=f"{acc['name']}をペットに装備する",
                style=discord.ButtonStyle.success,
                emoji=str(acc["emoji"]),
            )
            equip_btn.callback = self._on_equip
            self.add_item(equip_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("本人のみ操作できます。自分の `/xmas gift` または `/xmas gacha` を使ってください。", ephemeral=True)
            return False
        return True

    async def _on_gacha(self, interaction: discord.Interaction) -> None:
        await self.cog.handle_gacha(interaction, self.owner_id, from_button=True)

    async def _on_equip(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not self.won_accessory:
            return
        pstore = self.cog._pet_store()
        pet = pstore.get(interaction.guild.id, self.owner_id)
        if pet is None:
            await interaction.response.send_message("先に `/pet adopt` でペットを迎えてください！", ephemeral=True)
            return
        pstore.set_accessory(interaction.guild.id, self.owner_id, self.won_accessory)
        acc = PET_ACCESSORIES[self.won_accessory]
        await interaction.response.send_message(
            f"✨ **{pet.name}** に **{acc['emoji']} {acc['name']}** を装備しました！（`/pet status` や `/mc play` で確認できます）",
            ephemeral=True,
        )


class XmasRaidView(discord.ui.View):
    """聖夜の氷龍ホーリー・スノードラゴン サーバー協力レイド操作パネル。"""

    def __init__(self, cog: ChristmasEventCog, raid_id: int, defeated: bool = False) -> None:
        super().__init__(timeout=900)
        self.cog = cog
        self.raid_id = raid_id
        if defeated:
            for c in self.children:
                if isinstance(c, discord.ui.Button) and c.label != "貢献ランキング":
                    c.disabled = True

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        logger.exception("クリスマスレイドUIエラー (item=%s)", item, exc_info=error)
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message("操作中にエラーが発生しました。もう一度お試しください。", ephemeral=True)
            else:
                await interaction.followup.send("操作中にエラーが発生しました。", ephemeral=True)
        except discord.HTTPException:
            pass

    @discord.ui.button(label="ペットと攻撃する", style=discord.ButtonStyle.danger, emoji="⚔️")
    async def attack_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.handle_raid_attack(interaction, self.raid_id, boost=False)

    @discord.ui.button(label="聖夜の星光必殺技", style=discord.ButtonStyle.primary, emoji="❄️")
    async def skill_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.handle_raid_attack(interaction, self.raid_id, boost=True)

    @discord.ui.button(label="貢献ランキング", style=discord.ButtonStyle.secondary, emoji="🏆")
    async def rank_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        ranking = self.cog.store.get_ranking(self.raid_id, 15)
        if not ranking:
            await interaction.response.send_message("まだ攻撃したメンバーがいません！最初の一撃を放とう！", ephemeral=True)
            return
        lines = [
            f"`{idx}位` **{name}** — **{dmg:,}** ダメージ（{hits}回）"
            for idx, (_uid, name, dmg, hits) in enumerate(ranking, 1)
        ]
        embed = discord.Embed(
            title=f"🏆 {BOSS_NAME} 貢献ランキング",
            description="\n".join(lines),
            color=0x5DADE2,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


class ChristmasEventCog(
    commands.GroupCog,
    group_name="xmas",
    group_description="クリスマス限定イベント（プレゼント開封・サンタガチャ・聖夜の氷龍レイド）",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self.store = ChristmasEventStore()
        self._fallback_room: RoomStore | None = None
        self._fallback_pet: PetStore | None = None
        self._fallback_mc: MinecraftStore | None = None
        self._raid_cd: dict[tuple[int, int], float] = {}
        self._tree_cd: dict[tuple[int, int], float] = {}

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

    def _inc_achieve(self, guild_id: int, user_id: int, key: str, amount: int = 1) -> None:
        cog = self.bot.get_cog("AchievementsCog")
        if cog is not None and hasattr(cog, "store"):
            cog.store.increment(guild_id, user_id, key, amount)

    async def cog_unload(self) -> None:
        self.store.close()
        if self._fallback_room is not None:
            self._fallback_room.close()
        if self._fallback_pet is not None:
            self._fallback_pet.close()
        if self._fallback_mc is not None:
            self._fallback_mc.close()

    def _grant_prize(self, guild_id: int, user_id: int, prize: XmasDrop) -> list[str]:
        bal = self._room_store().add_coins(guild_id, user_id, prize.coins)
        lines = [
            f"### {prize.emoji} `[{prize.rarity}]` **{prize.title}**",
            f"🪙 マイルームコイン **+{prize.coins}**（所持 **{bal}**）",
        ]
        if prize.mc_ore and prize.mc_qty > 0:
            self._mc_store().add_material(guild_id, user_id, prize.mc_ore, prize.mc_qty)
            m = MC_MATERIALS.get(prize.mc_ore, {"emoji": "📦", "name": prize.mc_ore})
            lines.append(f"{m['emoji']} マイクラ素材: **{m['name']} ×{prize.mc_qty}**")

        pstore = self._pet_store()
        pet = pstore.get(guild_id, user_id)
        if pet is not None:
            updated, old_lv, new_lv = pstore.apply_adventure_result(
                guild_id, user_id, xp_gain=prize.pet_xp, food_gain=prize.food
            )
            p_line = f"🐾 **{pet.name}**: 成長 **+{prize.pet_xp}** / 🍖 エサ **+{prize.food}**"
            if updated and new_lv > old_lv:
                p_line += f" 🎉 **Lv.{new_lv} に成長！**"
            lines.append(p_line)
        else:
            lines.append("🐾 `/pet adopt` でペットを迎えるとエサ・成長・サンタ帽も使えます！")

        if prize.accessory_key and prize.accessory_key in PET_ACCESSORIES:
            acc = PET_ACCESSORIES[prize.accessory_key]
            lines.append(
                f"✨ **クリスマス限定着せ替え解放！** {acc['emoji']} **{acc['name']}**（下のボタンまたは `/pet accessory` で装備できます！）"
            )
        self._inc_achieve(guild_id, user_id, "xmas_gifts", 1)
        return lines

    async def handle_gacha(self, interaction: discord.Interaction, user_id: int, *, from_button: bool = False) -> None:
        if interaction.guild is None:
            return
        gid = interaction.guild.id
        ok, bal = self._room_store().deduct_coins(gid, user_id, GACHA_COST)
        if not ok:
            await interaction.response.send_message(
                f"🎅 サンタガチャには **{GACHA_COST} コイン** 必要です（現在所持: **{bal}** コイン）。",
                ephemeral=True,
            )
            return
        prize = roll_xmas_present()
        lines = self._grant_prize(gid, user_id, prize)
        color = {"SSR": 0xFF3B5C, "SR": 0xFFD700, "R": 0x2ECC71, "N": 0x5DADE2}.get(prize.rarity, 0xE74C3C)
        embed = discord.Embed(
            title=f"🎅 クリスマス・サンタガチャ結果 — {interaction.user.display_name}",
            description="\n".join(lines),
            color=color,
        )
        view = XmasGiftView(self, user_id, won_accessory=prize.accessory_key)
        if from_button:
            await interaction.response.edit_message(embed=embed, view=view)
        else:
            await interaction.response.send_message(embed=embed, view=view)

    async def _render_raid_payload(self, raid: RaidState, extra_note: str | None = None) -> tuple[discord.Embed, discord.File]:
        ranking = self.store.get_ranking(raid.raid_id, 10)
        png = await asyncio.to_thread(render_xmas_raid_scene, raid, ranking)
        fname = _raid_filename(raid)
        file = discord.File(io.BytesIO(png), filename=fname)

        desc_lines = [raid.last_log]
        if extra_note:
            desc_lines.append("")
            desc_lines.append(extra_note)
        embed = discord.Embed(
            title=f"❄️ クリスマス限定レイド — {BOSS_NAME}",
            description="\n".join(desc_lines),
            color=0x2ECC71 if raid.defeated else 0x5DADE2,
        )
        embed.add_field(name="❤️ ボス残りHP", value=f"**{raid.boss_hp:,} / {raid.max_hp:,}**", inline=True)
        embed.add_field(name="👥 参加ハンター", value=f"**{len(ranking)} 人**", inline=True)
        embed.set_image(url=f"attachment://{fname}")
        embed.set_footer(text="討伐で参加者全員にコイン・ペット成長＆エサ・マイクラダイヤ・限定称号を配布！")
        return embed, file

    async def handle_raid_attack(self, interaction: discord.Interaction, raid_id: int, *, boost: bool) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        raid = self.store.get_raid(raid_id)
        if raid is None or raid.defeated:
            await interaction.response.send_message("このホーリー・スノードラゴンはすでに討伐されました！`/xmas raid` で新たに召喚できます。", ephemeral=True)
            return

        now = time.monotonic()
        left = RAID_COOLDOWN_SEC - (now - self._raid_cd.get((gid, uid), 0.0))
        if left > 0:
            await interaction.response.send_message(f"❄️ 次の攻撃まであと **{left:.1f}秒** 待ってください。", ephemeral=True)
            return
        self._raid_cd[(gid, uid)] = now
        await interaction.response.defer()

        pstore = self._pet_store()
        pet = pstore.get(gid, uid)
        if pet is not None:
            jkey, jxp = pstore.get_job(gid, uid, species=pet.species)
            jlv, _, _ = job_level_progress(jxp)
            eq = pstore.get_equipped(gid, uid)
            stats = compute_combat_stats(pet, equipped_key=eq, job_key=jkey, job_level=jlv)
            base = stats.atk * (1.85 if boost else 1.25)
            crit = 1.45 if random.random() < (0.25 if boost else 0.15) else 1.0
            dmg = max(80, int(round(base * crit * random.uniform(0.92, 1.15))))
            skill_txt = f"『{stats.skill_name}』" if boost else "の攻撃"
            log_text = f"{interaction.user.display_name} & {pet.name}{skill_txt}！ {dmg}ダメージ！" + ("（会心！）" if crit > 1.0 else "")
            pstore.apply_adventure_result(gid, uid, xp_gain=1, food_gain=0, energy_cost=2.0)
            pstore.add_job_xp(gid, uid, 18, species=pet.species)
        else:
            dmg = random.randint(120, 220) if boost else random.randint(80, 150)
            log_text = f"{interaction.user.display_name} の聖夜の星光攻撃！ {dmg}ダメージ！"

        updated, defeated_now = self.store.apply_damage(raid_id, uid, interaction.user.display_name, dmg, log_text)
        if updated is None:
            await interaction.followup.send("すでに討伐完了しています！", ephemeral=True)
            return

        extra_note = None
        if defeated_now:
            participants = self.store.get_ranking(raid_id, 50)
            rstore = self._room_store()
            mstore = self._mc_store()
            for rank_idx, (p_uid, _pname, _pdmg, _phits) in enumerate(participants, 1):
                coin_bonus = 600 if rank_idx == 1 else (450 if rank_idx <= 3 else 350)
                rstore.add_coins(gid, p_uid, coin_bonus)
                mstore.add_material(gid, p_uid, "diamond", 3)
                if pstore.get(gid, p_uid) is not None:
                    pstore.apply_adventure_result(gid, p_uid, xp_gain=8, food_gain=5)
                self._inc_achieve(gid, p_uid, "xmas_dragon_kills", 1)
            extra_note = (
                f"🎉 **祝・{BOSS_NAME} 討伐達成！！**\n"
                f"参加者全員（**{len(participants)}人**）に **マイルームコイン+350〜600 / ペット成長+8＆エサ+5 / マイクラダイヤ×3 / 限定称号『ホーリードラゴンスレイヤー』** を配布しました！\n"
                "メリークリスマス！🎄✨"
            )

        embed, file = await self._render_raid_payload(updated, extra_note=extra_note)
        await interaction.edit_original_response(
            embed=embed,
            attachments=[file],
            view=XmasRaidView(self, updated.raid_id, defeated=updated.defeated),
        )

    @app_commands.command(name="gift", description="1日1回無料のクリスマスプレゼントを開封します（限定サンタ帽・トナカイ装飾あり）")
    @app_commands.guild_only()
    async def gift(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        ok, total = self.store.claim_daily_gift(gid, uid)
        if not ok:
            embed = discord.Embed(
                title="🎁 本日の無料クリスマスプレゼントは開封済みです！",
                description=(
                    f"これまでの開封回数: **{total}回**\n"
                    f"下のボタンから **サンタガチャ（{GACHA_COST}コイン）** を回して限定サンタ帽＆トナカイカチューシャを狙えます！"
                ),
                color=0xE74C3C,
            )
            await interaction.response.send_message(embed=embed, view=XmasGiftView(self, uid), ephemeral=True)
            return

        prize = roll_xmas_present()
        lines = self._grant_prize(gid, uid, prize)
        embed = discord.Embed(
            title=f"🎄 メリークリスマス！プレゼント開封 — {interaction.user.display_name}",
            description="\n".join(lines),
            color=0xE74C3C,
        )
        embed.set_footer(text=f"プレゼント開封累計: {total}回 | 100コインでサンタガチャも回せます！")
        await interaction.response.send_message(
            embed=embed,
            view=XmasGiftView(self, uid, won_accessory=prize.accessory_key),
        )

    @app_commands.command(name="gacha", description="100コインでクリスマス限定サンタガチャを回します")
    @app_commands.guild_only()
    async def gacha(self, interaction: discord.Interaction) -> None:
        await self.handle_gacha(interaction, interaction.user.id, from_button=False)

    @app_commands.command(name="raid", description="クリスマス限定レイドボス『ホーリー・スノードラゴン』を召喚・表示します")
    @app_commands.guild_only()
    async def raid(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        await interaction.response.defer()
        raid_state, created = self.store.get_or_create_raid(interaction.guild.id)
        note = "❄️ **新たな聖夜の氷龍が出現しました！** みんなでボタンを連打して討伐しよう！" if created else None
        embed, file = await self._render_raid_payload(raid_state, extra_note=note)
        await interaction.followup.send(
            embed=embed,
            file=file,
            view=XmasRaidView(self, raid_state.raid_id, defeated=raid_state.defeated),
        )

    async def _render_tree_payload(self, tree: TreeState) -> tuple[discord.Embed, discord.File]:
        gif_bytes = await asyncio.to_thread(render_xmas_tree_gif, tree)
        fname = _tree_filename(tree)
        file = discord.File(io.BytesIO(gif_bytes), filename=fname)
        next_req = {1: 5, 2: 15, 3: 30, 4: 50, 5: None}[tree.level]
        prog = f"次の進化まであと **{max(0, next_req - tree.ornaments)}個**" if next_req else "👑 **最大レベル達成！**"
        embed = discord.Embed(
            title=f"🎄 サーバークリスマスツリー — Lv.{tree.level} {tree.stage_name}",
            description=(
                f"{tree.last_log}\n\n"
                f"✨ オーナメント: **{tree.ornaments}個**（{prog}）\n"
                f"❄️ 雪の強さ: **Lv.{tree.snow_power} / 10**\n"
                "🎁 ツリーが **Lv.3以上** になると、下のボタンから全員プレゼントを受け取れます！"
            ),
            color=0x2ECC71 if tree.level < 5 else 0xFFD700,
        )
        embed.set_image(url=f"attachment://{fname}")
        embed.set_footer(text="ボタンを押すと雪が舞うツリーがリアルタイムに進化します！")
        return embed, file

    async def handle_tree_action(self, interaction: discord.Interaction, *, snow_only: bool) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        now = time.monotonic()
        left = 15.0 - (now - self._tree_cd.get((gid, uid), 0.0))
        if left > 0:
            await interaction.response.send_message(f"🎄 あと **{left:.1f}秒** 待ってからもう一度押してください！", ephemeral=True)
            return
        self._tree_cd[(gid, uid)] = now
        await interaction.response.defer()

        tree = self.store.decorate_tree(gid, uid, interaction.user.display_name, snow_only=snow_only)
        coin_gain = 10 if snow_only else 20
        self._room_store().add_coins(gid, uid, coin_gain)
        if not snow_only and self._pet_store().get(gid, uid) is not None:
            self._pet_store().apply_adventure_result(gid, uid, xp_gain=1, food_gain=0)

        embed, file = await self._render_tree_payload(tree)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=XmasTreeView(self))

    async def handle_tree_gift(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        tree = self.store.get_tree(gid)
        if tree.level < 3:
            await interaction.response.send_message(
                f"🎁 ツリー下のプレゼントは **Lv.3（オーナメント15個）** で解放されます！（現在 {tree.ornaments}/15個）",
                ephemeral=True,
            )
            return
        if not self.store.claim_tree_gift(gid, uid):
            await interaction.response.send_message("🎁 ツリー下の特別プレゼントはすでに受取済みです！メリークリスマス！🎄", ephemeral=True)
            return
        bal = self._room_store().add_coins(gid, uid, 300)
        self._mc_store().add_material(gid, uid, "diamond", 2)
        pstore = self._pet_store()
        if pstore.get(gid, uid) is not None:
            pstore.apply_adventure_result(gid, uid, xp_gain=5, food_gain=3)
        await interaction.response.send_message(
            f"🎁 **クリスマスツリーからの特別プレゼントを受け取りました！**\n"
            f"🪙 マイルームコイン **+300**（所持 {bal}） / 💎 マイクラダイヤ **×2** / 🐾 ペット成長 **+5**＆エサ **+3**！",
            ephemeral=True,
        )

    @app_commands.command(name="tree", description="雪が舞い降りるサーバークリスマスツリーを設置します（みんなで飾って進化！）")
    @app_commands.guild_only()
    async def tree(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        await interaction.response.defer()
        t = self.store.get_tree(interaction.guild.id)
        embed, file = await self._render_tree_payload(t)
        await interaction.followup.send(embed=embed, file=file, view=XmasTreeView(self))

    async def _delete_snow_messages(self, guild: discord.Guild, channel_id: int | None = None) -> int:
        targets = self.store.pop_snow_messages(guild.id, channel_id)
        deleted = 0
        for cid, mid in targets:
            ch = guild.get_channel(cid)
            if isinstance(ch, (discord.TextChannel, discord.Thread)):
                try:
                    msg = await ch.fetch_message(mid)
                    await msg.delete()
                    deleted += 1
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass
        return deleted

    @app_commands.command(name="snow", description="雪景色GIFの表示ON/OFFやサーバー全体スノーモードを切り替えます")
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="❄️ 雪景色GIF ON（このチャンネルに表示）", value="gif_on"),
            app_commands.Choice(name="☀️ 雪景色GIF OFF（このチャンネルの雪GIFを削除）", value="gif_off"),
            app_commands.Choice(name="🌨️ サーバー全体スノーモード ON（管理者：全チャンネル名に❄️＋雪GIF）", value="on"),
            app_commands.Choice(name="🌤️ サーバー全体スノーモード OFF（管理者：全チャンネル名復元＋雪GIF削除）", value="off"),
        ]
    )
    @app_commands.guild_only()
    async def snow(self, interaction: discord.Interaction, mode: app_commands.Choice[str]) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return
        guild = interaction.guild

        if mode.value == "gif_on":
            await interaction.response.defer()
            gif_bytes = await asyncio.to_thread(render_snowfall_banner_gif, guild.name)
            file = discord.File(io.BytesIO(gif_bytes), filename=f"xmas_snow_{int(time.time() * 1000) % 100000}.gif")
            embed = discord.Embed(
                title=f"❄️ {guild.name} に聖夜の雪が舞い降りました…",
                description="白い雪がサーバー中を優しく包み込んでいます。下のボタンまたは `/xmas snow mode:雪景色GIF OFF` でいつでも消せます。",
                color=0xAED6F1,
            )
            embed.set_image(url=f"attachment://{file.filename}")
            sent = await interaction.followup.send(embed=embed, file=file, view=XmasSnowOffView(self), wait=True)
            self.store.add_snow_message(guild.id, sent.channel.id, sent.id)
            return

        if mode.value == "gif_off":
            await interaction.response.defer(ephemeral=True)
            cid = interaction.channel.id if interaction.channel else None
            deleted = await self._delete_snow_messages(guild, channel_id=cid)
            if deleted > 0:
                await interaction.followup.send(f"☀️ このチャンネルの雪景色GIF（**{deleted}件**）をOFFにして削除しました。", ephemeral=True)
            else:
                await interaction.followup.send("ℹ️ このチャンネルに表示中の雪景色GIFはありません。", ephemeral=True)
            return

        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message("❌ サーバー全体スノーモードの切替は「チャンネルの管理」権限が必要です。", ephemeral=True)
            return

        await interaction.response.defer()
        if mode.value == "on":
            changed = 0
            for ch in guild.channels:
                if isinstance(ch, (discord.TextChannel, discord.VoiceChannel, discord.CategoryChannel)):
                    if ch.name.startswith("❄️"):
                        continue
                    self.store.save_snow_channel(guild.id, ch.id, ch.name)
                    try:
                        await ch.edit(name=f"❄️{ch.name}"[:100], reason="クリスマス雪演出 ON")
                        changed += 1
                        await asyncio.sleep(0.35)
                    except (discord.Forbidden, discord.HTTPException):
                        pass
            try:
                await self.bot.change_presence(activity=discord.Game(name="❄️ 聖夜の雪が降っています | /xmas tree"))
            except Exception:
                pass
            gif_bytes = await asyncio.to_thread(render_snowfall_banner_gif, guild.name)
            file = discord.File(io.BytesIO(gif_bytes), filename=f"xmas_snow_on_{int(time.time() * 1000) % 100000}.gif")
            embed = discord.Embed(
                title="🌨️ サーバー全体スノーモード ON！",
                description=(
                    f"**{changed} 個のチャンネル** に ❄️ の雪を降らせました！\n"
                    "クリスマスが終わったら `/xmas snow mode:サーバー全体スノーモード OFF` でチャンネル名復元＆雪景色GIFを一括削除できます。"
                ),
                color=0x85C1E9,
            )
            embed.set_image(url=f"attachment://{file.filename}")
            sent = await interaction.followup.send(embed=embed, file=file, view=XmasSnowOffView(self), wait=True)
            self.store.add_snow_message(guild.id, sent.channel.id, sent.id)
        else:
            saved = self.store.pop_snow_channels(guild.id)
            restored = 0
            for cid, orig_name in saved:
                ch = guild.get_channel(cid)
                if ch is not None and ch.name != orig_name:
                    try:
                        await ch.edit(name=orig_name, reason="クリスマス雪演出 OFF（元の名前に復元）")
                        restored += 1
                        await asyncio.sleep(0.35)
                    except (discord.Forbidden, discord.HTTPException):
                        pass
            deleted_gifs = await self._delete_snow_messages(guild, channel_id=None)
            try:
                await self.bot.change_presence(activity=discord.Game(name="サーバー管理 | /room_panel"))
            except Exception:
                pass
            await interaction.followup.send(
                f"☀️ サーバー全体スノーモードを OFF にしました！（チャンネル名 **{restored}個** 復元 / 雪景色GIF **{deleted_gifs}件** 削除）"
            )


async def setup(bot: commands.Bot) -> None:
    cog = ChristmasEventCog(bot)
    bot.add_view(XmasTreeView(cog))
    bot.add_view(XmasSnowOffView(cog))
    await bot.add_cog(cog)
