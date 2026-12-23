"""サーバー内 ワードウルフ＆簡易人狼ゲーム Cog（`/wordwolf`, `/werewolf`）。"""

from __future__ import annotations

import random

import discord
from discord import app_commands
from discord.ext import commands

from utils.myroom import RoomStore

# (市民お題, ウルフお題)
WORDWOLF_PAIRS: tuple[tuple[str, str], ...] = (
    ("りんご", "なし"),
    ("ラーメン", "うどん"),
    ("犬", "猫"),
    ("夏祭り", "花火大会"),
    ("コーヒー", "紅茶"),
    ("サッカー", "フットサル"),
    ("ディズニーランド", "USJ"),
    ("寿司", "刺身"),
    ("スマホ", "タブレット"),
    ("スキー", "スノーボード"),
    ("映画館", "カラオケ"),
    ("コンビニ", "スーパー"),
    ("ドラえもん", "クレヨンしんちゃん"),
    ("焼肉", "しゃぶしゃぶ"),
    ("いちご", "さくらんぼ"),
    ("新幹線", "飛行機"),
    ("ギター", "ベース"),
    ("キャンプ", "バーベキュー"),
)


class WordWolfLobbyView(discord.ui.View):
    def __init__(self, cog: PartyGamesCog, host_id: int) -> None:
        super().__init__(timeout=600)
        self.cog = cog
        self.host_id = host_id
        self.players: list[int] = [host_id]

    def build_embed(self) -> discord.Embed:
        mentions = "\n".join(f"・<@{uid}>" for uid in self.players)
        return discord.Embed(
            title="🐺 ワードウルフ 参加者募集中！",
            description=(
                "VCやチャットで盛り上がるワードウルフ！\n"
                "3人以上集まったら主催者が「ゲーム開始」を押してください。\n\n"
                f"**参加者（{len(self.players)}人）:**\n{mentions}"
            ),
            color=0xFF8C42,
        )

    @discord.ui.button(label="参加する", style=discord.ButtonStyle.success, emoji="✋")
    async def join_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.user.id in self.players:
            await interaction.response.send_message("すでに参加しています！", ephemeral=True)
            return
        if len(self.players) >= 12:
            await interaction.response.send_message("満員（最大12人）です。", ephemeral=True)
            return
        self.players.append(interaction.user.id)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="退出する", style=discord.ButtonStyle.secondary, emoji="🚪")
    async def leave_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.user.id not in self.players:
            await interaction.response.send_message("参加していません。", ephemeral=True)
            return
        if interaction.user.id == self.host_id:
            await interaction.response.send_message("主催者は退出できません。", ephemeral=True)
            return
        self.players.remove(interaction.user.id)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="ゲーム開始", style=discord.ButtonStyle.primary, emoji="🚀")
    async def start_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.user.id != self.host_id:
            await interaction.response.send_message("主催者のみ開始できます。", ephemeral=True)
            return
        if len(self.players) < 3:
            await interaction.response.send_message("ワードウルフは **3人以上** で開始できます！", ephemeral=True)
            return
        pair = random.choice(WORDWOLF_PAIRS)
        if random.random() < 0.5:
            citizen_word, wolf_word = pair
        else:
            wolf_word, citizen_word = pair
        wolf_id = random.choice(self.players)
        game_view = WordWolfGameView(self.cog, self.host_id, list(self.players), wolf_id, citizen_word, wolf_word)
        await interaction.response.edit_message(embed=game_view.build_embed(), view=game_view)


