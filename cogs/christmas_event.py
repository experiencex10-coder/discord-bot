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
    XmasDrop,
    render_xmas_raid_scene,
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


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChristmasEventCog(bot))
