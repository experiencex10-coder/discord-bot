"""VC話題ガチャ・究極の二択・心理テスト Cog。"""

from __future__ import annotations

import random

import discord
from discord import app_commands
from discord.ext import commands

TALK_THEMES: tuple[str, ...] = (
    "最近ハマっている食べ物・飲み物は？",
    "もし1億円当たったら、最初に何に使う？",
    "人生で一番感動した映画・アニメ・漫画は？",
    "タイムマシンがあったら、過去と未来どっちに行く？",
    "朝型？夜型？一番落ち着く時間帯は？",
    "休日の理想的な過ごし方を教えて！",
    "今まで行った旅行先で一番良かった場所は？",
    "学生時代の部活や思い出深いエピソードは？",
    "コンビニでついつい買ってしまう定番商品は？",
    "もし1つだけ超能力が使えるなら何が欲しい？",
    "人生最後の晩餐、何を食べる？",
    "最近ちょっと嬉しかった小さな出来事は？",
    "犬派？猫派？それとも他の動物派？",
    "カラオケの十八番（またはよく聴くアーティスト）は？",
    "子供の頃の将来の夢は何だった？",
    "無人島に3つだけ持っていけるとしたら何を選ぶ？",
    "春夏秋冬、一番好きな季節とその理由は？",
    "今まで一番熱中したゲームは何？",
    "実は密かに持っているちょっとした特技・こだわりは？",
    "これから挑戦してみたい趣味や資格はある？",
    "ラーメンは何派？（醤油・味噌・塩・豚骨・家系など）",
    "スマホの中で一番使用時間が長いアプリは？",
    "宝くじ以外の方法で、明日から1週間休みなら何をする？",
    "好きなYouTuber・配信者・VTuberは？",
    "寝る前のルーティンってある？",
    "もし動物に生まれ変わるなら何になりたい？",
    "今まで食べた中で一番美味しかったスイーツは？",
    "自分を漢字一文字で表すと何？",
    "最近買ってよかったものベスト1は？",
    "インドア派？アウトドア派？割合で言うと何対何？",
)

ULTIMATE_CHOICES: tuple[tuple[str, str], ...] = (
    ("一生『夏』だけの世界", "一生『冬』だけの世界"),
    ("どんな言語も話せる能力", "どんな動物とも話せる能力"),
    ("空を自由に飛べる", "透明人間になれる"),
    ("一生ラーメンが食べられない", "一生カレーが食べられない"),
    ("10年前の自分に戻る（記憶あり）", "10年後の未来を1日だけ見る"),
    ("毎日1万円もらえる", "今すぐ1億円もらえる"),
    ("寝なくても全く疲れない体", "どれだけ食べても太らない体"),
    ("海辺の静かな別荘", "都会のタワーマンション最上階"),
    ("絶対に遅刻しない能力", "絶対に忘れ物をしない能力"),
    ("過去の黒歴史を全部消す", "未来の失敗を3回だけやり直す"),
    ("ずっと晴れの国", "心地よい雨がよく降る国"),
    ("一生スマホが使えない", "一生テレビ・PCが使えない"),
    ("超絶イケボ・カワボになる", "どんな楽器もプロ級に弾ける"),
    ("好きな料理が一瞬で出てくる鍋", "どんな場所にも1秒で行けるドア"),
    ("1日3時間しか寝なくていい", "1日24時間のうち好きな時に時間を1時間止められる"),
    ("きのこの山", "たけのこの里"),
    ("つぶあん", "こしあん"),
    ("焼肉食べ放題", "高級お寿司食べ放題"),
)

