"""Pre-start seeding: runtime dirs, qBittorrent credentials, JE plugin."""

from __future__ import annotations

import os
from pathlib import Path

from . import je_plugin, qbit_config
from .config import Env

APPS = ("qbittorrent", "prowlarr", "radarr", "sonarr", "bazarr", "jellyfin", "seerr")


def _chown_tree(path: Path, env: Env) -> None:
    if os.geteuid() != 0 or not path.exists():
        return
    for root, dirs, files in os.walk(path):
        os.chown(root, env.puid, env.pgid)
        for name in dirs + files:
            os.chown(os.path.join(root, name), env.puid, env.pgid)


def seed(
    desired: dict,
    env: Env,
    config_dir: Path = Path("/config"),
    downloads_dir: Path = Path("/downloads"),
    media_dir: Path = Path("/media"),
    fetch=je_plugin.download,
) -> list[str]:
    changed: list[str] = []
    dirs = [config_dir, *(config_dir / name for name in APPS)]
    dirs += [downloads_dir, downloads_dir / "incomplete"]
    dirs += [media_dir, media_dir / "movies", media_dir / "shows"]
    for path in dirs:
        path.mkdir(parents=True, exist_ok=True)
        if os.geteuid() == 0:
            os.chown(path, env.puid, env.pgid)

    qbit_dir = config_dir / "qbittorrent" / "qBittorrent"
    qbit_dir.mkdir(parents=True, exist_ok=True)
    qbit_conf = qbit_dir / "qBittorrent.conf"
    if qbit_config.seed_file(qbit_conf, env.qbit_username, env.qbit_password):
        changed.append("qBittorrent WebUI credentials written")
    if os.geteuid() == 0:
        os.chown(qbit_dir, env.puid, env.pgid)
        os.chown(qbit_conf, env.puid, env.pgid)

    je = desired["jellyfin_enhanced"]
    if je["enabled"]:
        jellyfin_dir = config_dir / "jellyfin"
        if je_plugin.install(jellyfin_dir, je, fetch=fetch):
            changed.append(f"Jellyfin Enhanced {je['version']} installed")
        data_dir = jellyfin_dir / "data"
        if os.geteuid() == 0 and data_dir.exists():
            os.chown(data_dir, env.puid, env.pgid)
        _chown_tree(data_dir / "plugins", env)
    return changed
