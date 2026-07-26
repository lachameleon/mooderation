import logging
import os
import sys
import time
from datetime import datetime
from typing import TextIO


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
BRIGHT_RED = "\033[91m"

LEVEL_COLORS = {
    logging.DEBUG: DIM,
    logging.INFO: GREEN,
    logging.WARNING: YELLOW,
    logging.ERROR: RED,
    logging.CRITICAL: BRIGHT_RED,
}

LOGGER_LABELS = {
    "root": "SYSTEM",
    "gif-slowmode": "BOT",
    "gif-slowmode.dashboard": "DASHBOARD",
    "gif-slowmode.instance": "INSTANCE",
    "gif-slowmode.notices": "NOTICE",
    "discord.client": "DISCORD",
    "discord.gateway": "GATEWAY",
    "aiohttp.access": "HTTP",
}


def supports_color(stream: TextIO) -> bool:
    return (
        stream.isatty()
        and "NO_COLOR" not in os.environ
        and os.getenv("TERM") != "dumb"
    )


class ConsoleFormatter(logging.Formatter):
    def __init__(self, use_color: bool) -> None:
        super().__init__()
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        level = record.levelname[:8].ljust(8)
        source = self._source_label(record.name).ljust(10)
        message = record.getMessage()

        if record.exc_info:
            message = f"{message}\n{self.formatException(record.exc_info)}"
        if record.stack_info:
            message = f"{message}\n{self.formatStack(record.stack_info)}"

        if not self.use_color:
            return f"{timestamp}  {level} {source} │ {message}"

        level_color = LEVEL_COLORS.get(record.levelno, RESET)
        return (
            f"{DIM}{timestamp}{RESET}  "
            f"{level_color}{BOLD}{level}{RESET} "
            f"{CYAN}{source}{RESET} "
            f"{DIM}│{RESET} {message}"
        )

    @staticmethod
    def _source_label(logger_name: str) -> str:
        if logger_name in LOGGER_LABELS:
            return LOGGER_LABELS[logger_name]
        if logger_name.startswith("discord"):
            return "DISCORD"
        if logger_name.startswith("gif-slowmode"):
            return logger_name.rsplit(".", 1)[-1].upper()
        return logger_name.rsplit(".", 1)[-1].upper()


def configure_logging(stream: TextIO | None = None) -> None:
    output = stream or sys.stderr
    handler = logging.StreamHandler(output)
    handler.setFormatter(ConsoleFormatter(supports_color(output)))

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)


def show_startup_animation(stream: TextIO | None = None) -> None:
    output = stream or sys.stderr
    if not supports_color(output):
        output.write("GIF Slowmode · starting\n")
        output.flush()
        return

    frames = ("◐", "◓", "◑", "◒")
    output.write("\033[?25l")
    try:
        for index in range(10):
            frame = frames[index % len(frames)]
            output.write(
                f"\r\033[2K  {CYAN}{frame}{RESET} "
                f"{BOLD}Starting GIF Slowmode{RESET}"
            )
            output.flush()
            time.sleep(0.06)
        output.write("\r\033[2K")
        output.write(
            f"{CYAN}╭────────────────────────────────────╮{RESET}\n"
            f"{CYAN}│{RESET}  {BOLD}GIF SLOWMODE{RESET}                      "
            f"{CYAN}│{RESET}\n"
            f"{CYAN}│{RESET}  Moderation · Notices · Dashboard  "
            f"{CYAN}│{RESET}\n"
            f"{CYAN}╰────────────────────────────────────╯{RESET}\n"
        )
        output.flush()
    finally:
        output.write("\033[?25h")
        output.flush()
