"""マイルーム訪問＆いいね／ペットおあそび（なかよし度）／おすそわけ Cog。"""

from __future__ import annotations

import datetime
import sqlite3
import threading
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from utils.myroom import RoomStore
from utils.pets import PetStore

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SOCIAL_DB = DATA_DIR / "room_social.db"
JST = datetime.timezone(datetime.timedelta(hours=9))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS room_likes (
    guild_id INTEGER NOT NULL,
    visitor_id INTEGER NOT NULL,
    host_id INTEGER NOT NULL,
    like_date TEXT NOT NULL,
    PRIMARY KEY (guild_id, visitor_id, host_id, like_date)
);
CREATE TABLE IF NOT EXISTS pet_friendship (
    guild_id INTEGER NOT NULL,
    user_a INTEGER NOT NULL,
    user_b INTEGER NOT NULL,
    points INTEGER NOT NULL DEFAULT 0,
    last_play_date TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (guild_id, user_a, user_b)
);
"""


def _pair_order(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


class RoomSocialStore:
    def __init__(self, path: Path = SOCIAL_DB) -> None:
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

    def like_room(self, guild_id: int, visitor_id: int, host_id: int) -> tuple[bool, int]:
        today = datetime.datetime.now(JST).date().isoformat()
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO room_likes (guild_id, visitor_id, host_id, like_date) VALUES (?, ?, ?, ?)",
                (guild_id, visitor_id, host_id, today),
            )
            self._conn.commit()
            inserted = cur.rowcount > 0
            total = self._conn.execute(
                "SELECT COUNT(*) FROM room_likes WHERE guild_id = ? AND host_id = ?",
                (guild_id, host_id),
            ).fetchone()[0]
        return inserted, int(total)

    def get_likes_received(self, guild_id: int, host_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM room_likes WHERE guild_id = ? AND host_id = ?",
                (guild_id, host_id),
            ).fetchone()
        return int(row[0]) if row else 0

    def play_pets(self, guild_id: int, u1: int, u2: int) -> tuple[bool, int]:
        today = datetime.datetime.now(JST).date().isoformat()
        a, b = _pair_order(u1, u2)
        with self._lock:
            row = self._conn.execute(
                "SELECT points, last_play_date FROM pet_friendship WHERE guild_id = ? AND user_a = ? AND user_b = ?",
                (guild_id, a, b),
            ).fetchone()
            if row is not None and str(row[1]) == today:
                return False, int(row[0])
            new_pts = (int(row[0]) if row else 0) + 10
            self._conn.execute(
                """
                INSERT INTO pet_friendship (guild_id, user_a, user_b, points, last_play_date)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_a, user_b) DO UPDATE SET
                    points = excluded.points,
                    last_play_date = excluded.last_play_date
                """,
                (guild_id, a, b, new_pts, today),
            )
            self._conn.commit()
        return True, new_pts

    def get_friendship(self, guild_id: int, u1: int, u2: int) -> int:
        a, b = _pair_order(u1, u2)
        with self._lock:
            row = self._conn.execute(
                "SELECT points FROM pet_friendship WHERE guild_id = ? AND user_a = ? AND user_b = ?",
                (guild_id, a, b),
            ).fetchone()
        return int(row[0]) if row else 0

    def list_friends(self, guild_id: int, user_id: int, limit: int = 10) -> list[tuple[int, int]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT CASE WHEN user_a = ? THEN user_b ELSE user_a END AS other_id, points
                FROM pet_friendship
                WHERE guild_id = ? AND (user_a = ? OR user_b = ?)
                ORDER BY points DESC LIMIT ?
                """,
                (user_id, guild_id, user_id, user_id, limit),
            ).fetchall()
        return [(int(o), int(p)) for o, p in rows]


