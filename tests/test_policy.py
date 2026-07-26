import unittest
from types import SimpleNamespace

from gif_slowmode.policy import GifCooldownTracker, format_duration, is_gif_message


def message(content: str = "", attachments=None, embeds=None) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        attachments=attachments or [],
        embeds=embeds or [],
    )


class GifDetectionTests(unittest.TestCase):
    def test_detects_uploaded_gif(self) -> None:
        attachment = SimpleNamespace(
            filename="reaction.bin",
            content_type="image/gif",
            url="https://cdn.example/file",
        )
        self.assertTrue(is_gif_message(message(attachments=[attachment])))

    def test_detects_gif_links_and_gifv_embeds(self) -> None:
        self.assertTrue(is_gif_message(message("https://example.com/cat.GIF?size=large")))
        self.assertTrue(is_gif_message(message("look at https://example.com/cat.gif please")))
        self.assertTrue(is_gif_message(message("<https://example.com/cat.gif>")))
        self.assertTrue(is_gif_message(message("https://tenor.com/view/hello-gif-123")))
        self.assertTrue(is_gif_message(message(embeds=[SimpleNamespace(type="gifv")])))

    def test_ignores_ordinary_messages_and_static_images(self) -> None:
        attachment = SimpleNamespace(
            filename="photo.png",
            content_type="image/png",
            url="https://cdn.example/photo.png",
        )
        self.assertFalse(is_gif_message(message("This is not a gif.")))
        self.assertFalse(is_gif_message(message(attachments=[attachment])))


class CooldownTests(unittest.TestCase):
    def test_tracks_users_independently_in_each_channel(self) -> None:
        tracker = GifCooldownTracker()
        self.assertFalse(tracker.record(1, 10, 60, now=1))
        self.assertTrue(tracker.record(1, 10, 60, now=30))
        self.assertFalse(tracker.record(1, 20, 60, now=30))
        self.assertFalse(tracker.record(2, 10, 60, now=30))

    def test_blocked_gifs_restart_the_timer(self) -> None:
        tracker = GifCooldownTracker()
        tracker.record(1, 10, 60, now=0)
        self.assertTrue(tracker.record(1, 10, 60, now=50))
        self.assertTrue(tracker.record(1, 10, 60, now=70))
        self.assertFalse(tracker.record(1, 10, 60, now=130))

    def test_formats_durations(self) -> None:
        self.assertEqual(format_duration(1), "1 second")
        self.assertEqual(format_duration(45), "45 seconds")
        self.assertEqual(format_duration(60), "1 minute")
        self.assertEqual(format_duration(120), "2 minutes")


if __name__ == "__main__":
    unittest.main()
