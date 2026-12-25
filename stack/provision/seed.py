"""Pre-start seeding: runtime dirs, qBittorrent credentials, JE plugin."""

from __future__ import annotations

import os
from pathlib import Path

from . import je_plugin, qbit_config
from .config import CONFIG_DIR, DOWNLOADS_DIR, MEDIA_DIR, Env, runtime_dirs


def _chown_tree(path: Path, env: Env) -> None:
    if os.geteuid() == 0 and path.exists():
        for item in (path, *path.rglob("*")):
            os.chown(item, env.puid, env.pgid)


def seed(
    desired: dict,
    env: Env,
    config_dir: Path = CONFIG_DIR,
    downloads_dir: Path = DOWNLOADS_DIR,
    media_dir: Path = MEDIA_DIR,
    fetch=je_plugin.download,
) -> list[str]:
    changed: list[str] = []
    for path in runtime_dirs(config_dir, downloads_dir, media_dir):
        path.mkdir(parents=True, exist_ok=True)
        if os.geteuid() == 0:
            os.chown(path, env.puid, env.pgid)

    qbit_dir = config_dir / "qbittorrent" / "qBittorrent"
    qbit_dir.mkdir(parents=True, exist_ok=True)
    qbit_conf = qbit_dir / "qBittorrent.conf"
    if qbit_config.seed_file(qbit_conf, env.admin_user, env.admin_password):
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