class RoomVisitView(discord.ui.View):
    def __init__(self, cog: RoomSocialCog, visitor_id: int, host: discord.Member) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.visitor_id = visitor_id
        self.host = host

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.visitor_id:
            await interaction.response.send_message("訪問した本人のみ操作できます。", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="いいねする（+15コイン）", style=discord.ButtonStyle.danger, emoji="❤️")
    async def like_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        ok, total = self.cog.store.like_room(interaction.guild.id, self.visitor_id, self.host.id)
        if not ok:
            await interaction.response.send_message("このお部屋には今日すでにいいね済みです！", ephemeral=True)
            return
        rstore = self.cog._room_store()
        rstore.add_coins(interaction.guild.id, self.visitor_id, 15)
        rstore.add_coins(interaction.guild.id, self.host.id, 15)
        await interaction.response.send_message(
            f"❤️ **{self.host.display_name}** のマイルームにいいねしました！（累計 **{total} いいね**）\n"
            "双方にマイルームコイン **+15** をプレゼント！",
            ephemeral=True,
        )

    @discord.ui.button(label="ペット同士を遊ばせる", style=discord.ButtonStyle.primary, emoji="🐾")
    async def play_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        pstore = self.cog._pet_store()
        my_pet = pstore.get(interaction.guild.id, self.visitor_id)
        host_pet = pstore.get(interaction.guild.id, self.host.id)
        if my_pet is None or host_pet is None:
            await interaction.response.send_message(
                "ペット同士で遊ぶには、お互いにペットを迎えている必要があります（`/pet adopt`）。",
                ephemeral=True,
            )
            return
        ok, pts = self.cog.store.play_pets(interaction.guild.id, self.visitor_id, self.host.id)
        if not ok:
            await interaction.response.send_message(
                f"今日はすでに **{host_pet.name}** と遊びました！（現在のなかよし度: **{pts}**）",
                ephemeral=True,
            )
            return
        pstore.apply_adventure_result(interaction.guild.id, self.visitor_id, xp_gain=2, food_gain=0, energy_cost=-10.0)
        pstore.apply_adventure_result(interaction.guild.id, self.host.id, xp_gain=2, food_gain=0, energy_cost=-10.0)
        await interaction.response.send_message(
            f"🐾 **{my_pet.name}** と **{host_pet.name}** が仲良く遊びました！\n"
            f"💞 なかよし度 **+10**（計 **{pts}**）＆双方のペットに成長 **+2**！",
            ephemeral=True,
        )

    @discord.ui.button(label="おすそわけ（30コイン贈る）", style=discord.ButtonStyle.success, emoji="🎁")
    async def gift_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        if interaction.guild is None:
            return
        rstore = self.cog._room_store()
        ok, bal = rstore.deduct_coins(interaction.guild.id, self.visitor_id, 30)
        if not ok:
            await interaction.response.send_message(f"コインが足りません（必要: 30 / 所持: {bal}）。", ephemeral=True)
            return
        rstore.add_coins(interaction.guild.id, self.host.id, 30)
        await interaction.response.send_message(
            f"🎁 **{self.host.display_name}** へ **30 コイン** をおすそわけしました！（あなたの残高: **{bal}**）",
            ephemeral=True,
        )


class RoomSocialCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = RoomSocialStore()
        self._fallback_room: RoomStore | None = None
        self._fallback_pet: PetStore | None = None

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

    @app_commands.command(name="room_visit", description="他メンバーのマイルームを訪問していいね・ペット遊び・おすそわけします")
    @app_commands.describe(member="訪問したいメンバー")
    @app_commands.guild_only()
    async def room_visit(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if interaction.guild is None:
            return
        if member.id == interaction.user.id:
            await interaction.response.send_message("自分以外のメンバーを選んで訪問してください！", ephemeral=True)
            return
        if member.bot:
            await interaction.response.send_message("Botの部屋には訪問できません。", ephemeral=True)
            return

        gid = interaction.guild.id
        room = self._room_store().ensure_room(gid, member.id, f"{member.display_name}の部屋")
        likes = self.store.get_likes_received(gid, member.id)
        friendship = self.store.get_friendship(gid, interaction.user.id, member.id)
        host_pet = self._pet_store().get(gid, member.id)

        embed = discord.Embed(
            title=f"🏠 {member.display_name} のマイルーム訪問",
            description=(
                f"**部屋名**: {room.name}\n"
                f"❤️ 累計いいね: **{likes}**　|　💞 ペットなかよし度: **{friendship}**\n"
                f"🐾 お部屋のペット: {f'**{host_pet.name}** (Lv.{host_pet.level})' if host_pet else 'なし'}"
            ),
            color=0xE8A0B8,
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.response.send_message(
            embed=embed,
            view=RoomVisitView(self, interaction.user.id, member),
        )

    @app_commands.command(name="room_friends", description="自分のペットなかよし度ランキングといいね獲得数を確認します")
    @app_commands.guild_only()
    async def room_friends(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid, uid = interaction.guild.id, interaction.user.id
        likes = self.store.get_likes_received(gid, uid)
        friends = self.store.list_friends(gid, uid)
        lines = []
        for idx, (oid, pts) in enumerate(friends, 1):
            m = interaction.guild.get_member(oid)
            name = m.display_name if m else f"User {oid}"
            lines.append(f"`{idx}.` **{name}** — 💞 なかよし度 **{pts}**")
        embed = discord.Embed(
            title=f"💞 {interaction.user.display_name} のマイルーム交流記録",
            description=(
                f"❤️ もらったいいね累計: **{likes}**\n\n"
                + ("\n".join(lines) if lines else "まだペット遊びの記録がありません。`/room_visit` で遊びに行こう！")
            ),
            color=0xF1948A,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RoomSocialCog(bot))
