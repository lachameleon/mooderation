import re
import time
from typing import Any


GIF_EXTENSION = re.compile(r"\.gif(?:[?#][^\s<>]*)?(?=$|[\s<>),.!])", re.IGNORECASE)
GIF_PROVIDER = re.compile(
    r"https?://(?:[^\s/]+\.)?(?:tenor\.com/view/|giphy\.com/gifs/|gph\.is/)",
    re.IGNORECASE,
)


def _is_gif_url(value: Any) -> bool:
    return isinstance(value, str) and bool(
        GIF_EXTENSION.search(value) or GIF_PROVIDER.search(value)
    )


def _nested_url(value: Any) -> str | None:
    return getattr(value, "url", None) if value is not None else None


def is_gif_message(message: Any) -> bool:
    if _is_gif_url(getattr(message, "content", "")):
        return True

    for attachment in getattr(message, "attachments", []):
        content_type = getattr(attachment, "content_type", None)
        if (
            isinstance(content_type, str)
            and content_type.split(";", 1)[0].lower() == "image/gif"
        ) or _is_gif_url(getattr(attachment, "filename", None)) or _is_gif_url(
            getattr(attachment, "url", None)
        ):
            return True

    for embed in getattr(message, "embeds", []):
        if str(getattr(embed, "type", "")).lower() == "gifv" or any(
            _is_gif_url(url)
            for url in (
                getattr(embed, "url", None),
                _nested_url(getattr(embed, "image", None)),
                _nested_url(getattr(embed, "thumbnail", None)),
                _nested_url(getattr(embed, "video", None)),
            )
        ):
            return True

    return False


class GifCooldownTracker:
    def __init__(self) -> None:
        self._last_gif_at: dict[tuple[int, int], float] = {}

    def record(
        self,
        channel_id: int,
        user_id: int,
        cooldown_seconds: int,
        now: float | None = None,
    ) -> bool:
        current_time = time.monotonic() if now is None else now
        key = (channel_id, user_id)
        previous = self._last_gif_at.get(key)
        blocked = previous is not None and current_time - previous < cooldown_seconds

        # Every GIF, including a blocked one, restarts this user's channel timer.
        self._last_gif_at[key] = current_time
        return blocked


def format_duration(total_seconds: int) -> str:
    if total_seconds % 60 == 0:
        minutes = total_seconds // 60
        return f"{minutes} minute{'s' if minutes != 1 else ''}"

    return f"{total_seconds} second{'s' if total_seconds != 1 else ''}"
