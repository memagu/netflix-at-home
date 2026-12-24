import tempfile
import unittest
import zipfile
from pathlib import Path

from provision.config import EnvSettings
from provision.je_plugin import sha256_file
from provision.seed import seed
from provision.verify import verify


def desired(enabled=True, sha="0" * 64):
    return {
        "jellyfin_enhanced": {
            "enabled": enabled,
            "version": "1.2.3",
            "asset": "je.zip",
            "url": "https://example.invalid/je.zip",
            "sha256": sha,
        },
        "qbittorrent": {
            "save_path": "/downloads",
            "temp_path": "/downloads/incomplete",
            "temp_path_enabled": False,
            "seed_ratio": 1.2,
            "share_limit_action": "stop",
            "excluded_file_names": ["*.lnk"],
            "queueing_enabled": True,
            "upnp": False,
            "locale": "en",
            "categories": ["radarr", "tv-sonarr"],
        },
    }


class SeedVerifyTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        root = Path(self.td.name)
        self.config = root / "config"
        self.downloads = root / "downloads"
        self.media = root / "media"
        self.env = EnvSettings(1000, 1000, "admin", "secret")

    def test_seed_without_je_and_verify(self):
        changes = seed(
            desired(enabled=False),
            self.env,
            self.config,
            self.downloads,
            self.media,
        )
        self.assertEqual(len(changes), 1)
        self.assertEqual(verify(desired(enabled=False), self.env, self.config, self.downloads, self.media), [])
        self.assertTrue((self.media / "movies").is_dir())
        self.assertTrue((self.downloads / "incomplete").is_dir())

    def test_seed_with_je_and_verify(self):
        archive = Path(self.td.name) / "je.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("Jellyfin.Plugin.JellyfinEnhanced.dll", b"dll")
        cfg = desired(enabled=True, sha=sha256_file(archive))

        def fetch(url, dest):
            dest.write_bytes(archive.read_bytes())

        changes = seed(cfg, self.env, self.config, self.downloads, self.media, fetch=fetch)
        self.assertEqual(len(changes), 2)
        self.assertEqual(verify(cfg, self.env, self.config, self.downloads, self.media), [])
        self.assertEqual(
            seed(cfg, self.env, self.config, self.downloads, self.media, fetch=fetch), []
        )

    def test_verify_reports_missing(self):
        failures = verify(desired(enabled=False), self.env, self.config, self.downloads, self.media)
        self.assertTrue(failures)


if __name__ == "__main__":
    unittest.main()
