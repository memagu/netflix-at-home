"""Read/write qBittorrent 5.x WebUI credentials in qBittorrent.conf."""

from __future__ import annotations

import base64
import configparser
import hashlib
import hmac
import io
import os
import re
from pathlib import Path

STORED_RE = re.compile(r'^"?@ByteArray\(([^:]+):([^)]+)\)"?$')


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
    """Write credentials if they don't already match; return True if changed."""
    config = _parse(path.read_text() if path.exists() else "")
    if (
        config.has_section("WebUI")
        and config.get("WebUI", "Username", fallback=None) == username
        and password_matches(config.get("WebUI", "Password_PBKDF2", fallback=None), password)
    ):
        return False

    config["LegalNotice"] = {"Accepted": "true"}
    config["WebUI"] = {
        "Address": "*",
        "ServerDomains": "*",
        "Username": username,
        "Password_PBKDF2": hash_password(password),
    }
    out = io.StringIO()
    config.write(out, space_around_delimiters=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(out.getvalue())
    return True


def credentials_match(path: Path, username: str, password: str) -> bool:
    config = _parse(path.read_text() if path.exists() else "")
    return (
        config.get("WebUI", "Username", fallback=None) == username
        and password_matches(config.get("WebUI", "Password_PBKDF2", fallback=None), password)
    )
