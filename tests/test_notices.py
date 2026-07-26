import asyncio
import unittest
from types import SimpleNamespace

from gif_slowmode.notices import (
    NOTICE_MAX_LENGTH,
    NoticeAlreadyRunning,
    NoticeBroadcaster,
    build_notice_embed,
    validate_notice_message,
)


class NoticeTests(unittest.TestCase):
    def test_validates_notice_message(self) -> None:
        self.assertEqual(validate_notice_message("  Hello **everyone**  "), "Hello **everyone**")

        with self.assertRaisesRegex(ValueError, "Enter a notice message"):
            validate_notice_message("   ")
        with self.assertRaisesRegex(ValueError, "cannot exceed"):
            validate_notice_message("x" * (NOTICE_MAX_LENGTH + 1))

    def test_builds_server_notice_embed(self) -> None:
        guild = SimpleNamespace(name="Example Server", icon=None)
        embed = build_notice_embed(guild, "Scheduled maintenance at **8 PM**.")

        self.assertEqual(embed.title, "Notice from Example Server:")
        self.assertEqual(embed.description, "Scheduled maintenance at **8 PM**.")
        self.assertEqual(embed.footer.text, "Server notice")


class NoticeBroadcasterTests(unittest.IsolatedAsyncioTestCase):
    async def test_tracks_delivery_progress_and_blocks_duplicate_broadcasts(self) -> None:
        entered_send = asyncio.Event()
        release_send = asyncio.Event()

        class Member:
            bot = False

            async def send(self, **_kwargs: object) -> None:
                entered_send.set()
                await release_send.wait()

        guild = SimpleNamespace(
            id=123,
            name="Example Server",
            icon=None,
            members=[Member(), SimpleNamespace(bot=True)],
        )
        broadcaster = NoticeBroadcaster()
        task = broadcaster.start(guild, "Hello everyone")
        await entered_send.wait()

        with self.assertRaises(NoticeAlreadyRunning):
            broadcaster.start(guild, "Duplicate")

        self.assertEqual(broadcaster.get_progress(guild.id)["status"], "running")
        release_send.set()
        progress = await task

        self.assertEqual(progress.status, "complete")
        self.assertEqual(progress.total, 1)
        self.assertEqual(progress.attempted, 1)
        self.assertEqual(progress.sent, 1)
        self.assertEqual(progress.failed, 0)


if __name__ == "__main__":
    unittest.main()
