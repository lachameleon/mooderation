import logging
import os
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlparse

from aiohttp import ClientSession, ClientTimeout, web


logger = logging.getLogger("gif-slowmode.oauth")

DISCORD_API_BASE = "https://discord.com/api/v10"
DISCORD_AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
ADMINISTRATOR_PERMISSION = 1 << 3
SESSION_COOKIE = "gif_slowmode_session"
STATE_COOKIE = "gif_slowmode_oauth_state"
SESSION_LIFETIME_SECONDS = 7 * 24 * 60 * 60
GUILD_CACHE_SECONDS = 60


@dataclass(frozen=True)
class DiscordOAuthConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    cookie_secure: bool

    @property
    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.redirect_uri)

    @classmethod
    def from_environment(cls) -> "DiscordOAuthConfig":
        redirect_uri = os.getenv("DISCORD_REDIRECT_URI", "")
        secure_setting = os.getenv("DISCORD_SESSION_COOKIE_SECURE")
        cookie_secure = (
            urlparse(redirect_uri).scheme == "https"
            if secure_setting is None
            else secure_setting.strip().lower() in {"1", "true", "yes", "on"}
        )
        return cls(
            client_id=os.getenv("DISCORD_CLIENT_ID", ""),
            client_secret=os.getenv("DISCORD_CLIENT_SECRET", ""),
            redirect_uri=redirect_uri,
            cookie_secure=cookie_secure,
        )


@dataclass(frozen=True)
class DiscordGuildAccess:
    id: str
    is_owner: bool
    permissions: int

    @property
    def is_administrator(self) -> bool:
        return self.is_owner or bool(self.permissions & ADMINISTRATOR_PERMISSION)


@dataclass
class DashboardSession:
    id: str
    csrf_token: str
    user_id: str
    username: str
    display_name: str
    avatar_url: str | None
    access_token: str
    refresh_token: str
    access_token_expires_at: float
    session_expires_at: float
    guilds: dict[str, DiscordGuildAccess] = field(default_factory=dict)
    guilds_updated_at: float = 0

    def public_user(self) -> dict:
        return {
            "id": self.user_id,
            "username": self.username,
            "display_name": self.display_name,
            "avatar_url": self.avatar_url,
        }


class DiscordOAuthError(RuntimeError):
    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


def has_administrator_access(guild: dict) -> bool:
    try:
        permissions = int(guild.get("permissions", "0"))
    except (TypeError, ValueError):
        permissions = 0
    return bool(guild.get("owner")) or bool(permissions & ADMINISTRATOR_PERMISSION)


