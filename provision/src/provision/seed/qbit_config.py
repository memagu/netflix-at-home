"""qBittorrent 5.x config seeding (WebUI credentials, safe defaults)."""

from __future__ import annotations

import base64
import configparser
import hashlib
import hmac
import io
import os
import re
from pathlib import Path

from ..config import CONFIG_DIR

STORED_RE = re.compile(r'^"?@ByteArray\(([^:]+):([^)]+)\)"?$')


def config_path(config_dir: Path = CONFIG_DIR) -> Path:
    return config_dir / "qbittorrent" / "qBittorrent" / "qBittorrent.conf"


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 100_000, 64)
    return f'"@ByteArray({base64.b64encode(salt).decode()}:{base64.b64encode(key).decode()})"'


def password_matches(stored: str | None, password: str) -> bool:
    match = STORED_RE.match((stored or "").strip())
    if not match:
        return False
    try:
        salt = base64.b64decode(match.group(1), validate=True)
        expected = base64.b64decode(match.group(2), validate=True)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 100_000, 64)
    return hmac.compare_digest(actual, expected)


def _parse(text: str) -> configparser.ConfigParser:
    config = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    config.optionxform = str
    config.read_string(text)
    return config


def seed_file(path: Path, username: str, password: str) -> bool:
    """Update only seeded keys; return True if the file changed."""
    config = _parse(path.read_text() if path.exists() else "")
    changed = False

    if config.get("LegalNotice", "Accepted", fallback=None) != "true":
        if not config.has_section("LegalNotice"):
            config["LegalNotice"] = {}
        config["LegalNotice"]["Accepted"] = "true"
        changed = True

    # Disable UPnP/NAT-PMP before qBittorrent starts so a failed apply never
    # opens a router port.
    if config.get("Network", "PortForwardingEnabled", fallback=None) != "false":
        if not config.has_section("Network"):
            config["Network"] = {}
        config["Network"]["PortForwardingEnabled"] = "false"
        changed = True

    if not config.has_section("WebUI"):
        config["WebUI"] = {}
        changed = True
    webui = config["WebUI"]
    for key, value in (("Address", "*"), ("ServerDomains", "*")):
        if key not in webui:
            webui[key] = value
            changed = True
    if webui.get("Username") != username:
        webui["Username"] = username
        changed = True
    if not password_matches(webui.get("Password_PBKDF2"), password):
        webui["Password_PBKDF2"] = hash_password(password)
        changed = True

    # qBittorrent 5.3 migrates legacy Preferences/WebUI\* keys over the new
    # [WebUI] section; drop them so seeded credentials win.
    if config.has_section("Preferences"):
        legacy = [key for key in config["Preferences"] if key.startswith("WebUI\\")]
        for key in legacy:
            del config["Preferences"][key]
        changed = changed or bool(legacy)

    if not changed:
        return False
    out = io.StringIO()
    config.write(out, space_around_delimiters=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(out.getvalue())
    os.chmod(path, 0o600)
    return True


def credentials_match(path: Path, username: str, password: str) -> bool:
    config = _parse(path.read_text() if path.exists() else "")
    return config.get("WebUI", "Username", fallback=None) == username and password_matches(
        config.get("WebUI", "Password_PBKDF2", fallback=None), password
    )
