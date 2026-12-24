import tempfile
import unittest
from pathlib import Path

from provision.qbit_config import (
    credentials_match,
    ensure_credentials,
    get_value,
    hash_password,
    seed_file,
    verify_password,
)

EXISTING = """\
[BitTorrent]
Session\\Port=6881

[WebUI]
Address=*
Password_PBKDF2="@ByteArray(AAAAAAAAAAAAAAAAAAAAAA==:BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB)==)"
ServerDomains=*
Username=admin
"""


class QbitConfigTests(unittest.TestCase):
    def test_hash_roundtrip(self):
        stored = hash_password("secret")
        self.assertTrue(verify_password(stored, "secret"))
        self.assertFalse(verify_password(stored, "wrong"))
        self.assertFalse(verify_password("bogus", "secret"))

    def test_seed_new_file(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "qBittorrent.conf"
            self.assertTrue(seed_file(path, "admin", "secret"))
            self.assertTrue(credentials_match(path, "admin", "secret"))
            self.assertEqual(get_value(path.read_text(), "LegalNotice", "Accepted"), "true")
            self.assertEqual(get_value(path.read_text(), "WebUI", "Address"), "*")

    def test_idempotent_and_updates_password(self):
        text, changed = ensure_credentials(EXISTING, "admin", "secret")
        self.assertTrue(changed)
        self.assertTrue(verify_password(get_value(text, "WebUI", "Password_PBKDF2"), "secret"))
        self.assertIn("Session\\Port=6881", text)
        text2, changed2 = ensure_credentials(text, "admin", "secret")
        self.assertFalse(changed2)
        self.assertEqual(text, text2)
        text3, changed3 = ensure_credentials(text, "admin", "new-secret")
        self.assertTrue(changed3)
        self.assertTrue(verify_password(get_value(text3, "WebUI", "Password_PBKDF2"), "new-secret"))
        self.assertFalse(verify_password(get_value(text3, "WebUI", "Password_PBKDF2"), "secret"))

    def test_appends_webui_section(self):
        text, changed = ensure_credentials("[BitTorrent]\nSession\\Port=6881\n", "admin", "secret")
        self.assertTrue(changed)
        self.assertEqual(get_value(text, "WebUI", "Username"), "admin")
        self.assertEqual(get_value(text, "LegalNotice", "Accepted"), "true")


if __name__ == "__main__":
    unittest.main()
