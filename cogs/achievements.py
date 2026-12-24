"""実績（トロフィー）＆称号システム Cog。"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from utils.achievements import ACHIEVEMENT_MAP, ACHIEVEMENTS, AchievementDef, AchievementStore
from utils.minecraft import PICKAXES


class TitleSelectView(discord.ui.View):
    def __init__(self, cog: AchievementsCog, owner_id: int, unlocked: list[AchievementDef]) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.owner_id = owner_id
        options = [
            discord.SelectOption(
                label="称号を外す",
                value="__none__",
                emoji="🚫",
                description="装備中の称号を解除します",
            )
        ]
        for ach in unlocked[:24]:
            options.append(
                discord.SelectOption(
                    label=f"『{ach.title_text}』",
                    value=ach.key,
                    emoji=ach.emoji,
                    description=f"実績: {ach.name}"[:100],
                )
            )
        select = discord.ui.Select(placeholder="装備する称号を選んでください", options=options)
        select.callback = self._on_select
        self.add_item(select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("本人のみ変更できます。", ephemeral=True)
            return False
        return True

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        val = interaction.data["values"][0]  # type: ignore[index]
        if val == "__none__":
            self.cog.store.set_title(interaction.guild.id, self.owner_id, None)
            await interaction.response.send_message("称号を外しました。", ephemeral=True)
            return
        ach = ACHIEVEMENT_MAP.get(val)
        if ach is None:
            return
        self.cog.store.set_title(interaction.guild.id, self.owner_id, ach.key)
        await interaction.response.send_message(
            f"🏅 称号を **{ach.emoji}『{ach.title_text}』** に変更しました！",
            ephemeral=True,
        )


class AchievementsCog(
    commands.GroupCog,
    group_name="achieve",
    group_description="実績（トロフィー）と称号の確認・装備",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self.store = AchievementStore()

    async def cog_unload(self) -> None:
        self.store.close()

    def evaluate_unlocked(self, guild_id: int, user_id: int) -> set[str]:
        """各機能（ペット・マイクラ・釣り・農園・カジノ・デイリー・マイルーム）の記録から実績を自動判定。"""
        unlocked: set[str] = set()

        pet_cog = self.bot.get_cog("PetCog")
        if pet_cog is not None and hasattr(pet_cog, "store"):
            pstore = pet_cog.store
            pet = pstore.get(guild_id, user_id)
            if pet is not None:
                unlocked.add("pet_adopt")
                if pet.level >= 20:
                    unlocked.add("pet_lv20")
                if pet.level >= 50:
                    unlocked.add("pet_lv50")
            rec = pstore.get_record(guild_id, user_id)
            if rec.battle_wins >= 5:
                unlocked.add("pet_pvp_5")

        mc_cog = self.bot.get_cog("MinecraftCog")
        if mc_cog is not None and hasattr(mc_cog, "store"):
            prof = mc_cog.store.get_profile(guild_id, user_id)
            if prof.mines_total >= 10:
                unlocked.add("mc_mine_10")
            if int(PICKAXES[prof.pickaxe]["tier"]) >= 4:
                unlocked.add("mc_diamond")
            if prof.dragons_killed >= 1:
                unlocked.add("mc_dragon")

        fish_cog = self.bot.get_cog("FishingCog")
        if fish_cog is not None and hasattr(fish_cog, "store"):
            total_f, has_ssr = fish_cog.store.get_achieve_stats(guild_id, user_id)
            if total_f >= 10:
                unlocked.add("fish_10")
            if has_ssr:
                unlocked.add("fish_ssr")

        farm_cog = self.bot.get_cog("FarmCog")
        if farm_cog is not None and hasattr(farm_cog, "store"):
            if farm_cog.store.get_harvest_count(guild_id, user_id) >= 10:
                unlocked.add("farm_10")

        if self.store.get_counter(guild_id, user_id, "casino_wins") >= 5:
            unlocked.add("casino_win")
        if self.store.get_counter(guild_id, user_id, "xmas_gifts") >= 1:
            unlocked.add("xmas_gift")
        if self.store.get_counter(guild_id, user_id, "xmas_dragon_kills") >= 1:
            unlocked.add("xmas_dragon")

        daily_cog = self.bot.get_cog("DailyCog")
        if daily_cog is not None and hasattr(daily_cog, "store"):
            _streak, _total, best = daily_cog.store.get_stats(guild_id, user_id)
            if best >= 7:
                unlocked.add("daily_7")

        social_cog = self.bot.get_cog("RoomSocialCog")
        if social_cog is not None and hasattr(social_cog, "store"):
            if social_cog.store.get_likes_received(guild_id, user_id) >= 5:
                unlocked.add("room_like_5")

        room_cog = self.bot.get_cog("MyRoomCog")
        if room_cog is not None and hasattr(room_cog, "store"):
            room = room_cog.store.get_room(guild_id, user_id)
            if room is not None and room.coins >= 1000:
                unlocked.add("rich_1000")

        return unlocked

    @app_commands.command(name="list", description="自分の実績（トロフィー）一覧と達成率を確認します")
    @app_commands.guild_only()
    async def list_cmd(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        unlocked = self.evaluate_unlocked(gid, uid)
        equipped = self.store.get_title(gid, uid)

        lines: list[str] = []
        for ach in ACHIEVEMENTS:
            mark = "✅" if ach.key in unlocked else "⬜"
            lines.append(f"{mark} {ach.emoji} **{ach.name}**（称号：`{ach.title_text}`）— {ach.desc}")

        embed = discord.Embed(
            title=f"🏅 実績トロフィー（{len(unlocked)}/{len(ACHIEVEMENTS)} 達成）",
            description="\n".join(lines),
            color=0xF5B041,
        )
        embed.set_footer(
            text=f"装備中の称号: {equipped.emoji}『{equipped.title_text}』"
            if equipped
            else "装備中の称号: なし（/achieve title で装備）"
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="title", description="解除済み実績の称号を装備・変更します")
    @app_commands.guild_only()
    async def title_cmd(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        unlocked_keys = self.evaluate_unlocked(gid, uid)
        unlocked_defs = [a for a in ACHIEVEMENTS if a.key in unlocked_keys]
        if not unlocked_defs:
            await interaction.response.send_message(
                "まだ解除済みの実績がありません。ペット・マイクラ・釣り・デイリーなどで遊んで解除しよう！",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "🏅 装備したい称号を選んでください：",
            view=TitleSelectView(self, uid, unlocked_defs),
            ephemeral=True,
        )

    @app_commands.command(name="profile", description="メンバーの称号とトロフィー獲得数を確認します")
    @app_commands.guild_only()
    async def profile_cmd(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ) -> None:
        if interaction.guild is None:
            return
        target = member or interaction.user
        unlocked_keys = self.evaluate_unlocked(interaction.guild.id, target.id)
        equipped = self.store.get_title(interaction.guild.id, target.id)
        badges = " ".join(a.emoji for a in ACHIEVEMENTS if a.key in unlocked_keys) or "まだありません"
        embed = discord.Embed(
            title=f"🏅 {target.display_name} の実績プロフィール",
            color=0xF5B041,
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(
            name="🎖️ 装備中の称号",
            value=f"**{equipped.emoji}『{equipped.title_text}』**" if equipped else "未装備",
            inline=True,
        )
        embed.add_field(
            name="🏆 獲得トロフィー",
            value=f"**{len(unlocked_keys)} / {len(ACHIEVEMENTS)}**",
            inline=True,
        )
        embed.add_field(name="✨ 獲得バッジ", value=badges, inline=False)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AchievementsCog(bot))
