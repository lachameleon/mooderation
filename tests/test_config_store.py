import json
import tempfile
import unittest
from pathlib import Path

from gif_slowmode.config_store import ConfigStore


class ConfigStoreTests(unittest.TestCase):
    def test_persists_settings_and_removes_disabled_channels(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            file_path = Path(directory, "nested", "settings.json")
            store = ConfigStore(file_path)
            store.load()
            store.set_cooldown_seconds(123, 60)

            reloaded = ConfigStore(file_path)
            reloaded.load()
            self.assertEqual(reloaded.get_cooldown_seconds(123), 60)

            reloaded.set_cooldown_seconds(123, 0)
            self.assertEqual(json.loads(file_path.read_text(encoding="utf-8")), {})


if __name__ == "__main__":
    unittest.main()
