import tempfile
import unittest
from pathlib import Path

from provision.config import ConfigError, load_desired, load_env

DESIRED = """\
[jellyfin_enhanced]
enabled = true
version = "1.0"
asset = "a.zip"
url = "https://example.invalid/a.zip"
sha256 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

[qbittorrent]
save_path = "/downloads"
temp_path = "/downloads/incomplete"
temp_path_enabled = false
seed_ratio = 1.2
share_limit_action = "stop"
excluded_file_names = ["*.lnk"]
queueing_enabled = true
upnp = false
locale = "en"
categories = ["radarr"]

[prowlarr]
sync_level = "fullSync"

[[prowlarr.indexers]]
id = "1337x"
solver = true

[[prowlarr.indexers]]
name = "Knaben"
"""


class ConfigTests(unittest.TestCase):
    def _write(self, text: str) -> Path:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
        tmp.write(text)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return Path(tmp.name)

    def test_loads_valid_config(self):
        data = load_desired(self._write(DESIRED))
        self.assertEqual(data["qbittorrent"]["seed_ratio"], 1.2)
        self.assertEqual(len(data["prowlarr"]["indexers"]), 2)

    def test_rejects_bad_sha(self):
        with self.assertRaises(ConfigError):
            load_desired(self._write(DESIRED.replace("a" * 64, "xyz")))

    def test_rejects_indexer_with_id_and_name(self):
        with self.assertRaises(ConfigError):
            load_desired(self._write(DESIRED.replace('name = "Knaben"', 'id = "x"\nname = "Knaben"')))

    def test_env_requires_values(self):
        env = load_env({"PUID": "1000", "PGID": "1000", "QBIT_USERNAME": "u", "QBIT_PASSWORD": "p"})
        self.assertEqual((env.puid, env.pgid), (1000, 1000))
        with self.assertRaises(ConfigError):
            load_env({"PUID": "x", "PGID": "1000", "QBIT_USERNAME": "u", "QBIT_PASSWORD": "p"})
        with self.assertRaises(ConfigError):
            load_env({"PUID": "1", "PGID": "1", "QBIT_USERNAME": "u"})


if __name__ == "__main__":
    unittest.main()