class WordWolfGameView(discord.ui.View):
    def __init__(
        self,
        cog: PartyGamesCog,
        host_id: int,
        players: list[int],
        wolf_id: int,
        citizen_word: str,
        wolf_word: str,
    ) -> None:
        super().__init__(timeout=900)
        self.cog = cog
        self.host_id = host_id
        self.players = players
        self.wolf_id = wolf_id
        self.citizen_word = citizen_word
        self.wolf_word = wolf_word
        self.votes: dict[int, int] = {}

        options = [
            discord.SelectOption(label=f"プレイヤー {idx + 1}", value=str(uid), description=f"ID: {uid}")
            for idx, uid in enumerate(players)
        ]
        self.vote_select = discord.ui.Select(placeholder="🗳️ ウルフだと思う人に投票", options=options, row=1)
        self.vote_select.callback = self._on_vote
        self.add_item(self.vote_select)

    def build_embed(self) -> discord.Embed:
        plist = "\n".join(f"`{idx + 1}.` <@{uid}>" + (" ✅投票済" if uid in self.votes else "") for idx, uid in enumerate(self.players))
        return discord.Embed(
            title="🐺 ワードウルフ 進行中！",
            description=(
                "1. 各自「🔍 自分のお題を確認」ボタンを押してください（本人にだけ表示されます）。\n"
                "2. VCやチャットで話し合い、少数派（ウルフ）を探そう！\n"
                "3. 下のメニューから投票し、全員投票したら「⚖️ 開票＆結果発表」を押してください。\n\n"
                f"**参加者一覧（投票 {len(self.votes)}/{len(self.players)}）:**\n{plist}"
            ),
            color=0xE67E22,
        )

    @discord.ui.button(label="自分のお題を確認", style=discord.ButtonStyle.primary, emoji="🔍", row=0)
    async def word_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        uid = interaction.user.id
        if uid not in self.players:
            await interaction.response.send_message("このゲームの参加者ではありません。", ephemeral=True)
            return
        w = self.wolf_word if uid == self.wolf_id else self.citizen_word
        await interaction.response.send_message(f"🔍 あなたのお題は **『{w}』** です！（他の人に見せないでね）", ephemeral=True)

    async def _on_vote(self, interaction: discord.Interaction) -> None:
        uid = interaction.user.id
        if uid not in self.players:
            await interaction.response.send_message("参加者のみ投票できます。", ephemeral=True)
            return
        target = int(interaction.data["values"][0])  # type: ignore[index]
        self.votes[uid] = target
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="開票＆結果発表", style=discord.ButtonStyle.danger, emoji="⚖️", row=0)
    async def reveal_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.user.id != self.host_id and len(self.votes) < len(self.players):
            await interaction.response.send_message("全員投票するか、主催者が開票できます。", ephemeral=True)
            return
        tally: dict[int, int] = {}
        for tgt in self.votes.values():
            tally[tgt] = tally.get(tgt, 0) + 1
        top_uid = max(tally.items(), key=lambda kv: kv[1])[0] if tally else None
        citizen_win = (top_uid == self.wolf_id)

        if interaction.guild is not None:
            rstore = self.cog._room_store()
            winners = [u for u in self.players if (u != self.wolf_id if citizen_win else u == self.wolf_id)]
            for w in winners:
                rstore.add_coins(interaction.guild.id, w, 60)

        for c in self.children:
            c.disabled = True  # type: ignore[union-attr]
        res_embed = discord.Embed(
            title="🏆 ワードウルフ 結果発表！",
            description=(
                f"**{'🎉 市民陣営の勝利！' if citizen_win else '🐺 ワードウルフの勝利！'}**\n\n"
                f"・ウルフ: <@{self.wolf_id}>（お題: **『{self.wolf_word}』**）\n"
                f"・市民のお題: **『{self.citizen_word}』**\n"
                f"・最多票: {f'<@{top_uid}>' if top_uid else '投票なし'}\n\n"
                "🪙 勝利陣営にマイルームコイン **+60** を進呈しました！"
            ),
            color=0x2ECC71 if citizen_win else 0x8E44AD,
        )
        await interaction.response.edit_message(embed=res_embed, view=self)


