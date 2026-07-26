import logging
import os
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from gif_slowmode.config_store import ConfigStore
from gif_slowmode.dashboard_server import DashboardServer
from gif_slowmode.database import ModerationDatabase
from gif_slowmode.moderation import register_moderation_commands
from gif_slowmode.notices import NoticeBroadcaster, register_notice_command
from gif_slowmode.policy import GifCooldownTracker, format_duration, is_gif_message
from gif_slowmode.single_instance import SingleInstance
from gif_slowmode.terminal import configure_logging, show_startup_animation


logger = logging.getLogger("gif-slowmode")


class GifSlowmodeBot(commands.Bot):
    def __init__(
        self,
        settings: ConfigStore,
        database: ModerationDatabase,
    ) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.guild_commands_synced = False
        self.notice_broadcaster = NoticeBroadcaster()
        self.dashboard = DashboardServer(
            self,
            database,
            settings,
            self.notice_broadcaster,
            Path(__file__).parent / "dashboard_dist",
            host=os.getenv("DASHBOARD_HOST", "127.0.0.1"),
            port=int(os.getenv("DASHBOARD_PORT", "8080")),
        )

    async def setup_hook(self) -> None:
        guild_id = os.getenv("DISCORD_GUILD_ID")
        if guild_id:
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(
                "Registered %s command(s) in test server %s: %s",
                len(synced),
                guild_id,
                ", ".join(f"/{command.name}" for command in synced),
            )
        else:
            synced = await self.tree.sync()
            logger.info(
                "Registered %s global command(s): %s",
                len(synced),
                ", ".join(f"/{command.name}" for command in synced),
            )
        await self.dashboard.start()

    async def sync_commands_to_connected_guilds(self) -> None:
        if self.guild_commands_synced:
            return

        expected_names = {command.name for command in self.tree.get_commands()}
        for guild in self.guilds:
            guild_object = discord.Object(id=guild.id)
            self.tree.copy_global_to(guild=guild_object)
            synced = await self.tree.sync(guild=guild_object)
            synced_names = {command.name for command in synced}
            missing_names = expected_names - synced_names
            if missing_names:
                raise RuntimeError(
                    f"Discord did not register these commands in {guild.name}: "
                    f"{', '.join(sorted(missing_names))}"
                )
            logger.info(
                "Registered %s immediate command(s) in %s: %s",
                len(synced),
                guild.name,
                ", ".join(f"/{command.name}" for command in synced),
            )

        self.guild_commands_synced = True

    async def close(self) -> None:
        await self.notice_broadcaster.close()
        await self.dashboard.stop()
        await super().close()


def create_bot(
    settings: ConfigStore,
    database: ModerationDatabase,
) -> GifSlowmodeBot:
    bot = GifSlowmodeBot(settings, database)
    cooldowns = GifCooldownTracker()
    register_moderation_commands(bot, database)
    register_notice_command(bot, database, bot.notice_broadcaster)

    @bot.tree.command(name="slowmode", description="Set the GIF cooldown in this channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(
        time="Cooldown length (use 0 to disable)",
        unit="Seconds or minutes",
    )
    @app_commands.choices(
        unit=[
            app_commands.Choice(name="secs", value="seconds"),
            app_commands.Choice(name="mins", value="minutes"),
        ]
    )
    async def slowmode(
        interaction: discord.Interaction,
        time: app_commands.Range[int, 0],
        unit: app_commands.Choice[str],
    ) -> None:
        if interaction.guild is None or not interaction.permissions.administrator:
            await interaction.response.send_message(
                "Only server administrators can change the GIF slowmode.",
                ephemeral=True,
            )
            return

        if interaction.channel_id is None:
            await interaction.response.send_message(
                "This command must be used in a server channel.",
                ephemeral=True,
            )
            return

        seconds = time * (60 if unit.value == "minutes" else 1)
        settings.set_cooldown_seconds(interaction.channel_id, seconds)

        response = (
            "GIF slowmode is now disabled in this channel."
            if seconds == 0
            else f"GIF slowmode is now **{format_duration(seconds)}** in this channel."
        )
        await interaction.response.send_message(response, ephemeral=True)

    @bot.event
    async def on_ready() -> None:
        await bot.sync_commands_to_connected_guilds()
        members = (
            (
                guild.id,
                member.id,
                member.name,
                member.display_name,
                str(member.display_avatar.url),
            )
            for guild in bot.guilds
            for member in guild.members
            if not member.bot
        )
        database.upsert_members(members)
        if bot.user is not None:
            logger.info("GIF Slowmode is online as %s", bot.user)

    @bot.event
    async def on_member_join(member: discord.Member) -> None:
        if member.bot:
            return
        database.upsert_member(
            member.guild.id,
            member.id,
            member.name,
            member.display_name,
            str(member.display_avatar.url),
        )

    @bot.event
    async def on_message(message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return

        is_gif = is_gif_message(message)
        database.record_message(
            message.guild.id,
            message.author.id,
            message.author.name,
            message.author.display_name,
            str(message.author.display_avatar.url),
            is_gif,
        )

        cooldown_seconds = settings.get_cooldown_seconds(message.channel.id)
        if cooldown_seconds == 0 or not is_gif:
            return

        blocked = cooldowns.record(
            message.channel.id,
            message.author.id,
            cooldown_seconds,
        )
        if not blocked:
            return

        try:
            await message.delete()
        except discord.HTTPException:
            logger.exception("Could not delete message %s", message.id)
            return
        database.record_gif_removed(message.guild.id, message.author.id)

        channel_name = getattr(message.channel, "name", "unknown")
        embed = discord.Embed(
            title="GIF slowmode",
            description=(
                "Your GIF was removed because you posted another one before "
                "the channel cooldown ended."
            ),
            color=discord.Color.blurple(),
        )
        embed.add_field(name="Server", value=message.guild.name, inline=True)
        embed.add_field(name="Channel", value=f"#{channel_name}", inline=True)
        embed.add_field(
            name="Cooldown restarted",
            value=format_duration(cooldown_seconds),
            inline=False,
        )
        embed.set_footer(
            text="Please wait for the cooldown to finish before sending another GIF."
        )
        embed.timestamp = discord.utils.utcnow()

        try:
            await message.author.send(embed=embed)
        except discord.HTTPException as error:
            logger.warning("Could not DM user %s: %s", message.author.id, error)

    return bot


def main() -> None:
    load_dotenv()
    configure_logging()
    show_startup_animation()
    instance = SingleInstance(
        Path(os.getenv("PID_FILE", "./data/gif-slowmode.pid")),
        Path(__file__).parent,
    )
    instance.acquire()
    database: ModerationDatabase | None = None
    try:
        token = os.getenv("DISCORD_TOKEN")
        if not token:
            raise RuntimeError("DISCORD_TOKEN must be set")

        settings = ConfigStore(Path(os.getenv("DATA_FILE", "./data/settings.json")))
        settings.load()
        database = ModerationDatabase(Path(os.getenv("DATABASE_FILE", "./data/moderation.db")))
        database.initialize()
        create_bot(settings, database).run(token, log_handler=None)
    finally:
        if database is not None:
            database.close()
        instance.release()


if __name__ == "__main__":
    main()
