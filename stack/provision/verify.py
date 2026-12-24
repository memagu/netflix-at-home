"""Read-only checks for seeded state (extended with API checks in later phases)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from . import je_plugin, qbit_config
from .config import EnvSettings
from .seed import APPS


def verify(
    desired: Mapping[str, Any],
    env: EnvSettings,
    config_dir: Path = Path("/config"),
    downloads_dir: Path = Path("/downloads"),
    media_dir: Path = Path("/media"),
) -> list[str]:
    failures: list[str] = []

    required_dirs = (
        [config_dir / name for name in APPS]
        + [downloads_dir, downloads_dir / "incomplete", media_dir, media_dir / "movies", media_dir / "shows"]
    )
    for path in required_dirs:
        if not path.is_dir():
            failures.append(f"missing runtime directory: {path}")

    qbit_conf = config_dir / "qbittorrent" / "qBittorrent" / "qBittorrent.conf"
    if not qbit_config.credentials_match(qbit_conf, env.qbit_username, env.qbit_password):
        failures.append("qBittorrent WebUI credentials missing or do not match environment")

    je_cfg = desired["jellyfin_enhanced"]
    if je_cfg["enabled"]:
        failures.extend(je_plugin.problems(config_dir / "jellyfin", je_cfg))
    return failures
