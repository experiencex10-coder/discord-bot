"""サーバーBGM再生 Cog（4曲切替・VCループ再生・音量調整・常設コントロールパネル・無人自動退出）。"""

from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger("discord_bot.bgm")

BGM_DIR = Path(__file__).resolve().parent.parent / "assets" / "bgm"
DEFAULT_VOLUME = 0.50

BGM_TRACKS: dict[str, dict[str, str]] = {
    "main": {
        "name": "星導のファンタジー（メインBGM）",
        "emoji": "🎻",
        "file": "server_bgm.mp3",
        "desc": "ハープとフルート、ヴァイオリンが織りなすサーバー公式メインBGM",
    },
    "christmas": {
        "name": "聖夜のオルゴール＆ベル（クリスマス）",
        "emoji": "🎄",
        "file": "xmas_musicbox.mp3",
        "desc": "冬の夜に寄り添う透明感のあるクリスマス・オルゴールBGM",
    },
    "lofi_night": {
        "name": "夜更かしチル・ローファイ（雑談・作業用）",
        "emoji": "🌙",
        "file": "lofi_night.mp3",
        "desc": "まったり通話・寝落ち・作業にぴったりのエレピLo-Fiサウンド",
    },
    "starry_cafe": {
        "name": "星空カフェのピアノ（リラックス）",
        "emoji": "☕",
        "file": "starry_cafe.mp3",
        "desc": "穏やかなピアノのアルペジオが流れる落ち着いたカフェBGM",
    },
}


def _resolve_ffmpeg() -> str | None:
    """PATH上の ffmpeg を探し、なければ imageio-ffmpeg 同梱バイナリを返す。"""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _has_voice_support() -> tuple[bool, str]:
    missing: list[str] = []
    try:
        import nacl  # noqa: F401
    except ImportError:
        missing.append("PyNaCl")
    try:
        import davey  # noqa: F401
    except ImportError:
        missing.append("davey")
    return (len(missing) == 0), ", ".join(missing)


