import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterable


class ModerationDatabase:
    def __init__(self, file_path: str | Path) -> None:
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.file_path)
        self.connection.row_factory = sqlite3.Row

    def initialize(self) -> None:
        with self.connection:
            self.connection.execute("PRAGMA journal_mode = WAL")
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS member_stats (
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    username TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    avatar_url TEXT,
                    messages INTEGER NOT NULL DEFAULT 0,
                    gifs INTEGER NOT NULL DEFAULT 0,
                    gifs_removed INTEGER NOT NULL DEFAULT 0,
                    warnings INTEGER NOT NULL DEFAULT 0,
                    last_active TEXT,
                    PRIMARY KEY (guild_id, user_id)
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS moderation_actions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    target_user_id INTEGER,
                    target_name TEXT NOT NULL,
                    moderator_user_id INTEGER NOT NULL,
                    moderator_name TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            self.connection.execute(
                """
                CREATE INDEX IF NOT EXISTS moderation_actions_guild_created_idx
                ON moderation_actions (guild_id, created_at DESC)
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS notice_drafts (
                    guild_id INTEGER PRIMARY KEY,
                    message TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def upsert_member(
        self,
        guild_id: int,
        user_id: int,
        username: str,
        display_name: str,
        avatar_url: str | None,
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO member_stats (
                    guild_id, user_id, username, display_name, avatar_url
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (guild_id, user_id) DO UPDATE SET
                    username = excluded.username,
                    display_name = excluded.display_name,
                    avatar_url = excluded.avatar_url
                """,
                (guild_id, user_id, username, display_name, avatar_url),
            )

    def upsert_members(self, members: Iterable[tuple[int, int, str, str, str]]) -> None:
        with self.connection:
            self.connection.executemany(
                """
                INSERT INTO member_stats (
                    guild_id, user_id, username, display_name, avatar_url
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (guild_id, user_id) DO UPDATE SET
                    username = excluded.username,
                    display_name = excluded.display_name,
                    avatar_url = excluded.avatar_url
                """,
                members,
            )

    def record_message(
        self,
        guild_id: int,
        user_id: int,
        username: str,
        display_name: str,
        avatar_url: str,
        is_gif: bool,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO member_stats (
                    guild_id, user_id, username, display_name, avatar_url,
                    messages, gifs, last_active
                ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT (guild_id, user_id) DO UPDATE SET
                    username = excluded.username,
                    display_name = excluded.display_name,
                    avatar_url = excluded.avatar_url,
                    messages = member_stats.messages + 1,
                    gifs = member_stats.gifs + excluded.gifs,
                    last_active = excluded.last_active
                """,
                (
                    guild_id,
                    user_id,
                    username,
                    display_name,
                    avatar_url,
                    int(is_gif),
                    now,
                ),
            )

    def record_gif_removed(self, guild_id: int, user_id: int) -> None:
        with self.connection:
            self.connection.execute(
                """
                UPDATE member_stats
                SET gifs_removed = gifs_removed + 1
                WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, user_id),
            )

    def add_action(
        self,
        guild_id: int,
        target_user_id: int | None,
        target_name: str,
        moderator_user_id: int,
        moderator_name: str,
        action: str,
        reason: str,
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO moderation_actions (
                    guild_id, target_user_id, target_name,
                    moderator_user_id, moderator_name, action, reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    guild_id,
                    target_user_id,
                    target_name,
                    moderator_user_id,
                    moderator_name,
                    action,
                    reason,
                    datetime.now(UTC).isoformat(),
                ),
            )
            if action == "warn" and target_user_id is not None:
                self.connection.execute(
                    """
                    UPDATE member_stats
                    SET warnings = warnings + 1
                    WHERE guild_id = ? AND user_id = ?
                    """,
                    (guild_id, target_user_id),
                )

    def get_warnings(self, guild_id: int, user_id: int, limit: int = 10) -> list[dict]:
        rows = self.connection.execute(
            """
            SELECT moderator_name, reason, created_at
            FROM moderation_actions
            WHERE guild_id = ? AND target_user_id = ? AND action = 'warn'
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (guild_id, user_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_member_stats(self, guild_id: int) -> list[dict]:
        rows = self.connection.execute(
            """
            SELECT * FROM member_stats
            WHERE guild_id = ?
            ORDER BY messages DESC, display_name COLLATE NOCASE
            """,
            (guild_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_summary(self, guild_id: int) -> dict:
        active_since = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        member_summary = self.connection.execute(
            """
            SELECT
                COALESCE(SUM(messages), 0) AS messages,
                COALESCE(SUM(gifs), 0) AS gifs,
                COALESCE(SUM(gifs_removed), 0) AS gifs_removed,
                COALESCE(SUM(warnings), 0) AS warnings,
                COALESCE(SUM(CASE WHEN last_active >= ? THEN 1 ELSE 0 END), 0)
                    AS active_members
            FROM member_stats
            WHERE guild_id = ?
            """,
            (active_since, guild_id),
        ).fetchone()
        action_count = self.connection.execute(
            "SELECT COUNT(*) FROM moderation_actions WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()[0]
        return {**dict(member_summary), "moderation_actions": action_count}

    def get_recent_actions(self, guild_id: int, limit: int = 100) -> list[dict]:
        rows = self.connection.execute(
            """
            SELECT * FROM moderation_actions
            WHERE guild_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (guild_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def save_notice_draft(self, guild_id: int, message: str) -> dict:
        updated_at = datetime.now(UTC).isoformat()
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO notice_drafts (guild_id, message, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT (guild_id) DO UPDATE SET
                    message = excluded.message,
                    updated_at = excluded.updated_at
                """,
                (guild_id, message, updated_at),
            )
        return {"message": message, "updated_at": updated_at}

    def get_notice_draft(self, guild_id: int) -> dict | None:
        row = self.connection.execute(
            """
            SELECT message, updated_at
            FROM notice_drafts
            WHERE guild_id = ?
            """,
            (guild_id,),
        ).fetchone()
        return dict(row) if row is not None else None

    def close(self) -> None:
        self.connection.close()
