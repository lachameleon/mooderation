import tempfile
import unittest
from pathlib import Path

from gif_slowmode.database import ModerationDatabase


class ModerationDatabaseTests(unittest.TestCase):
    def test_tracks_member_activity_warnings_and_actions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = ModerationDatabase(Path(directory, "moderation.db"))
            database.initialize()
            try:
                database.record_message(
                    guild_id=1,
                    user_id=10,
                    username="member",
                    display_name="Member",
                    avatar_url="https://example.com/avatar.png",
                    is_gif=False,
                )
                database.record_message(
                    guild_id=1,
                    user_id=10,
                    username="member",
                    display_name="Member",
                    avatar_url="https://example.com/avatar.png",
                    is_gif=True,
                )
                database.record_gif_removed(1, 10)
                database.add_action(
                    guild_id=1,
                    target_user_id=10,
                    target_name="Member",
                    moderator_user_id=20,
                    moderator_name="Moderator",
                    action="warn",
                    reason="Posting too quickly",
                )

                summary = database.get_summary(1)
                self.assertEqual(summary["messages"], 2)
                self.assertEqual(summary["gifs"], 1)
                self.assertEqual(summary["gifs_removed"], 1)
                self.assertEqual(summary["warnings"], 1)
                self.assertEqual(summary["moderation_actions"], 1)

                members = database.get_member_stats(1)
                self.assertEqual(len(members), 1)
                self.assertEqual(members[0]["display_name"], "Member")
                self.assertEqual(database.get_warnings(1, 10)[0]["reason"], "Posting too quickly")
                self.assertEqual(database.get_recent_actions(1)[0]["action"], "warn")

                saved_notice = database.save_notice_draft(1, "Welcome to the server!")
                self.assertEqual(saved_notice["message"], "Welcome to the server!")
                self.assertEqual(
                    database.get_notice_draft(1)["message"],
                    "Welcome to the server!",
                )
                self.assertIsNone(database.get_notice_draft(2))
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