class BgmControlView(discord.ui.View):
    """常設サーバーBGMコントロールパネル（曲選択ドロップダウン＋操作ボタン／Bot再起動後も動作）。"""

    def __init__(self, cog: BgmCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

        options = [
            discord.SelectOption(
                label=info["name"],
                value=key,
                emoji=info["emoji"],
                description=info["desc"][:100],
            )
            for key, info in BGM_TRACKS.items()
        ]
        sel = discord.ui.Select(
            placeholder="🎼 流すBGMを選んで切り替え（再生中なら即チェンジ）",
            options=options,
            custom_id="bgm:panel:track_select",
            row=0,
        )
        sel.callback = self._on_select_track
        self.add_item(sel)

    async def _on_select_track(self, interaction: discord.Interaction) -> None:
        track_key = interaction.data["values"][0]  # type: ignore[index]
        await self.cog.start_bgm(interaction, track_key=track_key)

    @discord.ui.button(label="BGM再生 / ループ", style=discord.ButtonStyle.success, emoji="🎵", custom_id="bgm:panel:play", row=1)
    async def play_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.start_bgm(interaction)

    @discord.ui.button(label="一時停止 / 再開", style=discord.ButtonStyle.primary, emoji="⏸️", custom_id="bgm:panel:toggle", row=1)
    async def toggle_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.toggle_pause(interaction)

    @discord.ui.button(label="音量 -10%", style=discord.ButtonStyle.secondary, emoji="🔉", custom_id="bgm:panel:voldown", row=1)
    async def voldown_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.adjust_volume(interaction, -10)

    @discord.ui.button(label="音量 +10%", style=discord.ButtonStyle.secondary, emoji="🔊", custom_id="bgm:panel:volup", row=1)
    async def volup_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.adjust_volume(interaction, +10)

    @discord.ui.button(label="停止・退出", style=discord.ButtonStyle.danger, emoji="⏹️", custom_id="bgm:panel:stop", row=1)
    async def stop_btn(self, interaction: discord.Interaction, _btn: discord.ui.Button) -> None:
        await self.cog.stop_bgm(interaction)


class BgmCog(
    commands.GroupCog,
    group_name="bgm",
    group_description="サーバーBGM（4曲切替）のVCループ再生・音量調整・停止",
):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__()
        self.bot = bot
        self._volumes: dict[int, float] = {}
        self._current_track: dict[int, str] = {}
        self._looping: set[int] = set()
        self._play_gen: dict[int, int] = {}

    def _get_volume(self, guild_id: int) -> float:
        return self._volumes.get(guild_id, DEFAULT_VOLUME)

    def _get_track_key(self, guild_id: int) -> str:
        key = self._current_track.get(guild_id, "main")
        return key if key in BGM_TRACKS else "main"

    def _track_path(self, track_key: str) -> Path:
        return BGM_DIR / BGM_TRACKS[track_key]["file"]

    def _build_source(self, guild_id: int, track_key: str, ffmpeg_exe: str) -> discord.PCMVolumeTransformer:
        raw = discord.FFmpegPCMAudio(
            str(self._track_path(track_key)),
            executable=ffmpeg_exe,
            before_options="-stream_loop -1 -nostdin",
            options="-vn",
        )
        return discord.PCMVolumeTransformer(raw, volume=self._get_volume(guild_id))

    async def _start_playback(self, guild: discord.Guild, vc: discord.VoiceClient, track_key: str, ffmpeg_exe: str) -> None:
        self._current_track[guild.id] = track_key
        gen = self._play_gen.get(guild.id, 0) + 1
        self._play_gen[guild.id] = gen
        self._looping.discard(guild.id)
        if vc.is_playing() or vc.is_paused():
            vc.stop()
            await asyncio.sleep(0.3)
        self._looping.add(guild.id)

        def _after(err: Exception | None) -> None:
            if err:
                logger.error("BGM再生中にエラーが発生しました (guild=%s): %s", guild.id, err)
            if (
                guild.id in self._looping
                and self._play_gen.get(guild.id) == gen
                and vc.is_connected()
            ):
                try:
                    src = self._build_source(guild.id, track_key, ffmpeg_exe)
                    vc.play(src, after=_after)
                except Exception:
                    logger.warning("BGMループ再開に失敗しました", exc_info=True)

        source = self._build_source(guild.id, track_key, ffmpeg_exe)
        vc.play(source, after=_after)
        logger.info(
            "BGM再生開始: guild=%s vc=%s track=%s opus=%s is_playing=%s ffmpeg=%s",
            guild.id,
            vc.channel,
            track_key,
            discord.opus.is_loaded(),
            vc.is_playing(),
            ffmpeg_exe,
        )

    async def start_bgm(
        self,
        interaction: discord.Interaction,
        channel: discord.VoiceChannel | None = None,
        volume_percent: int | None = None,
        track_key: str | None = None,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("サーバー内でのみ使用できます。", ephemeral=True)
            return

        guild = interaction.guild
        chosen = track_key if (track_key and track_key in BGM_TRACKS) else self._get_track_key(guild.id)
        bgm_path = self._track_path(chosen)
        if not bgm_path.exists():
            await interaction.response.send_message(
                f"❌ BGMファイル（`assets/bgm/{BGM_TRACKS[chosen]['file']}`）が見つかりません。",
                ephemeral=True,
            )
            return

        voice_ok, missing_libs = _has_voice_support()
        if not voice_ok:
            await interaction.response.send_message(
                f"❌ VC再生に必要なライブラリ（`{missing_libs}`）がサーバー環境に未インストールです。\n"
                "サーバー側で `pip install -r requirements.txt` を実行して Bot を再起動してください。",
                ephemeral=True,
            )
            return

        ffmpeg_exe = _resolve_ffmpeg()
        if ffmpeg_exe is None:
            await interaction.response.send_message(
                "❌ 音声変換に必要な `ffmpeg`（または `imageio-ffmpeg`）が見つかりません。\n"
                "サーバー側で `pip install -r requirements.txt` を実行して Bot を再起動してください。",
                ephemeral=True,
            )
            return

        target_vc = channel
        if target_vc is None:
            if interaction.user.voice and isinstance(interaction.user.voice.channel, discord.VoiceChannel):
                target_vc = interaction.user.voice.channel
            elif isinstance(guild.voice_client, discord.VoiceClient) and isinstance(guild.voice_client.channel, discord.VoiceChannel):
                target_vc = guild.voice_client.channel
            else:
                await interaction.response.send_message(
                    "⚠️ 先にボイスチャンネルへ参加するか、引数 `channel` で再生先VCを指定してください。",
                    ephemeral=True,
                )
                return

        if guild.me is not None:
            perms = target_vc.permissions_for(guild.me)
            if not perms.connect or not perms.speak:
                await interaction.response.send_message(
                    f"❌ Botに {target_vc.mention} での **「接続」または「発言」権限** がありません。チャンネル権限を確認してください。",
                    ephemeral=True,
                )
                return

        if volume_percent is not None:
            self._volumes[guild.id] = max(0.05, min(1.0, volume_percent / 100.0))

        await interaction.response.defer(ephemeral=True)
        vc = guild.voice_client
        try:
            if vc is not None and isinstance(vc, discord.VoiceClient):
                if vc.channel != target_vc:
                    await vc.move_to(target_vc)
                    await asyncio.sleep(0.35)
            else:
                vc = await target_vc.connect(timeout=15.0, reconnect=True)
                await asyncio.sleep(0.45)
        except Exception as e:
            logger.exception("VC接続に失敗しました")
            await interaction.followup.send(f"❌ ボイスチャンネルに接続できませんでした: {e}", ephemeral=True)
            return

        await self._start_playback(guild, vc, chosen, ffmpeg_exe)
        info = BGM_TRACKS[chosen]
        vol_pct = int(round(self._get_volume(guild.id) * 100))
        state_note = "再生中" if vc.is_playing() else "⚠️ 再生開始に失敗した可能性があります（コンソールログを確認してください）"
        await interaction.followup.send(
            f"{info['emoji']} **{target_vc.mention}** で **『{info['name']}』** をループ再生開始しました！（音量: **{vol_pct}%** / 状態: {state_note}）",
            ephemeral=True,
        )

    async def toggle_pause(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        vc = interaction.guild.voice_client
        if not isinstance(vc, discord.VoiceClient) or not vc.is_connected():
            await interaction.response.send_message("現在BGMは再生されていません。", ephemeral=True)
            return
        if vc.is_paused():
            vc.resume()
            await interaction.response.send_message("🎵 BGMを再開しました。", ephemeral=True)
        elif vc.is_playing():
            vc.pause()
            await interaction.response.send_message("⏸️ BGMを一時停止しました。", ephemeral=True)
        else:
            await interaction.response.send_message("現在BGMは再生されていません。", ephemeral=True)

    async def adjust_volume(self, interaction: discord.Interaction, delta_percent: int | None = None, absolute_percent: int | None = None) -> None:
        if interaction.guild is None:
            return
        gid = interaction.guild.id
        cur = int(round(self._get_volume(gid) * 100))
        new_pct = absolute_percent if absolute_percent is not None else (cur + (delta_percent or 0))
        new_pct = max(5, min(100, new_pct))
        self._volumes[gid] = new_pct / 100.0

        vc = interaction.guild.voice_client
        if isinstance(vc, discord.VoiceClient) and isinstance(vc.source, discord.PCMVolumeTransformer):
            vc.source.volume = self._volumes[gid]
        await interaction.response.send_message(f"🔊 BGM音量を **{new_pct}%** に設定しました。", ephemeral=True)

    async def stop_bgm(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        gid = interaction.guild.id
        self._looping.discard(gid)
        vc = interaction.guild.voice_client
        if isinstance(vc, discord.VoiceClient) and vc.is_connected():
            if vc.is_playing() or vc.is_paused():
                vc.stop()
            await vc.disconnect(force=False)
            await interaction.response.send_message("⏹️ サーバーBGMを停止し、VCから退出しました。", ephemeral=True)
        else:
            await interaction.response.send_message("現在VCには接続していません。", ephemeral=True)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot or before.channel is None or before.channel == after.channel:
            return
        vc = member.guild.voice_client
        if not isinstance(vc, discord.VoiceClient) or not vc.is_connected() or vc.channel != before.channel:
            return
        humans = [m for m in before.channel.members if not m.bot]
        if not humans:
            self._looping.discard(member.guild.id)
            if vc.is_playing() or vc.is_paused():
                vc.stop()
            await asyncio.sleep(0.5)
            if vc.is_connected():
                await vc.disconnect(force=False)

    @app_commands.command(name="play", description="VCでサーバーBGMをループ再生します（4曲から選択可）")
    @app_commands.choices(
        track=[
            app_commands.Choice(name="🎻 星導のファンタジー（メインBGM）", value="main"),
            app_commands.Choice(name="🎄 聖夜のオルゴール＆ベル（クリスマス）", value="christmas"),
            app_commands.Choice(name="🌙 夜更かしチル・ローファイ（雑談・作業用）", value="lofi_night"),
            app_commands.Choice(name="☕ 星空カフェのピアノ（リラックス）", value="starry_cafe"),
        ]
    )
    @app_commands.describe(
        track="流すBGMの種類（省略時はメインBGM）",
        channel="再生するボイスチャンネル（省略時は自分が参加中のVC）",
        volume="音量（5〜100%、初期値25%）",
    )
    @app_commands.guild_only()
    async def play_cmd(
        self,
        interaction: discord.Interaction,
        track: app_commands.Choice[str] | None = None,
        channel: discord.VoiceChannel | None = None,
        volume: app_commands.Range[int, 5, 100] | None = None,
    ) -> None:
        await self.start_bgm(
            interaction,
            channel=channel,
            volume_percent=volume,
            track_key=track.value if track else "main",
        )

    @app_commands.command(name="volume", description="サーバーBGMの音量を調整します（5〜100%）")
    @app_commands.describe(percent="音量（5〜100%）")
    @app_commands.guild_only()
    async def volume_cmd(
        self,
        interaction: discord.Interaction,
        percent: app_commands.Range[int, 5, 100],
    ) -> None:
        await self.adjust_volume(interaction, absolute_percent=percent)

    @app_commands.command(name="pause", description="サーバーBGMを一時停止／再開します")
    @app_commands.guild_only()
    async def pause_cmd(self, interaction: discord.Interaction) -> None:
        await self.toggle_pause(interaction)

    @app_commands.command(name="stop", description="サーバーBGMを停止してVCから退出します")
    @app_commands.guild_only()
    async def stop_cmd(self, interaction: discord.Interaction) -> None:
        await self.stop_bgm(interaction)

    @app_commands.command(name="panel", description="曲切替付きの常設サーバーBGMコントロールパネルを設置します")
    @app_commands.guild_only()
    async def panel_cmd(self, interaction: discord.Interaction) -> None:
        track_lines = "\n".join(f"・{info['emoji']} **{info['name']}** — {info['desc']}" for info in BGM_TRACKS.values())
        embed = discord.Embed(
            title="🎵 サーバーBGM コントロールパネル",
            description=(
                "VCに参加した状態で下のメニューから曲を選ぶだけで、やさしい音量でループ再生します！\n\n"
                f"**🎼 収録BGM（4曲）**\n{track_lines}\n\n"
                "• 音量調整・一時停止・停止もボタンから操作できます。\n"
                "• VCから全員が退出すると自動で停止・退出します。"
            ),
            color=0x5DADE2,
        )
        await interaction.response.send_message(embed=embed, view=BgmControlView(self))


async def setup(bot: commands.Bot) -> None:
    cog = BgmCog(bot)
    bot.add_view(BgmControlView(cog))
    await bot.add_cog(cog)
