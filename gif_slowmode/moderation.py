from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from gif_slowmode.database import ModerationDatabase


DEFAULT_REASON = "No reason provided"


async def _reply_error(interaction: discord.Interaction, message: str) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def _require_permission(
    interaction: discord.Interaction,
    permission: str,
) -> bool:
    if getattr(interaction.permissions, permission, False):
        return True

    await _reply_error(interaction, "You do not have permission to use this command.")
    return False


def _hierarchy_error(
    interaction: discord.Interaction,
    member: discord.Member,
) -> str | None:
    guild = interaction.guild
    moderator = interaction.user
    if guild is None or not isinstance(moderator, discord.Member):
        return "This command must be used in a server."
    if member.id == moderator.id:
        return "You cannot use this moderation action on yourself."
    if member.id == guild.owner_id:
        return "The server owner cannot be moderated."
    if moderator.id != guild.owner_id and member.top_role >= moderator.top_role:
        return "That member has an equal or higher role than you."
    if guild.me is None or member.top_role >= guild.me.top_role:
        return "Move the bot role above that member before trying again."
    return None


def _record_member(database: ModerationDatabase, member: discord.Member) -> None:
    database.upsert_member(
        member.guild.id,
        member.id,
        member.name,
        member.display_name,
        str(member.display_avatar.url),
    )


def _record_action(
    database: ModerationDatabase,
    interaction: discord.Interaction,
    action: str,
    target_user_id: int | None,
    target_name: str,
    reason: str,
) -> None:
    if interaction.guild is None:
        return
    database.add_action(
        interaction.guild.id,
        target_user_id,
        target_name,
        interaction.user.id,
        str(interaction.user),
        action,
        reason,
    )


