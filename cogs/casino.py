"""カジノ＆ミニボードゲーム Cog（ブラックジャック・スロット・ハイ＆ロー・チンチロ／マイルームコイン連動）。"""

from __future__ import annotations

import random

import discord
from discord import app_commands
from discord.ext import commands

from utils.myroom import RoomStore

MIN_BET = 10
MAX_BET = 5000

SUITS = ("♠", "♥", "♦", "♣")
RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")
SLOT_SYMBOLS = (
    ("🍒", 32, 2.0),
    ("🍋", 26, 2.5),
    ("🔔", 18, 4.0),
    ("💎", 12, 7.0),
    ("⭐", 8, 10.0),
    ("7️⃣", 4, 25.0),
)


def _draw_card() -> tuple[str, str]:
    return random.choice(SUITS), random.choice(RANKS)


def _hand_value(cards: list[tuple[str, str]]) -> int:
    total = 0
    aces = 0
    for _s, r in cards:
        if r == "A":
            aces += 1
            total += 11
        elif r in ("J", "Q", "K"):
            total += 10
        else:
            total += int(r)
    while total > 21 and aces > 0:
        total -= 10
        aces -= 1
    return total


def _fmt_cards(cards: list[tuple[str, str]]) -> str:
    return " ".join(f"`{s}{r}`" for s, r in cards)


class BlackjackView(discord.ui.View):
    def __init__(
        self,
        cog: CasinoCog,
        guild_id: int,
        owner_id: int,
        bet: int,
        player: list[tuple[str, str]],
        dealer: list[tuple[str, str]],
    ) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.bet = bet
        self.player = player
        self.dealer = dealer
        self.finished = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("このテーブルはプレイ中の本人のみ操作できます。", ephemeral=True)
            return False
        return True

    def build_embed(self, reveal: bool = False, result_text: str | None = None, color: int = 0x2E86C1) -> discord.Embed:
        pv = _hand_value(self.player)
        if reveal:
            dv_str = f"{_fmt_cards(self.dealer)}（合計 **{ _hand_value(self.dealer) }**）"
        else:
            dv_str = f"`{self.dealer[0][0]}{self.dealer[0][1]}` `🂠`"
        embed = discord.Embed(
            title=f"🃏 ブラックジャック（賭け金: {self.bet} コイン）",
            description=result_text or "「ヒット」でもう1枚引くか、「スタンド」で勝負！",
            color=color,
        )
        embed.add_field(name="あなたのハンド", value=f"{_fmt_cards(self.player)}（合計 **{pv}**）", inline=False)
        embed.add_field(name="ディーラーのハンド", value=dv_str, inline=False)
        return embed

    async def _finish(self, interaction: discord.Interaction) -> None:
        self.finished = True
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

        pv = _hand_value(self.player)
        while pv <= 21 and _hand_value(self.dealer) < 17:
            self.dealer.append(_draw_card())
        dv = _hand_value(self.dealer)

        rstore = self.cog._room_store()
        if pv > 21:
            bal = rstore.ensure_room(self.guild_id, self.owner_id, "マイルーム").coins
            text = f"💥 **バースト！** ディーラーの勝ち…（-{self.bet} コイン / 残高 **{bal}**）"
            col = 0xE74C3C
        elif dv > 21 or pv > dv:
            payout = int(self.bet * (2.5 if (pv == 21 and len(self.player) == 2) else 2.0))
            bal = rstore.add_coins(self.guild_id, self.owner_id, payout)
            self.cog._record_win(self.guild_id, self.owner_id)
            text = f"🎉 **勝利！** 配当 **+{payout} コイン**（残高 **{bal}**）"
            col = 0x2ECC71
        elif pv == dv:
            bal = rstore.add_coins(self.guild_id, self.owner_id, self.bet)
            text = f"🤝 **引き分け！** 賭け金 {self.bet} コイン返却（残高 **{bal}**）"
            col = 0xF39C12
        else:
            bal = rstore.ensure_room(self.guild_id, self.owner_id, "マイルーム").coins
            text = f"😢 **敗北…** ディーラーの勝ち（-{self.bet} コイン / 残高 **{bal}**）"
            col = 0xE74C3C

        await interaction.response.edit_message(embed=self.build_embed(reveal=True, result_text=text, color=col), view=self)

    @discord.ui.button(label="ヒット", style=discord.ButtonStyle.primary, emoji="🃏")
    async def hit_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if self.finished:
            return
        self.player.append(_draw_card())
        if _hand_value(self.player) >= 21:
            await self._finish(interaction)
        else:
            await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="スタンド", style=discord.ButtonStyle.success, emoji="✋")
    async def stand_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if self.finished:
            return
        await self._finish(interaction)

    @discord.ui.button(label="ダブルダウン", style=discord.ButtonStyle.danger, emoji="⚡")
    async def double_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if self.finished:
            return
        ok, cur = self.cog._room_store().deduct_coins(self.guild_id, self.owner_id, self.bet)
        if not ok:
            await interaction.response.send_message(f"ダブルダウンに必要なコイン（{self.bet}）が足りません（所持 {cur}）。", ephemeral=True)
            return
        self.bet *= 2
        self.player.append(_draw_card())
        await self._finish(interaction)