class WerewolfLobbyView(discord.ui.View):
    def __init__(self, cog: PartyGamesCog, host_id: int) -> None:
        super().__init__(timeout=600)
        self.cog = cog
        self.host_id = host_id
        self.players: list[int] = [host_id]

    def build_embed(self) -> discord.Embed:
        mentions = "\n".join(f"・<@{uid}>" for uid in self.players)
        return discord.Embed(
            title="🌕 サーバー内 人狼ゲーム 参加者募集中！",
            description=(
                "役職（人狼・占い師・騎士・市民）を自動配布するワンナイト＆通常対応の人狼！\n"
                "4人以上集まったら主催者が「配役して開始」を押してください。\n\n"
                f"**参加者（{len(self.players)}人）:**\n{mentions}"
            ),
            color=0x5B2C6F,
        )

    @discord.ui.button(label="参加する", style=discord.ButtonStyle.success, emoji="✋")
    async def join_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.user.id in self.players:
            await interaction.response.send_message("すでに参加しています！", ephemeral=True)
            return
        if len(self.players) >= 12:
            await interaction.response.send_message("満員（最大12人）です。", ephemeral=True)
            return
        self.players.append(interaction.user.id)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="配役して開始", style=discord.ButtonStyle.primary, emoji="🌕")
    async def start_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.user.id != self.host_id:
            await interaction.response.send_message("主催者のみ開始できます。", ephemeral=True)
            return
        n = len(self.players)
        if n < 4:
            await interaction.response.send_message("人狼ゲームは **4人以上** で開始できます！", ephemeral=True)
            return
        wolf_count = 1 if n < 7 else 2
        roles_pool = ["人狼"] * wolf_count + ["占い師", "騎士"] + ["市民"] * (n - wolf_count - 2)
        random.shuffle(roles_pool)
        roles = dict(zip(self.players, roles_pool))
        gv = WerewolfGameView(self.cog, self.host_id, list(self.players), roles)
        await interaction.response.edit_message(embed=gv.build_embed(), view=gv)


