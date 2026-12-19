import logging
import os
import sys

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("discord_bot")

EXTENSIONS = (
    "cogs.welcome",
    "cogs.role_panel",
    "cogs.rooms",
    "cogs.registration",
    "cogs.tickets",
)


class ServerAdminBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        # 入退室通知（on_member_join / on_member_remove）に必要
        intents.members = True

        super().__init__(
            command_prefix="!",
            intents=intents,
        )

    async def setup_hook(self) -> None:
        for ext in EXTENSIONS:
            await self.load_extension(ext)
            logger.info("Cogを読み込みました: %s", ext)

        guild_id_raw = os.getenv("GUILD_ID", "").strip()
        if guild_id_raw.isdigit():
            guild = discord.Object(id=int(guild_id_raw))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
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
        await self.change_presence(
            activity=discord.Game(name="サーバー管理 | /room_panel")
        )


bot = ServerAdminBot()


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    if isinstance(error, app_commands.MissingPermissions):
        msg = "❌ このコマンドを実行する権限がありません。"
    elif isinstance(error, app_commands.BotMissingPermissions):
        msg = "❌ Botに必要な権限が不足しています。サーバー設定を確認してください。"
    elif isinstance(error, app_commands.CommandOnCooldown):
        msg = f"⏳ クールダウン中です。{error.retry_after:.1f}秒後にお試しください。"
    else:
        logger.exception("スラッシュコマンド実行中にエラーが発生しました", exc_info=error)
        msg = "❌ コマンドの実行中に予期しないエラーが発生しました。"

    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


def main() -> None:
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token == "your_bot_token_here":
        print(
            "エラー: .env ファイルに DISCORD_TOKEN が設定されていません。\n"
            ".env.example をコピーして .env を作成し、Botトークンを記入してください。",
            file=sys.stderr,
        )
        sys.exit(1)

    bot.run(token)


if __name__ == "__main__":
    main()