PSYCH_TESTS: tuple[dict[str, object], ...] = (
    {
        "q": "森の中を歩いていたら、道端に『鍵』が落ちていました。どんな鍵でしたか？",
        "options": [
            ("古びた鉄の鍵", "堅実で誠実なタイプ。一度信頼した相手を長く大切にする人です。"),
            ("キラキラ輝く金の鍵", "ロマンチストで向上心が高いタイプ。夢や目標に向かって突き進む魅力があります。"),
            ("小さな可愛らしい鍵", "繊細で気配り上手なタイプ。周囲の小さな変化にもすぐ気づける優しさの持ち主。"),
            ("不思議な模様の魔法の鍵", "独自の世界観と発想力を持つクリエイティブタイプ。会話にユニークな視点をもたらします。"),
        ],
    },
    {
        "q": "見知らぬカフェに入りました。あなたが最初に選ぶ席はどこ？",
        "options": [
            ("外の景色が見える窓際", "開放的で好奇心旺盛！新しい情報や人との出会いを楽しめるタイプです。"),
            ("一番奥の落ち着いたソファ席", "自分のペースを大切にする安心重視タイプ。仲良くなると深い話ができる人。"),
            ("店員さんと話せるカウンター席", "コミュニケーション力が高く、その場の空気を明るくするムードメーカー。"),
            ("入り口付近のすぐ動ける席", "フットワークが軽く決断力があるタイプ。チャンスを逃さず行動できます。"),
        ],
    },
    {
        "q": "夜空を見上げたら流れ星が！とっさにあなたが取った行動は？",
        "options": [
            ("急いで願い事を3回唱える", "素直でまっすぐな努力家。自分の目標に向かって着実に進めます。"),
            ("隣にいる人に『見て！』と教える", "喜びを誰かと分かち合いたい共感タイプ。周囲から愛される存在です。"),
            ("スマホで写真を撮ろうとする", "思い出や記録を大切にするタイプ。計画性とセンスの良さが光ります。"),
            ("ただ静かに見とれる", "感性が豊かで心に余裕があるタイプ。一緒にいると相手を癒やす雰囲気を持っています。"),
        ],
    },
    {
        "q": "魔法の扉が4つあります。直感で開けたい扉の色は？",
        "options": [
            ("情熱の赤い扉", "エネルギーと行動力にあふれるリーダー気質。決めたら迷わず進みます。"),
            ("静かな青い扉", "冷静で知的な分析タイプ。困ったときに頼られる存在です。"),
            ("優しい緑の扉", "調和と癒やしを大切にする平和主義者。居心地の良い空間を作る天才。"),
            ("神秘的な紫の扉", "直感力が鋭くミステリアスな魅力の持ち主。芸術や物語に惹かれやすいです。"),
        ],
    },
    {
        "q": "旅の相棒として1匹だけ連れていけるとしたら、どれを選ぶ？",
        "options": [
            ("空を偵察してくれるフクロウ", "先を見通す力がある戦略家タイプ。俯瞰して物事を見られます。"),
            ("足が速くて元気な子犬", "愛情深くフレンドリー。人懐っこさで誰とでもすぐ打ち解けます。"),
            ("気まぐれだけど賢い黒猫", "マイペースで自立心の強いタイプ。自分の美学をしっかり持っています。"),
            ("不思議と幸運を呼ぶ白キツネ", "直感とひらめきで道を開くタイプ。ここぞという時の運の強さが抜群。"),
        ],
    },
)


