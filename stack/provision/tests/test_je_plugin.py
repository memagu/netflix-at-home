import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from provision.je_plugin import SeedError, install, is_installed, problems, sha256_file


def make_zip(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


class JePluginTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.archive = self.root / "je.zip"
        make_zip(self.archive, {"Jellyfin.Plugin.JellyfinEnhanced.dll": b"dll-bytes"})
        self.cfg = {
            "enabled": True,
            "version": "1.2.3",
            "asset": "je.zip",
            "url": "https://example.invalid/je.zip",
            "sha256": sha256_file(self.archive),
        }
        self.jf = self.root / "jellyfin"

    def test_install_and_marker(self):
        calls = []

        def fetch(url, dest):
            calls.append(url)
            dest.write_bytes(self.archive.read_bytes())

        self.assertTrue(install(self.jf, self.cfg, fetch=fetch))
        self.assertEqual(calls, [self.cfg["url"]])
        self.assertTrue(is_installed(self.jf, self.cfg))
        dll = self.jf / "data" / "plugins" / "JellyfinEnhanced_1.2.3" / "Jellyfin.Plugin.JellyfinEnhanced.dll"
        self.assertEqual(dll.read_bytes(), b"dll-bytes")
        self.assertFalse(install(self.jf, self.cfg, fetch=fetch))
        self.assertEqual(len(calls), 1)
        self.assertEqual(problems(self.jf, self.cfg), [])

    def test_checksum_mismatch(self):
        def fetch(url, dest):
            dest.write_bytes(b"not the zip")

        with self.assertRaises(SeedError):
            install(self.jf, self.cfg, fetch=fetch)
        self.assertFalse(is_installed(self.jf, self.cfg))

    def test_rejects_traversal(self):
        bad = self.root / "bad.zip"
        make_zip(bad, {"../evil.dll": b"x"})
        cfg = dict(self.cfg, sha256=sha256_file(bad))

        def fetch(url, dest):
            dest.write_bytes(bad.read_bytes())

        with self.assertRaises(SeedError):
            install(self.jf, cfg, fetch=fetch)

    def test_requires_dll(self):
        bad = self.root / "nodll.zip"
        make_zip(bad, {"readme.txt": b"x"})
        cfg = dict(self.cfg, sha256=sha256_file(bad))

        def fetch(url, dest):
            dest.write_bytes(bad.read_bytes())

        with self.assertRaises(SeedError):
            install(self.jf, cfg, fetch=fetch)


if __name__ == "__main__":
    unittest.main()
