import json
from pathlib import Path


class ConfigStore:
    def __init__(self, file_path: str | Path) -> None:
        self.file_path = Path(file_path)
        self.channel_cooldowns: dict[str, int] = {}

    def load(self) -> None:
        try:
            parsed = json.loads(self.file_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Could not load {self.file_path}: {error}") from error

        if not isinstance(parsed, dict):
            raise RuntimeError(f"Could not load {self.file_path}: settings must be a JSON object")

        self.channel_cooldowns = parsed

    def get_cooldown_seconds(self, channel_id: int) -> int:
        seconds = self.channel_cooldowns.get(str(channel_id), 0)
        return seconds if isinstance(seconds, int) and seconds > 0 else 0

    def set_cooldown_seconds(self, channel_id: int, seconds: int) -> None:
        if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < 0:
            raise ValueError("Cooldown must be a non-negative integer")

        key = str(channel_id)
        if seconds == 0:
            self.channel_cooldowns.pop(key, None)
        else:
            self.channel_cooldowns[key] = seconds

        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = self.file_path.with_suffix(f"{self.file_path.suffix}.tmp")
        temporary_file.write_text(
            json.dumps(self.channel_cooldowns, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_file.replace(self.file_path)
