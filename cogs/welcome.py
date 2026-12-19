from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from utils.config import get_guild_config, update_guild_config

DEFAULT_WELCOME_MSG = (
    "### 🌙{server}へようこそ！ 🌙\n\n"
    "{mention} さんがいらっしゃいました！\n"
    "ご参加ありがとうございます✨\n\n"
    "まずはルールをご確認いただき、『ルールに同意する』ボタンを押してください。\n"
    "その後、案内に沿って登録を進めてください。"
)
DEFAULT_LEAVE_MSG = "**{user}** さんが **{server}** から退出しました。（残り **{count}人**）"


def _format_message(template: str, member: discord.Member) -> str:
    return (
        template.replace("\\n", "\n")
        .replace("{mention}", member.mention)
        .replace("{user}", member.display_name)
        .replace("{server}", member.guild.name)
        .replace("{count}", str(member.guild.member_count or len(member.guild.members)))
    )


class WelcomeCog(commands.Cog):
    """入退室通知（ウェルカムメッセージ・退出ログ）を管理するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        conf = get_guild_config(member.guild.id)
        channel_id = conf.get("welcome_channel_id")
        if not channel_id:
            return

        channel = member.guild.get_channel(int(channel_id))
        if not isinstance(channel, discord.TextChannel):
            return

        template = conf.get("welcome_message") or DEFAULT_WELCOME_MSG
        content = _format_message(template, member)

        try:
            await channel.send(content=content)
        except discord.Forbidden:
            pass

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        conf = get_guild_config(member.guild.id)
        channel_id = conf.get("leave_channel_id")
        if not channel_id:
            return

        channel = member.guild.get_channel(int(channel_id))
        if not isinstance(channel, discord.TextChannel):
            return

        template = conf.get("leave_message") or DEFAULT_LEAVE_MSG
        embed = discord.Embed(
            title="🚪 メンバーが退出しました",
            description=_format_message(template, member),
            color=discord.Color.orange(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text=f"ID: {member.id}")

        try:
            await channel.send(embed=embed)
        except discord.Forbidden:
            pass

    @app_commands.command(
        name="welcome_set",
        description="入室通知（ウェルカムメッセージ）を送るチャンネルとメッセージを設定します",
    )
    @app_commands.describe(
        channel="入室通知を送信するテキストチャンネル",
        message="カスタムメッセージ（省略時は標準のようこそメッセージ。\\n で改行、{mention}, {user}, {server}, {count} が使えます）",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def welcome_set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message: str | None = None,
    ) -> None:
        assert interaction.guild is not None
        updates = {
            "welcome_channel_id": channel.id,
            "welcome_message": message or DEFAULT_WELCOME_MSG,
        }
        update_guild_config(interaction.guild.id, updates)
        await interaction.response.send_message(
            f"✅ 入室通知を {channel.mention} に設定しました。\n"
            "`/welcome_test` で表示をプレビューできます。",
            ephemeral=True,
        )

    @app_commands.command(
        name="welcome_test",
        description="設定中のウェルカムメッセージをテスト送信します",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def welcome_test(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        assert isinstance(interaction.user, discord.Member)

        conf = get_guild_config(interaction.guild.id)
        channel_id = conf.get("welcome_channel_id")
        if not channel_id:
            await interaction.response.send_message(
                "⚠️ 先に `/welcome_set` で入室通知チャンネルを設定してください。",
                ephemeral=True,
            )
            return

        channel = interaction.guild.get_channel(int(channel_id))
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "⚠️ 設定されたチャンネルが見つかりませんでした。",
                ephemeral=True,
            )
            return

        template = conf.get("welcome_message") or DEFAULT_WELCOME_MSG
        content = _format_message(template, interaction.user)
        try:
            await channel.send(content=content)
            await interaction.response.send_message(
                f"✅ {channel.mention} にテスト送信しました。", ephemeral=True
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                f"❌ {channel.mention} への送信権限がありません。", ephemeral=True
            )

    @app_commands.command(name="leave_set", description="退出通知を送るチャンネルとメッセージを設定します")
    @app_commands.describe(
        channel="退出通知を送信するテキストチャンネル",
        message="カスタムメッセージ（省略可。{user}, {server}, {count} が使えます）",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def leave_set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message: str | None = None,
    ) -> None:
        assert interaction.guild is not None
        updates = {
            "leave_channel_id": channel.id,
            "leave_message": message or DEFAULT_LEAVE_MSG,
        }
        update_guild_config(interaction.guild.id, updates)
        await interaction.response.send_message(
            f"✅ 退出通知を {channel.mention} に設定しました。\n"
            f"メッセージ: `{updates['leave_message']}`",
            ephemeral=True,
        )

    @app_commands.command(name="notify_status", description="現在の入退室通知設定を確認します")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def notify_status(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        conf = get_guild_config(interaction.guild.id)

        welcome_ch = conf.get("welcome_channel_id")
        leave_ch = conf.get("leave_channel_id")

        embed = discord.Embed(title="⚙️ 入退室通知の設定状況", color=discord.Color.blurple())
        embed.add_field(
            name="入室通知",
            value=(
                f"チャンネル: <#{welcome_ch}>\nメッセージ:\n```\n{conf.get('welcome_message', DEFAULT_WELCOME_MSG)}\n```"
                if welcome_ch
                else "未設定（オフ）"
            ),
            inline=False,
        )
        embed.add_field(
            name="退出通知",
            value=(
                f"チャンネル: <#{leave_ch}>\nメッセージ: `{conf.get('leave_message', DEFAULT_LEAVE_MSG)}`"
                if leave_ch
                else "未設定（オフ）"
            ),
            inline=False,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="notify_off", description="入退室通知をオフにします")
    @app_commands.describe(target="オフにする通知の種類")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def notify_off(
        self,
        interaction: discord.Interaction,
        target: Literal["welcome", "leave", "all"],
    ) -> None:
        assert interaction.guild is not None
        updates: dict[str, None] = {}
        if target in ("welcome", "all"):
            updates["welcome_channel_id"] = None
        if target in ("leave", "all"):
            updates["leave_channel_id"] = None

        update_guild_config(interaction.guild.id, updates)
        label_map = {"welcome": "入室通知", "leave": "退出通知", "all": "入退室通知（両方）"}
        await interaction.response.send_message(
            f"🔕 **{label_map[target]}** をオフにしました。",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(WelcomeCog(bot))
