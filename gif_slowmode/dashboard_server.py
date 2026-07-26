import asyncio
import logging
from datetime import timedelta
from pathlib import Path

import discord
from aiohttp import web

from gif_slowmode.config_store import ConfigStore
from gif_slowmode.database import ModerationDatabase
from gif_slowmode.notices import (
    NoticeAlreadyRunning,
    NoticeBroadcaster,
    NoticeProgress,
    validate_notice_message,
)
from gif_slowmode.oauth import DashboardSession, DiscordOAuth


logger = logging.getLogger("gif-slowmode.dashboard")


class DashboardServer:
    def __init__(
        self,
        bot: discord.Client,
        database: ModerationDatabase,
        settings: ConfigStore,
        notice_broadcaster: NoticeBroadcaster,
        static_directory: str | Path,
        host: str = "127.0.0.1",
        port: int = 8080,
    ) -> None:
        self.bot = bot
        self.database = database
        self.settings = settings
        self.notice_broadcaster = notice_broadcaster
        self.static_directory = Path(static_directory)
        self.host = host
        self.port = port
        self.runner: web.AppRunner | None = None
        self.oauth = DiscordOAuth()

    async def start(self) -> None:
        application = web.Application(middlewares=[self._security_headers])
        application.router.add_get("/api/health", self._health)
        application.router.add_get("/api/auth/me", self._auth_me)
        application.router.add_get("/auth/login", self._auth_login)
        application.router.add_get("/auth/callback", self._auth_callback)
        application.router.add_post("/auth/logout", self._auth_logout)
        application.router.add_get("/api/servers", self._servers)
        application.router.add_get(
            "/api/servers/{guild_id}/dashboard",
            self._server_dashboard,
        )
        application.router.add_post(
            "/api/servers/{guild_id}/moderation",
            self._moderate,
        )
        application.router.add_put(
            "/api/servers/{guild_id}/notice",
            self._save_notice,
        )
        application.router.add_post(
            "/api/servers/{guild_id}/notice/send",
            self._send_notice,
        )
        application.router.add_get(
            "/api/servers/{guild_id}/notice/progress",
            self._notice_progress,
        )

        assets_directory = self.static_directory / "assets"
        if assets_directory.is_dir():
            application.router.add_static("/assets", assets_directory)
        application.router.add_get("/{path:.*}", self._index)

        self.runner = web.AppRunner(application)
        await self.runner.setup()
        site = web.TCPSite(self.runner, self.host, self.port)
        await site.start()
        logger.info("Dashboard available at http://%s:%s", self.host, self.port)
        if self.oauth.config.is_configured:
            logger.info("Discord OAuth administrator access is enabled")
        else:
            logger.warning(
                "Dashboard locked: configure DISCORD_CLIENT_ID, "
                "DISCORD_CLIENT_SECRET, and DISCORD_REDIRECT_URI"
            )

    @web.middleware
    async def _security_headers(
        self,
        request: web.Request,
        handler,
    ) -> web.StreamResponse:
        try:
            response = await handler(request)
        except web.HTTPException as error:
            response = error
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https://cdn.discordapp.com data:; "
            "script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        if request.path.startswith(("/api/", "/auth/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    async def stop(self) -> None:
        if self.runner is not None:
            await self.runner.cleanup()
            self.runner = None
        await self.oauth.close()

    async def _health(self, _request: web.Request) -> web.Response:
        return web.json_response(
            {
                "status": "ok",
                "bot_ready": self.bot.is_ready(),
                "servers": len(self.bot.guilds),
                "registered_commands": sorted(
                    command.name for command in self.bot.tree.get_commands()
                ),
            }
        )

    async def _auth_me(self, request: web.Request) -> web.Response:
        session = self.oauth.get_session(request)
        return web.json_response(
            {
                "configured": self.oauth.config.is_configured,
                "authenticated": session is not None,
                "user": session.public_user() if session else None,
                "csrf_token": session.csrf_token if session else None,
            }
        )

    async def _auth_login(self, _request: web.Request) -> web.Response:
        return self.oauth.login_response()

    async def _auth_callback(self, request: web.Request) -> web.Response:
        return await self.oauth.callback_response(request)

    async def _auth_logout(self, request: web.Request) -> web.Response:
        session = self.oauth.require_session(request)
        self.oauth.require_csrf(request, session)
        return self.oauth.logout_response(request)

    async def _servers(self, request: web.Request) -> web.Response:
        session = self.oauth.require_session(request)
        administrator_guild_ids = await self.oauth.administrator_guild_ids(session)
        servers = [
            self._server_summary(guild)
            for guild in self.bot.guilds
            if str(guild.id) in administrator_guild_ids
        ]
        servers.sort(key=lambda server: server["name"].casefold())
        return web.json_response(
            {
                "access_mode": "discord_administrator",
                "servers": servers,
            }
        )

    async def _server_dashboard(self, request: web.Request) -> web.Response:
        guild, _session = await self._request_guild(request)

        stored_members = {
            row["user_id"]: row for row in self.database.get_member_stats(guild.id)
        }
        members = []
        live_member_ids = set()
        for member in guild.members:
            if member.bot:
                continue
            live_member_ids.add(member.id)
            stats = stored_members.get(member.id, {})
            members.append(
                {
                    "id": str(member.id),
                    "username": member.name,
                    "display_name": member.display_name,
                    "avatar_url": str(member.display_avatar.url),
                    "is_owner": member.id == guild.owner_id,
                    "is_member": True,
                    "joined_at": member.joined_at.isoformat() if member.joined_at else None,
                    "messages": stats.get("messages", 0),
                    "gifs": stats.get("gifs", 0),
                    "gifs_removed": stats.get("gifs_removed", 0),
                    "warnings": stats.get("warnings", 0),
                    "last_active": stats.get("last_active"),
                }
            )

        for user_id, stats in stored_members.items():
            if user_id in live_member_ids:
                continue
            members.append(
                {
                    "id": str(user_id),
                    "username": stats["username"],
                    "display_name": stats["display_name"],
                    "avatar_url": stats["avatar_url"],
                    "is_owner": False,
                    "is_member": False,
                    "joined_at": None,
                    "messages": stats["messages"],
                    "gifs": stats["gifs"],
                    "gifs_removed": stats["gifs_removed"],
                    "warnings": stats["warnings"],
                    "last_active": stats["last_active"],
                }
            )

        members.sort(key=lambda member: (-member["messages"], member["display_name"].casefold()))

        slowmode_channels = []
        for channel in guild.channels:
            cooldown_seconds = self.settings.get_cooldown_seconds(channel.id)
            if cooldown_seconds:
                slowmode_channels.append(
                    {
                        "id": str(channel.id),
                        "name": channel.name,
                        "cooldown_seconds": cooldown_seconds,
                    }
                )
        slowmode_channels.sort(key=lambda channel: channel["name"].casefold())

        summary = self.database.get_summary(guild.id)
        summary["total_members"] = guild.member_count or len(guild.members)
        summary["slowmode_channels"] = len(slowmode_channels)

        return web.json_response(
            {
                "server": self._server_summary(guild),
                "registered_commands": sorted(
                    command.name for command in self.bot.tree.get_commands()
                ),
                "summary": summary,
                "members": members,
                "channels": [
                    {"id": str(channel.id), "name": channel.name}
                    for channel in sorted(
                        guild.text_channels,
                        key=lambda channel: channel.position,
                    )
                ],
                "slowmode_channels": slowmode_channels,
                "moderation_actions": self.database.get_recent_actions(guild.id),
                "notice_draft": self.database.get_notice_draft(guild.id),
                "notice_progress": self.notice_broadcaster.get_progress(guild.id),
            }
        )

    async def _save_notice(self, request: web.Request) -> web.Response:
        guild, session = await self._request_guild(request)
        self.oauth.require_csrf(request, session)
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise ValueError("Invalid notice request")
            message = validate_notice_message(payload.get("message"))
        except (ValueError, TypeError) as error:
            raise web.HTTPBadRequest(text=str(error)) from None

        draft = self.database.save_notice_draft(guild.id, message)
        return web.json_response(
            {
                "ok": True,
                "message": "Notice draft saved and ready to send.",
                "notice_draft": draft,
            }
        )

    async def _send_notice(self, request: web.Request) -> web.Response:
        guild, session = await self._request_guild(request)
        self.oauth.require_csrf(request, session)
        draft = self.database.get_notice_draft(guild.id)
        if draft is None:
            raise web.HTTPBadRequest(text="Save a notice draft before sending")

        try:
            task = self.notice_broadcaster.start(guild, draft["message"])
        except NoticeAlreadyRunning as error:
            raise web.HTTPConflict(text=str(error)) from None

        task.add_done_callback(
            lambda completed: self._notice_finished(
                guild,
                draft["message"],
                session,
                completed,
            )
        )
        return web.json_response(
            {
                "ok": True,
                "message": "Notice delivery started.",
                "progress": self.notice_broadcaster.get_progress(guild.id),
            },
            status=202,
        )

    async def _notice_progress(self, request: web.Request) -> web.Response:
        guild, _session = await self._request_guild(request)
        return web.json_response(self.notice_broadcaster.get_progress(guild.id))

    def _notice_finished(
        self,
        guild: discord.Guild,
        message: str,
        actor: DashboardSession,
        task: asyncio.Task[NoticeProgress],
    ) -> None:
        try:
            progress = task.result()
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Dashboard notice failed in %s", guild.name)
            return

        self._record_dashboard_action(
            guild,
            None,
            f"{progress.attempted} server members",
            "notice",
            message,
            actor,
        )
        logger.info(
            "Dashboard notice completed in %s: %s delivered, %s failed",
            guild.name,
            progress.sent,
            progress.failed,
        )

    async def _request_guild(
        self,
        request: web.Request,
    ) -> tuple[discord.Guild, DashboardSession]:
        try:
            guild_id = int(request.match_info["guild_id"])
        except ValueError:
            raise web.HTTPBadRequest(text="Invalid server ID") from None
        session = await self.oauth.require_guild_administrator(request, guild_id)
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            raise web.HTTPNotFound(text="Server not found")
        return guild, session

    async def _moderate(self, request: web.Request) -> web.Response:
        guild, session = await self._request_guild(request)
        self.oauth.require_csrf(request, session)
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Invalid moderation request") from None
        action = payload.get("action")
        reason = str(payload.get("reason") or "No reason provided")[:512]
        allowed_actions = {
            "warn",
            "timeout",
            "untimeout",
            "kick",
            "ban",
            "unban",
            "purge",
        }
        if action not in allowed_actions:
            raise web.HTTPBadRequest(text="Unsupported moderation action")

        try:
            if action == "purge":
                result = await self._purge(guild, payload, reason, session)
            elif action == "unban":
                result = await self._unban(guild, payload, reason, session)
            else:
                result = await self._moderate_member(
                    guild,
                    action,
                    payload,
                    reason,
                    session,
                )
        except (ValueError, TypeError) as error:
            raise web.HTTPBadRequest(text=str(error)) from None
        except discord.Forbidden:
            raise web.HTTPConflict(
                text="Discord rejected the action. Check the bot's permissions and role position."
            ) from None
        except discord.NotFound:
            raise web.HTTPNotFound(text="The target could not be found") from None
        except discord.HTTPException as error:
            raise web.HTTPBadGateway(text=f"Discord rejected the action: {error}") from None

        return web.json_response({"ok": True, "message": result})

    async def _moderate_member(
        self,
        guild: discord.Guild,
        action: str,
        payload: dict,
        reason: str,
        actor: DashboardSession,
    ) -> str:
        user_id = int(payload.get("user_id"))
        member = guild.get_member(user_id)
        if member is None:
            raise ValueError("Select a current server member")
        if member.id == guild.owner_id:
            raise ValueError("The server owner cannot be moderated")
        if self.bot.user is not None and member.id == self.bot.user.id:
            raise ValueError("The bot cannot moderate itself")
        if guild.me is None or member.top_role >= guild.me.top_role:
            raise ValueError("Move the bot role above that member before trying again")

        self.database.upsert_member(
            guild.id,
            member.id,
            member.name,
            member.display_name,
            str(member.display_avatar.url),
        )

        if action == "warn":
            embed = discord.Embed(
                title="You received a warning",
                description=reason,
                color=discord.Color.orange(),
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="Server", value=guild.name)
            embed.set_footer(text=f"Moderator: {actor.display_name} via dashboard")
            try:
                await member.send(embed=embed)
            except discord.HTTPException:
                pass
            message = f"Warned {member.display_name}"
        elif action == "timeout":
            minutes = int(payload.get("amount"))
            if not 1 <= minutes <= 40320:
                raise ValueError("Timeout length must be between 1 and 40,320 minutes")
            await member.timeout(timedelta(minutes=minutes), reason=reason)
            message = f"Timed out {member.display_name} for {minutes} minute(s)"
        elif action == "untimeout":
            await member.timeout(None, reason=reason)
            message = f"Removed the timeout from {member.display_name}"
        elif action == "kick":
            await member.kick(reason=reason)
            message = f"Kicked {member.display_name}"
        elif action == "ban":
            await member.ban(delete_message_seconds=0, reason=reason)
            message = f"Banned {member.display_name}"
        else:
            raise ValueError("Unsupported member action")

        self._record_dashboard_action(
            guild,
            member.id,
            str(member),
            action,
            reason,
            actor,
        )
        return message

    async def _unban(
        self,
        guild: discord.Guild,
        payload: dict,
        reason: str,
        actor: DashboardSession,
    ) -> str:
        user_id = int(payload.get("user_id"))
        user = await self.bot.fetch_user(user_id)
        await guild.unban(user, reason=reason)
        self._record_dashboard_action(
            guild,
            user.id,
            str(user),
            "unban",
            reason,
            actor,
        )
        return f"Unbanned {user}"

    async def _purge(
        self,
        guild: discord.Guild,
        payload: dict,
        reason: str,
        actor: DashboardSession,
    ) -> str:
        channel_id = int(payload.get("channel_id"))
        amount = int(payload.get("amount"))
        if not 1 <= amount <= 100:
            raise ValueError("Purge amount must be between 1 and 100 messages")
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            raise ValueError("Select a text channel")

        deleted = await channel.purge(
            limit=amount,
            reason=f"Dashboard action by {actor.display_name}: {reason}",
        )
        self._record_dashboard_action(
            guild,
            None,
            f"#{channel.name}",
            "purge",
            f"Deleted {len(deleted)} messages — {reason}",
            actor,
        )
        return f"Deleted {len(deleted)} message(s) from #{channel.name}"

    def _record_dashboard_action(
        self,
        guild: discord.Guild,
        target_user_id: int | None,
        target_name: str,
        action: str,
        reason: str,
        actor: DashboardSession,
    ) -> None:
        self.database.add_action(
            guild.id,
            target_user_id,
            target_name,
            int(actor.user_id),
            f"{actor.display_name} via dashboard",
            action,
            reason,
        )

    def _server_summary(self, guild: discord.Guild) -> dict:
        owner = guild.get_member(guild.owner_id)
        return {
            "id": str(guild.id),
            "name": guild.name,
            "owner_id": str(guild.owner_id),
            "owner_name": owner.display_name if owner else str(guild.owner_id),
            "icon_url": str(guild.icon.url) if guild.icon else None,
            "member_count": guild.member_count or len(guild.members),
        }

    async def _index(self, _request: web.Request) -> web.StreamResponse:
        index_file = self.static_directory / "index.html"
        if not index_file.is_file():
            return web.Response(
                status=503,
                text="Dashboard assets are missing. Run `npm run build` and restart the bot.",
            )
        return web.FileResponse(index_file)
