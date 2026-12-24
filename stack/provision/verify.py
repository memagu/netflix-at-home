"""Read-only checks for seeded state."""

from __future__ import annotations

from pathlib import Path

from . import je_plugin, qbit_config
from .config import Env
from .seed import APPS


def verify(
    desired: dict,
    env: Env,
    config_dir: Path = Path("/config"),
    downloads_dir: Path = Path("/downloads"),
    media_dir: Path = Path("/media"),
) -> list[str]:
    failures = []
    required = [config_dir, *(config_dir / name for name in APPS)]
    required += [downloads_dir, downloads_dir / "incomplete"]
    required += [media_dir, media_dir / "movies", media_dir / "shows"]
    failures += [f"missing runtime directory: {p}" for p in required if not p.is_dir()]

    qbit_conf = config_dir / "qbittorrent" / "qBittorrent" / "qBittorrent.conf"
    if not qbit_config.credentials_match(qbit_conf, env.qbit_username, env.qbit_password):
        failures.append("qBittorrent WebUI credentials missing or do not match environment")

    je = desired["jellyfin_enhanced"]
    if je["enabled"] and not je_plugin.installed(config_dir / "jellyfin", je):
        failures.append(f"Jellyfin Enhanced {je['version']} is not installed")
    return failures
