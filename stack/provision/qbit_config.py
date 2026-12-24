"""Read/write qBittorrent 5.x WebUI credentials in qBittorrent.conf."""

from __future__ import annotations

import base64
import hashlib
import hmac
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


def _get(text: str, section: str, key: str) -> str | None:
    in_section = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_section = stripped == f"[{section}]"
        elif in_section and line.startswith(f"{key}="):
            return line.split("=", 1)[1]
    return None


def _set(text: str, section: str, values: dict[str, str]) -> str:
    lines = text.splitlines()
    header = f"[{section}]"
    if header not in lines:
        lines += ["", header, *(f"{key}={value}" for key, value in values.items())]
        return "\n".join(lines).lstrip("\n") + "\n"

    start = lines.index(header)
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("[")),
        len(lines),
    )
    remaining = dict(values)
    for i in range(start + 1, end):
        key = lines[i].split("=", 1)[0]
        if key in remaining:
            lines[i] = f"{key}={remaining.pop(key)}"
    lines[end:end] = [f"{key}={value}" for key, value in remaining.items()]
    return "\n".join(lines) + "\n"


def seed_file(path: Path, username: str, password: str) -> bool:
    """Write credentials if they don't already match; return True if changed."""
    text = path.read_text() if path.exists() else ""
    if (
        _get(text, "WebUI", "Username") == username
        and password_matches(_get(text, "WebUI", "Password_PBKDF2"), password)
    ):
        return False

    text = _set(text, "LegalNotice", {"Accepted": "true"})
    text = _set(
        text,
        "WebUI",
        {
            "Address": "*",
            "ServerDomains": "*",
            "Username": username,
            "Password_PBKDF2": hash_password(password),
        },
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return True


def credentials_match(path: Path, username: str, password: str) -> bool:
    text = path.read_text() if path.exists() else ""
    return (
        _get(text, "WebUI", "Username") == username
        and password_matches(_get(text, "WebUI", "Password_PBKDF2"), password)
    )