class TopicView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=600)

    @discord.ui.button(label="トークテーマ", style=discord.ButtonStyle.primary, emoji="💬")
    async def talk_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        embed = _build_talk_embed()
        await interaction.response.edit_message(embed=embed, view=TopicView())

    @discord.ui.button(label="究極の二択", style=discord.ButtonStyle.success, emoji="⚖️")
    async def choice_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        a, b = random.choice(ULTIMATE_CHOICES)
        view = TwoChoiceVoteView(a, b)
        await interaction.response.edit_message(embed=view.build_embed(), view=view)

    @discord.ui.button(label="心理テスト", style=discord.ButtonStyle.secondary, emoji="🔮")
    async def psych_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        test = random.choice(PSYCH_TESTS)
        view = PsychTestView(test)
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class TwoChoiceVoteView(discord.ui.View):
    def __init__(self, opt_a: str, opt_b: str) -> None:
        super().__init__(timeout=600)
        self.opt_a = opt_a
        self.opt_b = opt_b
        self.votes_a: set[int] = set()
        self.votes_b: set[int] = set()

    def build_embed(self) -> discord.Embed:
        na, nb = len(self.votes_a), len(self.votes_b)
        tot = na + nb
        pa = int(round(na / tot * 100)) if tot else 0
        pb = int(round(nb / tot * 100)) if tot else 0
        return discord.Embed(
            title="⚖️ 究極の二択！あなたはどっち？",
            description=(
                f"🅰️ **{self.opt_a}** — `{na}票 ({pa}%)`\n"
                f"🅱️ **{self.opt_b}** — `{nb}票 ({pb}%)`\n\n"
                "下のボタンで投票＆VCで理由を語ってみよう！"
            ),
            color=0x58B9FF,
        )

    @discord.ui.button(label="A派！", style=discord.ButtonStyle.primary, emoji="🅰️")
    async def vote_a(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        uid = interaction.user.id
        self.votes_b.discard(uid)
        self.votes_a.add(uid)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="B派！", style=discord.ButtonStyle.danger, emoji="🅱️")
    async def vote_b(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        uid = interaction.user.id
        self.votes_a.discard(uid)
        self.votes_b.add(uid)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="次の二択", style=discord.ButtonStyle.secondary, emoji="🎲")
    async def next_choice(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        a, b = random.choice(ULTIMATE_CHOICES)
        view = TwoChoiceVoteView(a, b)
        await interaction.response.edit_message(embed=view.build_embed(), view=view)

    @discord.ui.button(label="話題ガチャへ", style=discord.ButtonStyle.secondary, emoji="💬")
    async def to_talk(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await interaction.response.edit_message(embed=_build_talk_embed(), view=TopicView())


class PsychTestView(discord.ui.View):
    def __init__(self, test: dict[str, object]) -> None:
        super().__init__(timeout=600)
        self.test = test
        options: list[tuple[str, str]] = list(test["options"])  # type: ignore[arg-type]
        for idx, (label, result) in enumerate(options):
            btn = discord.ui.Button(label=f"{idx + 1}. {label}"[:80], style=discord.ButtonStyle.primary, row=idx // 2)

            async def _cb(interaction: discord.Interaction, _l: str = label, _r: str = result) -> None:
                await interaction.response.send_message(
                    f"🔮 **診断結果（選択：{_l}）**\n{_r}",
                    ephemeral=True,
                )

            btn.callback = _cb
            self.add_item(btn)

        next_btn = discord.ui.Button(label="別の心理テスト", style=discord.ButtonStyle.secondary, emoji="🔮", row=2)

        async def _next(interaction: discord.Interaction) -> None:
            nxt = random.choice(PSYCH_TESTS)
            v = PsychTestView(nxt)
            await interaction.response.edit_message(embed=v.build_embed(), view=v)

        next_btn.callback = _next
        self.add_item(next_btn)

    def build_embed(self) -> discord.Embed:
        return discord.Embed(
            title="🔮 心理テスト",
            description=f"**Q. {self.test['q']}**\n\n直感で下のボタンを選んでください（結果はあなただけに表示されます）！",
            color=0xB388FF,
        )


def _build_talk_embed() -> discord.Embed:
    theme = random.choice(TALK_THEMES)
    return discord.Embed(
        title="🎲 VC・雑談 話題ガチャ",
        description=f"### 「{theme}」\n\n通話やチャットでみんなで話してみよう！",
        color=0xFF9F68,
    )


class TopicCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="topic", description="VC・雑談向けの話題ガチャ、究極の二択、心理テストを出題します")
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="💬 トークテーマ", value="talk"),
            app_commands.Choice(name="⚖️ 究極の二択（投票付き）", value="choice"),
            app_commands.Choice(name="🔮 心理テスト", value="psych"),
        ]
    )
    @app_commands.guild_only()
    async def topic(
        self,
        interaction: discord.Interaction,
        mode: app_commands.Choice[str] | None = None,
    ) -> None:
        selected = mode.value if mode else "talk"
        if selected == "choice":
            a, b = random.choice(ULTIMATE_CHOICES)
            view = TwoChoiceVoteView(a, b)
            await interaction.response.send_message(embed=view.build_embed(), view=view)
        elif selected == "psych":
            test = random.choice(PSYCH_TESTS)
            view = PsychTestView(test)
            await interaction.response.send_message(embed=view.build_embed(), view=view)
        else:
            await interaction.response.send_message(embed=_build_talk_embed(), view=TopicView())


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(TopicCog(bot))
