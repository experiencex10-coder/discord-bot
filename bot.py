import asyncio
import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("discord_bot")

EXTENSIONS = (
    "cogs.welcome",
    "cogs.role_panel",
    "cogs.chat_recruit",
    "cogs.rooms",
    "cogs.registration",
    "cogs.profile_edit",
    "cogs.tickets",
    "cogs.ranking",
    "cogs.pets",
    "cogs.dm_request",
    "cogs.vc_log",
    "cogs.vc_profile",
    "cogs.messenger",
    "cogs.christmas_card",
    "cogs.vc_pull",
    "cogs.pairs",
    "cogs.myroom",
    "cogs.recruit_post",
    "cogs.minecraft",
    "cogs.daily",
    "cogs.topic",
    "cogs.achievements",
    "cogs.fishing",
    "cogs.farm",
    "cogs.casino",
    "cogs.party_games",
    "cogs.room_social",
    "cogs.trade",
    "cogs.christmas_event",
    "cogs.bgm",
    "cogs.warnings",
    "cogs.pet_endgame",
    "cogs.newyear_event",
    "cogs.risudam",
)


class ServerAdminBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        # 入退室通知（on_member_join / on_member_remove）に必要
        intents.members = True
        # プロフィール本文とVC内チャットを読む。Developer Portal で MESSAGE CONTENT INTENT をオンにする。
        intents.message_content = True

        super().__init__(
            command_prefix="!",
            intents=intents,
        )

    async def setup_hook(self) -> None:
        self.loop.create_task(self._watch_loop_lag())
        for ext in EXTENSIONS:
            await self.load_extension(ext)
            logger.info("Cogを読み込みました: %s", ext)

        guild_id_raw = os.getenv("GUILD_ID", "").strip()
        if guild_id_raw.isdigit():
            guild = discord.Object(id=int(guild_id_raw))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            # グローバル登録が残っていると同じコマンドが二重に出る
            self.tree.clear_commands(guild=None)
            await self.tree.sync()
            logger.info(
                "サーバー (ID: %s) に %d 個のスラッシュコマンドを即時同期しました。",
                guild_id_raw,
                len(synced),
            )
        else:
            synced = await self.tree.sync()
            logger.info(
                "グローバルに %d 個のスラッシュコマンドを同期しました。", len(synced)
            )

    async def on_ready(self) -> None:
        logger.info("ログイン完了: %s (ID: %s)", self.user, self.user.id if self.user else "N/A")
        try:
            app = await self.application_info()
            logger.info(
                "application id=%s interactions_endpoint=%s",
                app.id,
                app.interactions_endpoint_url,
            )
        except discord.HTTPException:
            logger.warning("アプリ情報を取得できませんでした", exc_info=True)
        await self.change_presence(
            activity=discord.Game(name="サーバー管理 | /room_panel")
        )

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        age = (discord.utils.utcnow() - interaction.created_at).total_seconds()
        name = None
        if interaction.command is not None:
            name = interaction.command.qualified_name
        elif interaction.type is discord.InteractionType.application_command:
            name = (interaction.data or {}).get("name")
        payload = interaction.data if isinstance(interaction.data, dict) else {}
        logger.info(
            "interaction受信 type=%s name=%s age=%.3f秒 id=%s app=%s token_len=%s guild=%s handler=%s",
            interaction.type,
            name,
            age,
            interaction.id,
            interaction.application_id,
            len(interaction.token or ""),
            interaction.guild_id,
            payload.get("handler"),
        )

    async def _watch_loop_lag(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            started = time.perf_counter()
            await asyncio.sleep(1)
            lag = time.perf_counter() - started - 1
            if lag > 0.5:
                logger.warning("イベントループ遅延: %.2f秒", lag)


bot = ServerAdminBot()


def _interaction_gone(error: BaseException) -> bool:
    current: BaseException | None = error
    while current is not None:
        if isinstance(current, discord.NotFound) and current.code == 10062:
            return True
        if isinstance(current, discord.HTTPException) and current.code == 40060:
            return True
        current = current.__cause__ or current.__context__
    return False


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    if _interaction_gone(error):
        logger.warning("応答前に interaction が無効になりました: %s", error, exc_info=error)
        return
    if isinstance(error, app_commands.MissingPermissions):
        msg = "❌ このコマンドを実行する権限がありません。"
    elif isinstance(error, app_commands.BotMissingPermissions):
        msg = "❌ Botに必要な権限が不足しています。サーバー設定を確認してください。"
    elif isinstance(error, app_commands.CommandOnCooldown):
        msg = f"⏳ クールダウン中です。{error.retry_after:.1f}秒後にお試しください。"
    else:
        logger.exception("スラッシュコマンド実行中にエラーが発生しました", exc_info=error)
        msg = "❌ コマンドの実行中に予期しないエラーが発生しました。"

    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except discord.HTTPException:
        logger.warning("エラーメッセージを返せませんでした", exc_info=True)


def _homepage_port_open(port: int) -> bool:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(0.3)
    try:
        return probe.connect_ex(("127.0.0.1", port)) == 0
    finally:
        probe.close()


def start_homepage() -> None:
    if os.getenv("HOMEPAGE_AUTOSTART", "1").strip().lower() in {"0", "false", "no"}:
        return
    try:
        from utils.homepage import homepage_port, homepage_url, start_public_tunnel, wait_for_homepage

        port = homepage_port()
        if not _homepage_port_open(port):
            def run() -> None:
                try:
                    from web.app import create_app

                    create_app().run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True)
                except Exception:
                    logger.warning("ホームページサーバーの起動に失敗しました（flask 未導入等の可能性）", exc_info=True)

            threading.Thread(target=run, name="homepage", daemon=True).start()
            if not wait_for_homepage(port):
                logger.warning("ホームページの起動を確認できませんでした")
                return
            logger.info("ホームページを起動しました")
        else:
            logger.info("ホームページはすでに起動しています")

        public = start_public_tunnel()
        if public:
            logger.info("ホームページの公開URL: %s", public)
        else:
            logger.warning("公開URLを用意できませんでした。いまの住所: %s", homepage_url())
    except Exception:
        logger.warning("ホームページ自動起動をスキップしました", exc_info=True)


def main() -> None:
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token == "your_bot_token_here":
        print(
            "エラー: .env ファイルに DISCORD_TOKEN が設定されていません。\n"
            ".env.example をコピーして .env を作成し、Botトークンを記入してください。",
            file=sys.stderr,
        )
        sys.exit(1)

    start_homepage()
    bot.run(token)


if __name__ == "__main__":
    main()
