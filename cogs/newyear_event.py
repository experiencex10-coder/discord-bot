"""年末年始イベント Cog（/newyear card・otoshidama・board・countdown）。"""

from __future__ import annotations

import asyncio
import io
import logging
import random
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils.myroom import RoomStore
from utils.newyear_event import (
    JST,
    NewYearStore,
    current_event_year,
    next_new_year_jst,
    render_happy_newyear_banner,
    render_newyear_card,
)
from utils.pets import PetStore

logger = logging.getLogger("discord_bot")

CARD_STYLE_CHOICES = [
    app_commands.Choice(name="✨ 今年もありがとうカード（夜空×金）", value="thanks"),
    app_commands.Choice(name="🎍 謹賀新年・年賀状カード（紅白×金）", value="nengajo"),
]


class NewYearBoardModal(discord.ui.Modal, title="🎍 今年のありがとう＆来年の抱負"):
    thanks = discord.ui.TextInput(
        label="今年の「ありがとう」・思い出",
        style=discord.TextStyle.paragraph,
        placeholder="例：今年もたくさん通話してくれてありがとう！すごく楽しい1年でした！",
        max_length=400,
        required=True,
    )
    resolution = discord.ui.TextInput(
        label="来年の抱負・みんなへひとこと",
        style=discord.TextStyle.paragraph,
        placeholder="例：来年もいっぱいゲームや雑談しようね！よろしくお願いします！",
        max_length=400,
        required=True,
    )

    def __init__(self, cog: NewYearEventCog) -> None:
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        assert isinstance(interaction.channel, (discord.TextChannel, discord.Thread))
        guild = interaction.guild
        user = interaction.user
        t_txt = self.thanks.value.strip()
        r_txt = self.resolution.value.strip()
        self.cog.store.add_board_post(guild.id, user.id, t_txt, r_txt)
        self.cog.rooms.add_coins(guild.id, user.id, 200)

        ev_year = current_event_year()
        embed = discord.Embed(
            title=f"🎍 ありがとう＆{ev_year}年の抱負",
            color=0xE74C3C,
        )
        embed.set_author(name=user.display_name, icon_url=user.display_avatar.url)
        embed.add_field(name="💐 今年のありがとう・思い出", value=t_txt, inline=False)
        embed.add_field(name=f"✨ {ev_year}年の抱負・ひとこと", value=r_txt, inline=False)
        embed.set_footer(text=f"投稿お礼に 🪙+200 コインをプレゼントしました！ ・ {guild.name}")

        await interaction.response.send_message(
            "🎍 寄せ書きを投稿しました！お礼に **🪙 +200 コイン** を贈りました！",
            ephemeral=True,
        )
        sent = await interaction.channel.send(embed=embed)
        for emo in ("🎍", "✨", "🎉"):
            try:
                await sent.add_reaction(emo)
            except discord.HTTPException:
                pass


class NewYearBoardButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"newyear:board:open",
):
    def __init__(self) -> None:
        super().__init__(
            discord.ui.Button(
                label="ありがとう＆抱負を書く",
                emoji="✍️",
                style=discord.ButtonStyle.danger,
                custom_id="newyear:board:open",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match,
    ) -> NewYearBoardButton:
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("NewYearEventCog")
        if not isinstance(cog, NewYearEventCog):
            await interaction.response.send_message("年末年始機能が利用できません。", ephemeral=True)
            return
        await interaction.response.send_modal(NewYearBoardModal(cog))


class NewYearEventCog(commands.GroupCog, group_name="newyear", group_description="年末年始・ありがとう＆あけおめイベント機能"):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self.store = NewYearStore()
        self.rooms = RoomStore()
        self.pets = PetStore()
        self._countdown_loop.start()

    def cog_unload(self) -> None:
        self._countdown_loop.cancel()
        self.store.close()
        self.rooms.close()
        self.pets.close()

    @tasks.loop(seconds=15)
    async def _countdown_loop(self) -> None:
        now = datetime.now(JST)
        due = self.store.due_countdowns(now.year)
        for guild_id, channel_id, target_year in due:
            self.store.mark_countdown_posted(guild_id, channel_id, target_year)
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue
            ch = guild.get_channel(channel_id)
            if not isinstance(ch, (discord.TextChannel, discord.Thread)):
                continue
            try:
                png = await asyncio.to_thread(
                    render_happy_newyear_banner, target_year, guild_name=guild.name
                )
                embed = discord.Embed(
                    title=f"🎍✨ あけましておめでとうございます！ {target_year} ✨🎍",
                    description=(
                        f"昨年はたくさんの思い出をありがとうございました！\n"
                        f"**{target_year}年** も『**{guild.name}**』をどうぞよろしくお願いいたします！🎆\n\n"
                        "🧧 `/newyear otoshidama` でお年玉＆新春おみくじを受け取れます！\n"
                        "🎴 `/newyear card` で大切な仲間へ年賀状・感謝カードを送ろう！"
                    ),
                    color=0xFFD700,
                )
                embed.set_image(url="attachment://happy_newyear.png")
                msg = await ch.send(
                    embed=embed,
                    file=discord.File(io.BytesIO(png), filename="happy_newyear.png"),
                )
                for emo in ("🎍", "🎆", "🎉"):
                    try:
                        await msg.add_reaction(emo)
                    except discord.HTTPException:
                        pass
            except Exception:
                logger.exception("年越し自動お祝い投稿に失敗しました: guild=%s ch=%s", guild_id, channel_id)

    @_countdown_loop.before_loop
    async def _before_countdown(self) -> None:
        await self.bot.wait_until_ready()

    @app_commands.command(name="card", description="「今年もありがとう／来年もよろしく」感謝カード・年賀状画像を贈ります")
    @app_commands.describe(
        target="カードを贈る相手",
        message="感謝や新年のメッセージ（200文字まで）",
        style="カードのデザイン",
    )
    @app_commands.choices(style=CARD_STYLE_CHOICES)
    @app_commands.guild_only()
    async def card(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        message: str,
        style: app_commands.Choice[str] | None = None,
    ) -> None:
        assert interaction.guild is not None
        if target.bot:
            await interaction.response.send_message("Bot にはカードを贈れません。", ephemeral=True)
            return
        await interaction.response.defer()
        st = style.value if style else "thanks"
        png = await asyncio.to_thread(
            render_newyear_card,
            interaction.user.display_name,
            target.display_name,
            message[:200],
            style=st,
            guild_name=interaction.guild.name,
        )
        self.rooms.add_coins(interaction.guild.id, interaction.user.id, 150)
        if target.id != interaction.user.id:
            self.rooms.add_coins(interaction.guild.id, target.id, 100)

        title = "🎍 謹賀新年・年賀状が届きました！" if st == "nengajo" else "✨ 「今年もありがとう」カードが届きました！"
        embed = discord.Embed(
            title=title,
            description=(
                f"{interaction.user.mention} さんから {target.mention} さんへ 💌\n"
                f"お祝いボーナス：送信 **🪙+150** ／ 受信 **🪙+100**"
            ),
            color=0xE74C3C if st == "nengajo" else 0xF1C40F,
        )
        fname = f"newyear_card_{interaction.id}.png"
        embed.set_image(url=f"attachment://{fname}")
        await interaction.followup.send(
            content=f"{target.mention}",
            embed=embed,
            file=discord.File(io.BytesIO(png), filename=fname),
        )

    @app_commands.command(name="otoshidama", description="お正月限定のお年玉（コイン・ペットのエサ・新春おみくじ）を受け取ります")
    @app_commands.guild_only()
    async def otoshidama(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        ev_year = current_event_year()
        ok, fortune, coins, fmsg = self.store.claim_otoshidama(interaction.guild.id, interaction.user.id, ev_year)
        if not ok:
            await interaction.response.send_message(
                f"🧧 **{ev_year}年のお年玉** はすでに受け取り済みです！（運勢: **{fortune}** / 🪙 **{coins:,} コイン**）",
                ephemeral=True,
            )
            return
        self.rooms.add_coins(interaction.guild.id, interaction.user.id, coins)
        pet_note = ""
        if self.pets.get(interaction.guild.id, interaction.user.id) is not None:
            self.pets.apply_adventure_result(interaction.guild.id, interaction.user.id, food_gain=5, xp_gain=3)
            pet_note = "\n🐾 ペット報酬: エサ **+5** ／ 成長 **+3**"
            if random.random() < 0.25:
                self.pets.add_item(interaction.guild.id, interaction.user.id, "newyear_amulet", 1)
                pet_note += "\n🎍 **お正月レア当たり！** 限定装備『**招福の黄金お守り**』を獲得！"

        embed = discord.Embed(
            title=f"🧧 {ev_year}年 お年玉＆新春おみくじ！",
            description=(
                f"{interaction.user.mention} さんの運勢は…… **{fortune}**！\n"
                f"*{fmsg}*\n\n"
                f"🪙 お年玉コイン: **+{coins:,} コイン**{pet_note}"
            ),
            color=0xFFD700,
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="board", description="「今年のありがとう＆来年の抱負」寄せ書きパネルを設置します")
    @app_commands.guild_only()
    async def board(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        ev_year = current_event_year()
        embed = discord.Embed(
            title=f"🎍 今年のありがとう ＆ {ev_year}年の抱負ボード",
            description=(
                "今年も『**りすたーと。**』で過ごしていただきありがとうございました！\n"
                f"下のボタンを押して、**今年の感謝・思い出** や **{ev_year}年の抱負** をぜひ書いてみてください✨\n\n"
                "🎁 投稿してくれた方全員に **🪙 +200 コイン** をプレゼント！"
            ),
            color=0xE74C3C,
        )
        view = discord.ui.View(timeout=None)
        view.add_item(NewYearBoardButton())
        await interaction.response.send_message(embed=embed, view=view)

    @app_commands.command(name="countdown", description="年越しカウントダウン＆0:00ちょうどにあけおめ自動お祝い投稿を予約します")
    @app_commands.describe(post_now="True にすると予約せず今すぐ『謹賀新年』お祝いバナーを投稿します")
    @app_commands.guild_only()
    async def countdown(
        self,
        interaction: discord.Interaction,
        post_now: bool = False,
    ) -> None:
        assert interaction.guild is not None
        assert isinstance(interaction.channel, (discord.TextChannel, discord.Thread))
        now = datetime.now(JST)
        target_dt = next_new_year_jst(now)

        if post_now:
            await interaction.response.defer()
            ev_year = current_event_year(now)
            png = await asyncio.to_thread(
                render_happy_newyear_banner, ev_year, guild_name=interaction.guild.name
            )
            embed = discord.Embed(
                title=f"🎍✨ あけましておめでとうございます！ {ev_year} ✨🎍",
                description=(
                    f"今年もありがとうございました！来年も『**{interaction.guild.name}**』をよろしくお願いします！🎆\n"
                    "🧧 `/newyear otoshidama` でお年玉・🎴 `/newyear card` で感謝カードを送れます！"
                ),
                color=0xFFD700,
            )
            embed.set_image(url="attachment://happy_newyear.png")
            await interaction.followup.send(
                embed=embed,
                file=discord.File(io.BytesIO(png), filename="happy_newyear.png"),
            )
            return

        self.store.register_countdown(interaction.guild.id, interaction.channel.id, target_dt.year)
        ts = int(target_dt.timestamp())
        embed = discord.Embed(
            title=f"⏰ {target_dt.year}年 年越しカウントダウン予約完了！",
            description=(
                f"年越しまで…… **<t:{ts}:R>**（<t:{ts}:F>）\n\n"
                f"0:00 ちょうどにこのチャンネルへ **特製『謹賀新年 {target_dt.year}』バナー** とお祝いメッセージを自動投稿します！🎆\n"
                "それまでの間、`/newyear board` や `/newyear card` で今年の「ありがとう」を伝え合いましょう！"
            ),
            color=0xF1C40F,
        )
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    bot.add_dynamic_items(NewYearBoardButton)
    await bot.add_cog(NewYearEventCog(bot))