class WerewolfGameView(discord.ui.View):
    def __init__(self, cog: PartyGamesCog, host_id: int, players: list[int], roles: dict[int, str]) -> None:
        super().__init__(timeout=1200)
        self.cog = cog
        self.host_id = host_id
        self.players = players
        self.roles = roles
        self.votes: dict[int, int] = {}
        self.divined: set[int] = set()

        options = [
            discord.SelectOption(label=f"プレイヤー {idx + 1}", value=str(uid), description=f"ID: {uid}")
            for idx, uid in enumerate(players)
        ]
        sel = discord.ui.Select(placeholder="🗳️ 追放投票 / 占い先を選択", options=options, row=1)
        sel.callback = self._on_select
        self.add_item(sel)

    def build_embed(self) -> discord.Embed:
        plist = "\n".join(f"`{idx + 1}.` <@{uid}>" + (" ✅投票済" if uid in self.votes else "") for idx, uid in enumerate(self.players))
        return discord.Embed(
            title="🌕 人狼ゲーム 進行中！（議論＆投票フェーズ）",
            description=(
                "1. まず全員「🃏 役職を確認」を押してください（本人のみ表示）。\n"
                "2. 占い師は「🔮 占う」を押してから下メニューで1人選べます（1回のみ）。\n"
                "3. 議論が終わったら下メニューで追放投票し、「⚖️ 投票結果を発表」で決着！\n\n"
                f"**参加者（投票 {len(self.votes)}/{len(self.players)}）:**\n{plist}"
            ),
            color=0x6C3483,
        )

    @discord.ui.button(label="役職を確認", style=discord.ButtonStyle.primary, emoji="🃏", row=0)
    async def role_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        uid = interaction.user.id
        role = self.roles.get(uid)
        if not role:
            await interaction.response.send_message("参加者ではありません。", ephemeral=True)
            return
        extra = ""
        if role == "人狼":
            allies = [f"<@{u}>" for u, r in self.roles.items() if r == "人狼" and u != uid]
            extra = f"\n仲間の人狼: {', '.join(allies)}" if allies else "\nあなたは単独の人狼です。"
        await interaction.response.send_message(f"🃏 あなたの役職は **【{role}】** です！{extra}", ephemeral=True)

    @discord.ui.button(label="占い師の占い（ランダム1名）", style=discord.ButtonStyle.secondary, emoji="🔮", row=0)
    async def divine_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        uid = interaction.user.id
        if self.roles.get(uid) != "占い師":
            await interaction.response.send_message("占い師のみ使用できます。", ephemeral=True)
            return
        if uid in self.divined:
            await interaction.response.send_message("占いは1ゲームにつき1回です。", ephemeral=True)
            return
        self.divined.add(uid)
        others = [u for u in self.players if u != uid]
        target = random.choice(others)
        is_wolf = self.roles[target] == "人狼"
        await interaction.response.send_message(
            f"🔮 占いの結果：<@{target}> は **{'🐺 人狼（黒）' if is_wolf else '🕊️ 人間（白）'}** でした！",
            ephemeral=True,
        )

    async def _on_select(self, interaction: discord.Interaction) -> None:
        uid = interaction.user.id
        if uid not in self.players:
            await interaction.response.send_message("参加者のみ投票できます。", ephemeral=True)
            return
        self.votes[uid] = int(interaction.data["values"][0])  # type: ignore[index]
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="投票結果を発表", style=discord.ButtonStyle.danger, emoji="⚖️", row=0)
    async def finish_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.user.id != self.host_id and len(self.votes) < len(self.players):
            await interaction.response.send_message("全員投票するか、主催者が開票できます。", ephemeral=True)
            return
        tally: dict[int, int] = {}
        for tgt in self.votes.values():
            tally[tgt] = tally.get(tgt, 0) + 1
        exiled = max(tally.items(), key=lambda kv: kv[1])[0] if tally else None
        village_win = (exiled is not None and self.roles.get(exiled) == "人狼")

        if interaction.guild is not None:
            rstore = self.cog._room_store()
            for u, r in self.roles.items():
                if (village_win and r != "人狼") or (not village_win and r == "人狼"):
                    rstore.add_coins(interaction.guild.id, u, 80)

        for c in self.children:
            c.disabled = True  # type: ignore[union-attr]
        role_lines = "\n".join(f"・<@{u}> — **{r}**" for u, r in self.roles.items())
        embed = discord.Embed(
            title="🏆 人狼ゲーム 決着！",
            description=(
                f"**{'🎉 村人陣営の勝利！' if village_win else '🐺 人狼陣営の勝利！'}**\n"
                f"追放されたプレイヤー: {f'<@{exiled}>' if exiled else 'なし'}\n\n"
                f"**配役一覧:**\n{role_lines}\n\n"
                "🪙 勝利陣営にマイルームコイン **+80** を進呈しました！"
            ),
            color=0x2ECC71 if village_win else 0x922B21,
        )
        await interaction.response.edit_message(embed=embed, view=self)


class PartyGamesCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._fallback_room: RoomStore | None = None

    def _room_store(self) -> RoomStore:
        cog = self.bot.get_cog("MyRoomCog")
        if cog is not None and hasattr(cog, "store"):
            return cog.store  # type: ignore[return-value]
        if self._fallback_room is None:
            self._fallback_room = RoomStore()
        return self._fallback_room

    async def cog_unload(self) -> None:
        if self._fallback_room is not None:
            self._fallback_room.close()

    @app_commands.command(name="wordwolf", description="VCやチャットで遊べるワードウルフを募集します（3人〜）")
    @app_commands.guild_only()
    async def wordwolf(self, interaction: discord.Interaction) -> None:
        view = WordWolfLobbyView(self, interaction.user.id)
        await interaction.response.send_message(embed=view.build_embed(), view=view)

    @app_commands.command(name="werewolf", description="役職自動配布の人狼ゲームを募集します（4人〜）")
    @app_commands.guild_only()
    async def werewolf(self, interaction: discord.Interaction) -> None:
        view = WerewolfLobbyView(self, interaction.user.id)
        await interaction.response.send_message(embed=view.build_embed(), view=view)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PartyGamesCog(bot))
