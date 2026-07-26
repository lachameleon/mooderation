import time
import unittest
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from aiohttp import web

from gif_slowmode.oauth import (
    ADMINISTRATOR_PERMISSION,
    SESSION_COOKIE,
    STATE_COOKIE,
    DashboardSession,
    DiscordGuildAccess,
    DiscordOAuth,
    DiscordOAuthConfig,
    has_administrator_access,
)


def oauth_config(**overrides: object) -> DiscordOAuthConfig:
    values = {
        "client_id": "123456",
        "client_secret": "client-secret",
        "redirect_uri": "http://127.0.0.1:8080/auth/callback",
        "cookie_secure": False,
    }
    values.update(overrides)
    return DiscordOAuthConfig(**values)


def dashboard_session(**overrides: object) -> DashboardSession:
    values = {
        "id": "session-id",
        "csrf_token": "csrf-token",
        "user_id": "42",
        "username": "moderator",
        "display_name": "Moderator",
        "avatar_url": None,
        "access_token": "access-token",
        "refresh_token": "refresh-token",
        "access_token_expires_at": time.time() + 3600,
        "session_expires_at": time.time() + 3600,
        "guilds": {},
        "guilds_updated_at": time.time(),
    }
    values.update(overrides)
    return DashboardSession(**values)


class DiscordOAuthTests(unittest.IsolatedAsyncioTestCase):
    def test_accepts_owner_or_administrator_only(self) -> None:
        self.assertTrue(has_administrator_access({"owner": True, "permissions": "0"}))
        self.assertTrue(
            has_administrator_access(
                {"owner": False, "permissions": str(ADMINISTRATOR_PERMISSION)}
            )
        )
        self.assertFalse(has_administrator_access({"owner": False, "permissions": "32"}))
        self.assertFalse(has_administrator_access({"owner": False, "permissions": "invalid"}))

    def test_login_uses_code_flow_state_and_http_only_cookie(self) -> None:
        oauth = DiscordOAuth(oauth_config())

        response = oauth.login_response()

        query = parse_qs(urlparse(response.location).query)
        state_cookie = response.cookies[STATE_COOKIE]
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["scope"], ["identify guilds"])
        self.assertEqual(query["state"], [state_cookie.value])
        self.assertEqual(query["redirect_uri"], [oauth.config.redirect_uri])
        self.assertTrue(state_cookie["httponly"])
        self.assertEqual(state_cookie["samesite"], "Lax")
        self.assertNotIn(oauth.config.client_secret, response.location)

    def test_unconfigured_login_is_locked(self) -> None:
        oauth = DiscordOAuth(oauth_config(client_secret=""))

        with self.assertRaises(web.HTTPServiceUnavailable):
            oauth.login_response()

    async def test_callback_creates_opaque_server_side_session(self) -> None:
        class StubOAuth(DiscordOAuth):
            async def _token_request(self, _data: dict[str, str]) -> dict:
                return {
                    "access_token": "discord-access-token",
                    "refresh_token": "discord-refresh-token",
                    "expires_in": 3600,
                }

            async def _discord_get(self, path: str, _access_token: str) -> dict | list:
                if path == "/users/@me":
                    return {
                        "id": "42",
                        "username": "moderator",
                        "global_name": "Moderator",
                        "avatar": None,
                    }
                return [
                    {
                        "id": "100",
                        "owner": False,
                        "permissions": str(ADMINISTRATOR_PERMISSION),
                    }
                ]

        oauth = StubOAuth(oauth_config())
        request = SimpleNamespace(
            query={"code": "authorization-code", "state": "expected-state"},
            cookies={STATE_COOKIE: "expected-state"},
        )

        response = await oauth.callback_response(request)

        session_cookie = response.cookies[SESSION_COOKIE]
        session = oauth._sessions[session_cookie.value]
        self.assertEqual(response.location, "/")
        self.assertEqual(session.user_id, "42")
        self.assertTrue(session.guilds["100"].is_administrator)
        self.assertTrue(session_cookie["httponly"])
        self.assertNotEqual(session_cookie.value, session.access_token)
        self.assertNotIn("discord-access-token", response.headers.get("Set-Cookie", ""))

    def test_expired_session_is_rejected_and_removed(self) -> None:
        oauth = DiscordOAuth(oauth_config())
        oauth._sessions["expired"] = dashboard_session(
            id="expired",
            session_expires_at=time.time() - 1,
        )
        request = SimpleNamespace(cookies={SESSION_COOKIE: "expired"})

        self.assertIsNone(oauth.get_session(request))
        self.assertNotIn("expired", oauth._sessions)

    def test_mutations_require_matching_csrf_token(self) -> None:
        oauth = DiscordOAuth(oauth_config())
        session = dashboard_session()

        oauth.require_csrf(
            SimpleNamespace(headers={"X-CSRF-Token": "csrf-token"}),
            session,
        )
        with self.assertRaises(web.HTTPForbidden):
            oauth.require_csrf(SimpleNamespace(headers={}), session)

    async def test_server_access_requires_administrator_permission(self) -> None:
        oauth = DiscordOAuth(oauth_config())
        session = dashboard_session(
            guilds={
                "100": DiscordGuildAccess(
                    id="100",
                    is_owner=False,
                    permissions=ADMINISTRATOR_PERMISSION,
                ),
                "200": DiscordGuildAccess(id="200", is_owner=False, permissions=32),
            }
        )
        oauth._sessions[session.id] = session
        request = SimpleNamespace(cookies={SESSION_COOKIE: session.id})

        self.assertIs(
            await oauth.require_guild_administrator(request, 100),
            session,
        )
        with self.assertRaises(web.HTTPForbidden):
            await oauth.require_guild_administrator(request, 200)


if __name__ == "__main__":
    unittest.main()
