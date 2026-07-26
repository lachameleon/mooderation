import asyncio
import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from gif_slowmode.database import ModerationDatabase


NOTICE_MAX_LENGTH = 4000
logger = logging.getLogger("gif-slowmode.notices")


class NoticeAlreadyRunning(RuntimeError):
    pass


@dataclass
class NoticeProgress:
    status: str
    total: int
    attempted: int = 0
    sent: int = 0
    failed: int = 0
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def validate_notice_message(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Notice message must be text")
    message = value.strip()
    if not message:
        raise ValueError("Enter a notice message before saving")
    if len(message) > NOTICE_MAX_LENGTH:
        raise ValueError(f"Notice message cannot exceed {NOTICE_MAX_LENGTH:,} characters")
    return message


def build_notice_embed(guild: discord.Guild, message: str) -> discord.Embed:
    embed = discord.Embed(
        title=f"Notice from {guild.name}:",
        description=message,
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    if guild.icon is not None:
        embed.set_thumbnail(url=str(guild.icon.url))
    embed.set_footer(text="Server notice")
    return embed


class NoticeBroadcaster:
    def __init__(self) -> None:
        self.progress: dict[int, NoticeProgress] = {}
        self.tasks: dict[int, asyncio.Task[NoticeProgress]] = {}

    def start(self, guild: discord.Guild, message: str) -> asyncio.Task[NoticeProgress]:
        current = self.progress.get(guild.id)
        if current is not None and current.status == "running":
            raise NoticeAlreadyRunning("A notice is already being sent in this server")

        recipients = [member for member in guild.members if not member.bot]
        progress = NoticeProgress(
            status="running",
            total=len(recipients),
            started_at=datetime.now(UTC).isoformat(),
        )
        self.progress[guild.id] = progress
        task = asyncio.create_task(
            self._deliver(guild, recipients, message, progress),
            name=f"notice-{guild.id}",
        )
        self.tasks[guild.id] = task
        return task

    async def broadcast(self, guild: discord.Guild, message: str) -> NoticeProgress:
        return await self.start(guild, message)

    def get_progress(self, guild_id: int) -> dict:
        progress = self.progress.get(guild_id)
        if progress is None:
            return NoticeProgress(status="idle", total=0).to_dict()
        return progress.to_dict()

    async def close(self) -> None:
        active_tasks = [task for task in self.tasks.values() if not task.done()]
        for task in active_tasks:
            task.cancel()
        if active_tasks:
            await asyncio.gather(*active_tasks, return_exceptions=True)

    async def _deliver(
        self,
        guild: discord.Guild,
        recipients: list[discord.Member],
        message: str,
        progress: NoticeProgress,
    ) -> NoticeProgress:
        embed = build_notice_embed(guild, message)
        try:
            for member in recipients:
                try:
                    await member.send(
                        embed=embed,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                except discord.HTTPException:
                    progress.failed += 1
                else:
                    progress.sent += 1
                progress.attempted += 1
        except asyncio.CancelledError:
            progress.status = "cancelled"
            progress.finished_at = datetime.now(UTC).isoformat()
            raise
        except Exception as error:
            progress.status = "failed"
            progress.error = str(error)
            progress.finished_at = datetime.now(UTC).isoformat()
            logger.exception("Notice broadcast failed in %s", guild.name)
            raise

        progress.status = "complete"
        progress.finished_at = datetime.now(UTC).isoformat()
        return progress


def register_notice_command(
    bot: commands.Bot,
    database: ModerationDatabase,
    broadcaster: NoticeBroadcaster,
) -> None:
    @bot.tree.command(name="notice", description="DM the saved server notice to every member")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def notice(interaction: discord.Interaction) -> None:
        if interaction.guild is None or not interaction.permissions.administrator:
            await interaction.response.send_message(
                "Only server administrators can send a server notice.",
                ephemeral=True,
            )
            return

        draft = database.get_notice_draft(interaction.guild.id)
        if draft is None:
            await interaction.response.send_message(
                "Create and save a notice in the localhost dashboard first.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        try:
            progress = await broadcaster.broadcast(interaction.guild, draft["message"])
        except NoticeAlreadyRunning as error:
            await interaction.followup.send(str(error), ephemeral=True)
            return
        database.add_action(
            interaction.guild.id,
            None,
            f"{progress.attempted} server members",
            interaction.user.id,
            str(interaction.user),
            "notice",
            draft["message"],
        )
        logger.info(
            "Notice sent in %s by %s: %s delivered, %s failed",
            interaction.guild.name,
            interaction.user,
            progress.sent,
            progress.failed,
        )

        result = f"Notice delivered to **{progress.sent}** member(s)."
        if progress.failed:
            result += f" **{progress.failed}** member(s) could not be DMed."
        await interaction.followup.send(result, ephemeral=True)