class HighLowView(discord.ui.View):
    def __init__(self, cog: CasinoCog, guild_id: int, owner_id: int, bet: int, current_num: int, streak: int = 0) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.bet = bet
        self.current_num = current_num
        self.streak = streak
        self.pot = bet

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("本人のみ操作できます。", ephemeral=True)
            return False
        return True

    def _embed(self, msg: str, color: int = 0x5DADE2) -> discord.Embed:
        return discord.Embed(
            title=f"🎴 ハイ＆ロー（連勝: {self.streak} / 現在賞金: {self.pot} コイン）",
            description=f"現在のカード: **`{self.current_num}`**（1〜13）\n\n{msg}",
            color=color,
        )

    async def _guess(self, interaction: discord.Interaction, high: bool) -> None:
        nxt = random.randint(1, 13)
        while nxt == self.current_num:
            nxt = random.randint(1, 13)
        won = (nxt > self.current_num) if high else (nxt < self.current_num)
        prev = self.current_num
        self.current_num = nxt
        if won:
            self.streak += 1
            self.pot = int(round(self.bet * (1.0 + self.streak * 0.75)))
            await interaction.response.edit_message(
                embed=self._embed(
                    f"🎉 **的中！** `{prev}` → **`{nxt}`**\n続けて倍増を狙うか、「降りて精算」で **{self.pot} コイン** を確定しよう！",
                    0x2ECC71,
                ),
                view=self,
            )
        else:
            for c in self.children:
                if isinstance(c, discord.ui.Button):
                    c.disabled = True
            bal = self.cog._room_store().ensure_room(self.guild_id, self.owner_id, "マイルーム").coins
            await interaction.response.edit_message(
                embed=self._embed(f"💥 **ハズレ…** `{prev}` → **`{nxt}`**（賞金没収 / 残高 **{bal}**）", 0xE74C3C),
                view=self,
            )

    @discord.ui.button(label="HIGH（大きい）", style=discord.ButtonStyle.danger, emoji="⬆️")
    async def high_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self._guess(interaction, True)

    @discord.ui.button(label="LOW（小さい）", style=discord.ButtonStyle.primary, emoji="⬇️")
    async def low_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self._guess(interaction, False)

    @discord.ui.button(label="降りて精算", style=discord.ButtonStyle.success, emoji="💰")
    async def cashout_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        for c in self.children:
            if isinstance(c, discord.ui.Button):
                c.disabled = True
        bal = self.cog._room_store().add_coins(self.guild_id, self.owner_id, self.pot)
        if self.streak > 0:
            self.cog._record_win(self.guild_id, self.owner_id)
        await interaction.response.edit_message(
            embed=self._embed(f"💰 **精算完了！** **+{self.pot} コイン** 獲得！（残高 **{bal}**）", 0xF5B041),
            view=self,
        )


