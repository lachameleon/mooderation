import io
import logging
import unittest

from gif_slowmode.terminal import ConsoleFormatter, show_startup_animation


class TerminalTests(unittest.TestCase):
    def test_plain_formatter_labels_log_source(self) -> None:
        record = logging.LogRecord(
            name="gif-slowmode.dashboard",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Dashboard ready",
            args=(),
            exc_info=None,
        )

        formatted = ConsoleFormatter(use_color=False).format(record)

        self.assertIn("INFO", formatted)
        self.assertIn("DASHBOARD", formatted)
        self.assertTrue(formatted.endswith("│ Dashboard ready"))
        self.assertNotIn("\033[", formatted)

    def test_non_tty_startup_output_has_no_control_sequences(self) -> None:
        output = io.StringIO()

        show_startup_animation(output)

        self.assertEqual(output.getvalue(), "GIF Slowmode · starting\n")


if __name__ == "__main__":
    unittest.main()
