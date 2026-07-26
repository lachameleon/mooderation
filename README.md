# GIF Slowmode

A Python Discord moderation bot with per-channel GIF cooldowns, moderation commands, per-server member statistics, and a local Astryx dashboard.

## Setup

1. Create and activate a Python 3.10+ virtual environment, then install the bot dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

2. Install and build the Astryx dashboard:

   ```bash
   npm install
   npm run build
   ```

3. Create an application named **GIF Slowmode** and add a bot in the [Discord Developer Portal](https://discord.com/developers/applications). On the bot page, enable both **Message Content Intent** and **Server Members Intent**.

4. Invite the bot with the `bot` and `applications.commands` scopes. Give it these permissions where the moderation features should work:

   - View Channels
   - Send Messages
   - Read Message History
   - Manage Messages
   - Moderate Members
   - Kick Members
   - Ban Members

5. In the Developer Portal's **OAuth2** page, add this redirect URL exactly:

   ```text
   http://127.0.0.1:8080/auth/callback
   ```

6. Copy `.env.example` to `.env` and add the bot token, application ID, OAuth client secret, and redirect URL. The OAuth credentials must come from the same Discord application as the bot. For testing, add one server ID as `DISCORD_GUILD_ID`; omit it when you are ready to register commands globally.

7. Start the bot and dashboard together:

   ```bash
   python main.py
   ```

Only one bot instance runs at a time. Starting `main.py` again verifies and stops the previous project instance before the replacement connects, so the dashboard port cannot remain occupied by an older copy.

Interactive terminals show a short startup animation and color-coded logs grouped by subsystem. Redirected output and environments with `NO_COLOR` set automatically use clean plain-text logging.

Open [http://127.0.0.1:8080](http://127.0.0.1:8080) and sign in with Discord. The bot automatically registers its slash commands at startup. Global commands can take some time to appear; commands registered to a test server appear immediately.

## GIF slowmode

Only administrators can change the current channel's setting:

```text
/slowmode time:1 unit:mins
/slowmode time:30 unit:secs
/slowmode time:0 unit:secs
```

The final example disables GIF slowmode in the current channel. Every GIF restarts that member's channel timer, including one that gets deleted.

## Moderation commands

```text
/warn <member> [reason]
/warnings <member>
/purge <amount>
/timeout <member> <minutes> [reason]
/untimeout <member> [reason]
/kick <member> [reason]
/ban <member> [reason]
/unban <user_id> [reason]
/notice
```

Commands enforce the matching Discord permission. Member-targeting actions also enforce moderator and bot role hierarchy.

`/notice` is administrator-only. Compose and save the server's notice on the dashboard's **Notices** page, then send it from the dashboard or run `/notice` in Discord to DM the embed to every current non-bot member. The embed is headed `Notice from <server>:` and delivery reports successful and failed DMs.

## Dashboard and statistics

The dashboard shows every server currently connected to the bot, with:

- Separate Overview, Members, Moderation, Notices, and Audit pages in a responsive side-navigation frame
- Total and recently active members
- Messages, GIFs, and GIFs removed by slowmode
- A paginated, searchable member directory with Discord avatars, identity details, activity, and warning counts
- Configured GIF slowmode channels
- The latest 100 moderation actions
- A per-server notice composer with Discord Markdown support, embed preview, confirmed dashboard sending, and live delivery progress
- A persistent quick-moderation panel for warnings, timeouts, kicks, bans, unbans, and message purges

The dashboard uses Discord's authorization-code OAuth flow with the `identify` and `guilds` scopes. It only lists bot-connected servers where the signed-in account is the server owner or has the server-wide **Administrator** permission. Every per-server read and action repeats that backend authorization check. Moderation and notice actions are attributed to the signed-in Discord account in the audit log.

Discord access and refresh tokens remain in the Python process and are never returned to the browser. The browser receives only an opaque HTTP-only, SameSite session cookie, while state-changing requests also require a per-session CSRF token. Dashboard sessions last up to seven days, permissions are refreshed from Discord every minute, and restarting the bot signs all dashboard users out. Keep `DISCORD_SESSION_COOKIE_SECURE=false` for localhost HTTP; set it to `true` when serving the dashboard over HTTPS.

Statistics are collected from the point this version starts running; Discord does not provide historical message totals. Settings remain in `data/settings.json`, while statistics and moderation history are stored in `data/moderation.db`.

At startup, the bot synchronizes all slash commands globally and directly into every connected server. The server-specific sync makes command updates visible immediately instead of waiting for global propagation. Each sync verifies and logs every registered command name. The dashboard also displays the number of registered commands in the server snapshot.

## Dashboard development

Run the Python bot, then start Vite in another terminal:

```bash
npm run dev
```

Vite runs on localhost and proxies dashboard API calls to port 8080.

## Tests

```bash
python -m unittest discover -v
npm run build
```