class CasinoCog(
    commands.GroupCog,
    group_name="casino",
    group_description="マイルームコインで遊ぶカジノ（ブラックジャック・スロット・ハイ＆ロー・チンチロ）",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self._fallback_room: RoomStore | None = None

    def _room_store(self) -> RoomStore:
        cog = self.bot.get_cog("MyRoomCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_room is None:
            self._fallback_room = RoomStore()
        return self._fallback_room

    def _record_win(self, guild_id: int, user_id: int) -> None:
        ach_cog = self.bot.get_cog("AchievementsCog")
        if ach_cog is not None and hasattr(ach_cog, "store"):
            ach_cog.store.increment(guild_id, user_id, "casino_wins", 1)

    async def cog_unload(self) -> None:
        if self._fallback_room is not None:
            self._fallback_room.close()

    def _validate_and_bet(self, guild_id: int, user_id: int, bet: int) -> tuple[bool, str]:
        if bet < MIN_BET or bet > MAX_BET:
            return False, f"賭け金は **{MIN_BET}〜{MAX_BET} コイン** の範囲で指定してください。"
        ok, bal = self._room_store().deduct_coins(guild_id, user_id, bet)
        if not ok:
            return False, f"コインが足りません！（必要: {bet} / 所持: **{bal}**）"
        return True, ""

    @app_commands.command(name="blackjack", description="ブラックジャックでコインを増やします")
    @app_commands.describe(bet="賭け金（10〜5000コイン）")
    @app_commands.guild_only()
    async def blackjack(self, interaction: discord.Interaction, bet: int = 50) -> None:
        if interaction.guild is None:
            return
        ok, err = self._validate_and_bet(interaction.guild.id, interaction.user.id, bet)
        if not ok:
            await interaction.response.send_message(err, ephemeral=True)
            return
        player = [_draw_card(), _draw_card()]
        dealer = [_draw_card(), _draw_card()]
        view = BlackjackView(self, interaction.guild.id, interaction.user.id, bet, player, dealer)
        await interaction.response.send_message(embed=view.build_embed(), view=view)

    @app_commands.command(name="slot", description="スロットを回して大当たりを狙います")
    @app_commands.describe(bet="賭け金（10〜5000コイン）")
    @app_commands.guild_only()
    async def slot(self, interaction: discord.Interaction, bet: int = 50) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        ok, err = self._validate_and_bet(gid, uid, bet)
        if not ok:
            await interaction.response.send_message(err, ephemeral=True)
            return

        weights = [w for _, w, _ in SLOT_SYMBOLS]
        reels = random.choices(SLOT_SYMBOLS, weights=weights, k=3)
        syms = [r[0] for r in reels]

        if syms[0] == syms[1] == syms[2]:
            mult = reels[0][2]
            payout = int(round(bet * mult))
            bal = self._room_store().add_coins(gid, uid, payout)
            self._record_win(gid, uid)
            msg = f"🎉 **大当たり！！ ({mult}倍)** **+{payout} コイン** 獲得！（残高 **{bal}**）"
            col = 0xFFD700
        elif syms[0] == syms[1] or syms[1] == syms[2] or syms[0] == syms[2]:
            payout = int(round(bet * 1.2))
            bal = self._room_store().add_coins(gid, uid, payout)
            msg = f"✨ **2つ揃い！（1.2倍）** **+{payout} コイン**（残高 **{bal}**）"
            col = 0x56B870
        else:
            bal = self._room_store().ensure_room(gid, uid, "マイルーム").coins
            msg = f"💨 ハズレ…（-{bet} コイン / 残高 **{bal}**）"
            col = 0x95A5A6

        embed = discord.Embed(
            title=f"🎰 カジノスロット（賭け金: {bet} コイン）",
            description=f"# [ {syms[0]} | {syms[1]} | {syms[2]} ]\n\n{msg}",
            color=col,
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="highlow", description="連続的中で倍増するハイ＆ローを遊びます")
    @app_commands.describe(bet="賭け金（10〜5000コイン）")
    @app_commands.guild_only()
    async def highlow(self, interaction: discord.Interaction, bet: int = 50) -> None:
        if interaction.guild is None:
            return
        ok, err = self._validate_and_bet(interaction.guild.id, interaction.user.id, bet)
        if not ok:
            await interaction.response.send_message(err, ephemeral=True)
            return
        num = random.randint(1, 13)
        view = HighLowView(self, interaction.guild.id, interaction.user.id, bet, num)
        await interaction.response.send_message(
            embed=view._embed("次の数字はこれより大きい（HIGH）？小さい（LOW）？"),
            view=view,
        )

    @app_commands.command(name="chinchiro", description="サイコロ3つで勝負するチンチロを遊びます")
    @app_commands.describe(bet="賭け金（10〜5000コイン）")
    @app_commands.guild_only()
    async def chinchiro(self, interaction: discord.Interaction, bet: int = 50) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        ok, err = self._validate_and_bet(gid, uid, bet)
        if not ok:
            await interaction.response.send_message(err, ephemeral=True)
            return

        dice = sorted(random.randint(1, 6) for _ in range(3))
        d_str = " ".join(f"🎲`{d}`" for d in dice)
        if dice == [1, 1, 1]:
            name, mult = "ピンゾロ（5倍！）", 5.0
        elif dice[0] == dice[1] == dice[2]:
            name, mult = f"アラシ（{dice[0]}のゾロ目・3倍！）", 3.0
        elif dice == [4, 5, 6]:
            name, mult = "シゴロ（2倍！）", 2.0
        elif dice == [1, 2, 3]:
            name, mult = "ヒフミ（即負け…）", 0.0
        elif dice[0] == dice[1] or dice[1] == dice[2]:
            eye = dice[2] if dice[0] == dice[1] else dice[0]
            if eye >= 4:
                name, mult = f"出目 {eye}（勝ち・1.6倍）", 1.6
            else:
                name, mult = f"出目 {eye}（親に負け…）", 0.0
        else:
            name, mult = "目なし（負け…）", 0.0

        if mult > 0:
            payout = int(round(bet * mult))
            bal = self._room_store().add_coins(gid, uid, payout)
            self._record_win(gid, uid)
            res = f"🎉 **{name}** — **+{payout} コイン** 獲得！（残高 **{bal}**）"
            col = 0x2ECC71
        else:
            bal = self._room_store().ensure_room(gid, uid, "マイルーム").coins
            res = f"😢 **{name}** — -{bet} コイン（残高 **{bal}**）"
            col = 0xE74C3C

        embed = discord.Embed(
            title=f"🎲 チンチロリン（賭け金: {bet} コイン）",
            description=f"出目: {d_str}\n\n{res}",
            color=col,
        )
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CasinoCog(bot))