class DiscordOAuth:
    def __init__(self, config: DiscordOAuthConfig | None = None) -> None:
        self.config = config or DiscordOAuthConfig.from_environment()
        self._http: ClientSession | None = None
        self._sessions: dict[str, DashboardSession] = {}

    async def close(self) -> None:
        if self._http is not None:
            await self._http.close()
            self._http = None
        self._sessions.clear()

    def login_response(self) -> web.HTTPFound:
        if not self.config.is_configured:
            raise web.HTTPServiceUnavailable(
                text=(
                    "Discord OAuth is not configured. Set DISCORD_CLIENT_ID, "
                    "DISCORD_CLIENT_SECRET, and DISCORD_REDIRECT_URI."
                )
            )

        state = secrets.token_urlsafe(32)
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.config.client_id,
                "scope": "identify guilds",
                "state": state,
                "redirect_uri": self.config.redirect_uri,
                "prompt": "consent",
            }
        )
        response = web.HTTPFound(f"{DISCORD_AUTHORIZE_URL}?{query}")
        response.set_cookie(
            STATE_COOKIE,
            state,
            max_age=600,
            httponly=True,
            secure=self.config.cookie_secure,
            samesite="Lax",
            path="/auth/callback",
        )
        return response

    async def callback_response(self, request: web.Request) -> web.HTTPFound:
        response = web.HTTPFound("/")
        response.del_cookie(
            STATE_COOKIE,
            path="/auth/callback",
            secure=self.config.cookie_secure,
            httponly=True,
            samesite="Lax",
        )

        if request.query.get("error"):
            response.location = "/?auth_error=access_denied"
            return response

        expected_state = request.cookies.get(STATE_COOKIE, "")
        returned_state = request.query.get("state", "")
        code = request.query.get("code", "")
        if not expected_state or not returned_state or not secrets.compare_digest(
            expected_state,
            returned_state,
        ):
            raise web.HTTPForbidden(text="Discord sign-in state was invalid or expired")
        if not code:
            raise web.HTTPBadRequest(text="Discord did not return an authorization code")

        try:
            tokens = await self._token_request(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self.config.redirect_uri,
                }
            )
            access_token = str(tokens["access_token"])
            user = await self._discord_get("/users/@me", access_token)
            guild_payload = await self._discord_get(
                "/users/@me/guilds?limit=200",
                access_token,
            )
            if not isinstance(user, dict) or not isinstance(guild_payload, list):
                raise DiscordOAuthError("Discord returned an unexpected response")
        except (DiscordOAuthError, KeyError, TypeError, ValueError) as error:
            logger.warning("Discord OAuth callback failed: %s", error)
            response.location = "/?auth_error=discord_unavailable"
            return response

        now = time.time()
        session_id = secrets.token_urlsafe(32)
        session = DashboardSession(
            id=session_id,
            csrf_token=secrets.token_urlsafe(32),
            user_id=str(user["id"]),
            username=str(user["username"]),
            display_name=str(user.get("global_name") or user["username"]),
            avatar_url=self._avatar_url(user),
            access_token=access_token,
            refresh_token=str(tokens.get("refresh_token") or ""),
            access_token_expires_at=now + int(tokens.get("expires_in", 0)),
            session_expires_at=now + SESSION_LIFETIME_SECONDS,
            guilds=self._parse_guilds(guild_payload),
            guilds_updated_at=now,
        )
        self._sessions[session_id] = session
        self._remove_expired_sessions(now)
        response.set_cookie(
            SESSION_COOKIE,
            session_id,
            max_age=SESSION_LIFETIME_SECONDS,
            httponly=True,
            secure=self.config.cookie_secure,
            samesite="Lax",
            path="/",
        )
        return response

    def logout_response(self, request: web.Request) -> web.Response:
        session_id = request.cookies.get(SESSION_COOKIE)
        if session_id:
            self._sessions.pop(session_id, None)
        response = web.json_response({"ok": True})
        response.del_cookie(
            SESSION_COOKIE,
            path="/",
            secure=self.config.cookie_secure,
            httponly=True,
            samesite="Lax",
        )
        return response

    def get_session(self, request: web.Request) -> DashboardSession | None:
        session_id = request.cookies.get(SESSION_COOKIE)
        if not session_id:
            return None
        session = self._sessions.get(session_id)
        if session is None:
            return None
        if session.session_expires_at <= time.time():
            self._sessions.pop(session_id, None)
            return None
        return session

    def require_session(self, request: web.Request) -> DashboardSession:
        session = self.get_session(request)
        if session is None:
            raise web.HTTPUnauthorized(text="Sign in with Discord to use the dashboard")
        return session

    @staticmethod
    def require_csrf(request: web.Request, session: DashboardSession) -> None:
        supplied_token = request.headers.get("X-CSRF-Token", "")
        if not supplied_token or not secrets.compare_digest(
            supplied_token,
            session.csrf_token,
        ):
            raise web.HTTPForbidden(text="Dashboard security token was invalid")

    async def administrator_guild_ids(self, session: DashboardSession) -> set[str]:
        if time.time() - session.guilds_updated_at >= GUILD_CACHE_SECONDS:
            await self._refresh_guilds(session)
        return {
            guild_id
            for guild_id, guild in session.guilds.items()
            if guild.is_administrator
        }

    async def require_guild_administrator(
        self,
        request: web.Request,
        guild_id: int,
    ) -> DashboardSession:
        session = self.require_session(request)
        if str(guild_id) not in await self.administrator_guild_ids(session):
            raise web.HTTPForbidden(
                text="Only this server's owner or administrators can open its dashboard"
            )
        return session

    async def _refresh_guilds(self, session: DashboardSession) -> None:
        try:
            await self._refresh_access_token(session)
            payload = await self._discord_get(
                "/users/@me/guilds?limit=200",
                session.access_token,
            )
            if not isinstance(payload, list):
                raise DiscordOAuthError("Discord returned an unexpected guild list")
        except DiscordOAuthError as error:
            logger.warning("Could not refresh dashboard permissions: %s", error)
            if error.status in {400, 401, 403}:
                self._sessions.pop(session.id, None)
                raise web.HTTPUnauthorized(
                    text="Your Discord session expired. Sign in again."
                ) from None
            raise web.HTTPBadGateway(
                text="Discord permissions could not be refreshed"
            ) from None
        session.guilds = self._parse_guilds(payload)
        session.guilds_updated_at = time.time()

    async def _refresh_access_token(self, session: DashboardSession) -> None:
        if session.access_token_expires_at > time.time() + 30:
            return
        if not session.refresh_token:
            raise DiscordOAuthError("Discord did not provide a refresh token", 401)
        tokens = await self._token_request(
            {
                "grant_type": "refresh_token",
                "refresh_token": session.refresh_token,
            }
        )
        session.access_token = str(tokens["access_token"])
        session.refresh_token = str(tokens.get("refresh_token") or session.refresh_token)
        session.access_token_expires_at = time.time() + int(tokens.get("expires_in", 0))

    async def _token_request(self, data: dict[str, str]) -> dict:
        if not self.config.is_configured:
            raise DiscordOAuthError("Discord OAuth is not configured", 503)
        payload = {
            **data,
            "client_id": self.config.client_id,
            "client_secret": self.config.client_secret,
        }
        response = await self._request_json(
            "POST",
            f"{DISCORD_API_BASE}/oauth2/token",
            data=payload,
        )
        if not isinstance(response, dict):
            raise DiscordOAuthError("Discord returned an unexpected token response")
        return response

    async def _discord_get(self, path: str, access_token: str) -> dict | list:
        return await self._request_json(
            "GET",
            f"{DISCORD_API_BASE}{path}",
            headers={"Authorization": f"Bearer {access_token}"},
        )

    async def _request_json(self, method: str, url: str, **kwargs) -> dict | list:
        if self._http is None:
            self._http = ClientSession(timeout=ClientTimeout(total=15))
        try:
            async with self._http.request(method, url, **kwargs) as response:
                payload = await response.json(content_type=None)
                if response.status >= 400:
                    raise DiscordOAuthError(
                        f"Discord returned HTTP {response.status}",
                        response.status,
                    )
                return payload
        except DiscordOAuthError:
            raise
        except Exception as error:
            raise DiscordOAuthError("Could not reach Discord") from error

    @staticmethod
    def _parse_guilds(payload: list) -> dict[str, DiscordGuildAccess]:
        guilds = {}
        for value in payload:
            if not isinstance(value, dict) or "id" not in value:
                continue
            try:
                permissions = int(value.get("permissions", "0"))
            except (TypeError, ValueError):
                permissions = 0
            guild = DiscordGuildAccess(
                id=str(value["id"]),
                is_owner=bool(value.get("owner")),
                permissions=permissions,
            )
            guilds[guild.id] = guild
        return guilds

    @staticmethod
    def _avatar_url(user: dict) -> str | None:
        avatar = user.get("avatar")
        if not avatar:
            return None
        extension = "gif" if str(avatar).startswith("a_") else "png"
        return (
            f"https://cdn.discordapp.com/avatars/{user['id']}/{avatar}."
            f"{extension}?size=128"
        )

    def _remove_expired_sessions(self, now: float) -> None:
        for session_id, session in list(self._sessions.items()):
            if session.session_expires_at <= now:
                self._sessions.pop(session_id, None)