def register_moderation_commands(
    bot: commands.Bot,
    database: ModerationDatabase,
) -> None:
    @bot.tree.command(name="warn", description="Warn a server member")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(member="Member to warn", reason="Reason for the warning")
    async def warn(
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = DEFAULT_REASON,
    ) -> None:
        if not await _require_permission(interaction, "moderate_members"):
            return
        if error := _hierarchy_error(interaction, member):
            await _reply_error(interaction, error)
            return

        _record_member(database, member)
        _record_action(database, interaction, "warn", member.id, str(member), reason)

        embed = discord.Embed(
            title="You received a warning",
            description=reason,
            color=discord.Color.orange(),
            timestamp=discord.utils.utcnow(),
        )
        if interaction.guild is not None:
            embed.add_field(name="Server", value=interaction.guild.name)
        embed.set_footer(text=f"Moderator: {interaction.user}")
        try:
            await member.send(embed=embed)
        except discord.HTTPException:
            pass

        await interaction.response.send_message(
            f"Warned {member.mention}: {reason}",
            ephemeral=True,
        )

    @bot.tree.command(name="warnings", description="View a member's recent warnings")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(member="Member whose warnings you want to view")
    async def warnings(
        interaction: discord.Interaction,
        member: discord.Member,
    ) -> None:
        if not await _require_permission(interaction, "moderate_members"):
            return
        if interaction.guild is None:
            return

        records = database.get_warnings(interaction.guild.id, member.id)
        if not records:
            await interaction.response.send_message(
                f"{member.mention} has no recorded warnings.",
                ephemeral=True,
            )
            return

        lines = [
            f"**{index}.** {record['reason']} — {record['moderator_name']}"
            for index, record in enumerate(records, start=1)
        ]
        embed = discord.Embed(
            title=f"Warnings for {member}",
            description="\n".join(lines),
            color=discord.Color.orange(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(name="purge", description="Delete recent messages in this channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.describe(amount="Number of recent messages to delete")
    async def purge(
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 100],
    ) -> None:
        if not await _require_permission(interaction, "manage_messages"):
            return
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await _reply_error(interaction, "This command only works in text channels.")
            return

        await interaction.response.defer(ephemeral=True)
        try:
            deleted = await channel.purge(
                limit=amount,
                reason=f"Purged by {interaction.user}",
            )
        except discord.HTTPException as error:
            await _reply_error(interaction, f"Could not purge messages: {error}")
            return

        _record_action(
            database,
            interaction,
            "purge",
            None,
            f"#{channel.name}",
            f"Deleted {len(deleted)} messages",
        )
        await interaction.followup.send(
            f"Deleted {len(deleted)} message(s).",
            ephemeral=True,
        )

    @bot.tree.command(name="timeout", description="Temporarily timeout a server member")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(
        member="Member to timeout",
        minutes="Timeout length in minutes (maximum 28 days)",
        reason="Reason for the timeout",
    )
    async def timeout(
        interaction: discord.Interaction,
        member: discord.Member,
        minutes: app_commands.Range[int, 1, 40320],
        reason: str = DEFAULT_REASON,
    ) -> None:
        if not await _require_permission(interaction, "moderate_members"):
            return
        if error := _hierarchy_error(interaction, member):
            await _reply_error(interaction, error)
            return

        try:
            await member.timeout(timedelta(minutes=minutes), reason=reason)
        except discord.HTTPException as error:
            await _reply_error(interaction, f"Could not timeout that member: {error}")
            return

        _record_member(database, member)
        _record_action(database, interaction, "timeout", member.id, str(member), reason)
        await interaction.response.send_message(
            f"Timed out {member.mention} for {minutes} minute(s).",
            ephemeral=True,
        )

    @bot.tree.command(name="untimeout", description="Remove a member's timeout")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(member="Member whose timeout should be removed", reason="Reason")
    async def untimeout(
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = DEFAULT_REASON,
    ) -> None:
        if not await _require_permission(interaction, "moderate_members"):
            return
        if error := _hierarchy_error(interaction, member):
            await _reply_error(interaction, error)
            return

        try:
            await member.timeout(None, reason=reason)
        except discord.HTTPException as error:
            await _reply_error(interaction, f"Could not remove that timeout: {error}")
            return

        _record_member(database, member)
        _record_action(database, interaction, "untimeout", member.id, str(member), reason)
        await interaction.response.send_message(
            f"Removed the timeout from {member.mention}.",
            ephemeral=True,
        )

    @bot.tree.command(name="kick", description="Kick a member from the server")
    @app_commands.guild_only()
    @app_commands.default_permissions(kick_members=True)
    @app_commands.describe(member="Member to kick", reason="Reason for the kick")
    async def kick(
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = DEFAULT_REASON,
    ) -> None:
        if not await _require_permission(interaction, "kick_members"):
            return
        if error := _hierarchy_error(interaction, member):
            await _reply_error(interaction, error)
            return

        try:
            await member.kick(reason=reason)
        except discord.HTTPException as error:
            await _reply_error(interaction, f"Could not kick that member: {error}")
            return

        _record_member(database, member)
        _record_action(database, interaction, "kick", member.id, str(member), reason)
        await interaction.response.send_message(
            f"Kicked **{member}**.",
            ephemeral=True,
        )

    @bot.tree.command(name="ban", description="Ban a member from the server")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.describe(member="Member to ban", reason="Reason for the ban")
    async def ban(
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = DEFAULT_REASON,
    ) -> None:
        if not await _require_permission(interaction, "ban_members"):
            return
        if error := _hierarchy_error(interaction, member):
            await _reply_error(interaction, error)
            return

        try:
            await member.ban(delete_message_seconds=0, reason=reason)
        except discord.HTTPException as error:
            await _reply_error(interaction, f"Could not ban that member: {error}")
            return

        _record_member(database, member)
        _record_action(database, interaction, "ban", member.id, str(member), reason)
        await interaction.response.send_message(
            f"Banned **{member}**.",
            ephemeral=True,
        )

    @bot.tree.command(name="unban", description="Unban a user by Discord user ID")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.describe(user_id="Discord user ID to unban", reason="Reason")
    async def unban(
        interaction: discord.Interaction,
        user_id: str,
        reason: str = DEFAULT_REASON,
    ) -> None:
        if not await _require_permission(interaction, "ban_members"):
            return
        if interaction.guild is None:
            return

        try:
            user = await bot.fetch_user(int(user_id))
            await interaction.guild.unban(user, reason=reason)
        except ValueError:
            await _reply_error(interaction, "Enter a valid numeric Discord user ID.")
            return
        except discord.NotFound:
            await _reply_error(interaction, "That user is not banned from this server.")
            return
        except discord.HTTPException as error:
            await _reply_error(interaction, f"Could not unban that user: {error}")
            return

        _record_action(database, interaction, "unban", user.id, str(user), reason)
        await interaction.response.send_message(
            f"Unbanned **{user}**.",
            ephemeral=True,
        )
