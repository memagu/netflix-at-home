"""qBittorrent 5.x config seeding (PBKDF2 WebUI credentials)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from pathlib import Path

PBKDF2_ITERATIONS = 100_000
_SALT_BYTES = 16
_KEY_BYTES = 64
_STORED_RE = re.compile(r'^"?@ByteArray\(([^:]+):([^)]+)\)"?$')


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = os.urandom(_SALT_BYTES) if salt is None else salt
    key = hashlib.pbkdf2_hmac(
        "sha512", password.encode(), salt, PBKDF2_ITERATIONS, dklen=_KEY_BYTES
    )
    return (
        '"@ByteArray('
        + base64.b64encode(salt).decode()
        + ":"
        + base64.b64encode(key).decode()
        + ')"'
    )


def verify_password(stored: str, password: str) -> bool:
    match = _STORED_RE.match(stored.strip())
    if not match:
        return False
    try:
        salt = base64.b64decode(match.group(1), validate=True)
        expected = base64.b64decode(match.group(2), validate=True)
    except ValueError:
        return False
    if len(salt) != _SALT_BYTES or len(expected) != _KEY_BYTES:
        return False
    actual = hashlib.pbkdf2_hmac(
        "sha512", password.encode(), salt, PBKDF2_ITERATIONS, dklen=_KEY_BYTES
    )
    return hmac.compare_digest(actual, expected)


def _find_section(lines: list[str], section: str) -> tuple[int, int] | None:
    """Return (start, end) line indexes for a section body; header at start - 1."""
    header = f"[{section}]"
    for i, line in enumerate(lines):
        if line.strip() == header:
            end = len(lines)
            for j in range(i + 1, len(lines)):
                stripped = lines[j].strip()
                if stripped.startswith("[") and stripped.endswith("]"):
                    end = j
                    break
            return i, end
    return None


def get_value(text: str, section: str, key: str) -> str | None:
    lines = text.splitlines()
    bounds = _find_section(lines, section)
    if bounds is None:
        return None
    start, end = bounds
    prefix = f"{key}="
    for line in lines[start + 1 : end]:
        if line.startswith(prefix):
            return line[len(prefix) :].strip()
    return None


def _set_values(text: str, section: str, updates: dict[str, str]) -> str:
    lines = text.splitlines()
    bounds = _find_section(lines, section)
    if bounds is None:
        if lines and lines[-1].strip() != "":
            lines.append("")
        lines.append(f"[{section}]")
        lines.extend(f"{k}={v}" for k, v in updates.items())
        return "\n".join(lines) + "\n"

    start, end = bounds
    remaining = dict(updates)
    for i in range(start + 1, end):
        key, sep, _ = lines[i].partition("=")
        if sep and key in remaining:
            lines[i] = f"{key}={remaining.pop(key)}"
    insert_at = end
    while insert_at > start + 1 and lines[insert_at - 1].strip() == "":
        insert_at -= 1
    for key, value in remaining.items():
        lines.insert(insert_at, f"{key}={value}")
        insert_at += 1
    return "\n".join(lines).rstrip("\n") + "\n"


def ensure_credentials(text: str, username: str, password: str) -> tuple[str, bool]:
    """Ensure [WebUI] credentials match; return (new_text, changed)."""
    stored = get_value(text, "WebUI", "Password_PBKDF2")
    current_user = get_value(text, "WebUI", "Username")
    if (
        stored is not None
        and current_user is not None
        and current_user.strip('"') == username
        and verify_password(stored, password)
    ):
        updates = {}
        changed = False
    else:
        updates = {
            "Username": username,
            "Password_PBKDF2": hash_password(password),
        }
        changed = True

    before = text
    text = _set_values(text, "LegalNotice", {"Accepted": "true"})
    text = _set_values(
        text,
        "WebUI",
        {
            "Address": "*",
            "ServerDomains": "*",
            **updates,
        },
    )
    return text, changed or text != before


def seed_file(path: Path, username: str, password: str) -> bool:
    existing = path.read_text() if path.exists() else ""
    new_text, changed = ensure_credentials(existing, username, password)
    if not changed:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(new_text)
    tmp.replace(path)
    return True


def credentials_match(path: Path, username: str, password: str) -> bool:
    if not path.exists():
        return False
    text = path.read_text()
    stored_user = get_value(text, "WebUI", "Username")
    stored_pw = get_value(text, "WebUI", "Password_PBKDF2")
    if not stored_user or not stored_pw:
        return False
    return stored_user.strip('"') == username and verify_password(stored_pw, password)
