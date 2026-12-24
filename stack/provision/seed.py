"""Pre-start seeding: runtime directories, qBittorrent credentials, JE plugin."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Mapping

from . import je_plugin, qbit_config
from .config import EnvSettings

APPS = ("qbittorrent", "prowlarr", "radarr", "sonarr", "bazarr", "jellyfin", "seerr")


def _ensure_dir(path: Path, uid: int, gid: int) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os.geteuid() == 0:
        os.chown(path, uid, gid)


def _chown_tree(path: Path, uid: int, gid: int) -> None:
    if os.geteuid() != 0 or not path.exists():
        return
    for root, dirs, files in os.walk(path):
        os.chown(root, uid, gid)
        for name in dirs:
            os.chown(os.path.join(root, name), uid, gid)
        for name in files:
            os.chown(os.path.join(root, name), uid, gid)


def prepare_dirs(
    env: EnvSettings,
    config_dir: Path = Path("/config"),
    downloads_dir: Path = Path("/downloads"),
    media_dir: Path = Path("/media"),
) -> None:
    _ensure_dir(config_dir, env.puid, env.pgid)
    for name in APPS:
        _ensure_dir(config_dir / name, env.puid, env.pgid)
    _ensure_dir(downloads_dir, env.puid, env.pgid)
    _ensure_dir(downloads_dir / "incomplete", env.puid, env.pgid)
    _ensure_dir(media_dir, env.puid, env.pgid)
    for name in ("movies", "shows"):
        _ensure_dir(media_dir / name, env.puid, env.pgid)


def seed(
    desired: Mapping[str, Any],
    env: EnvSettings,
    config_dir: Path = Path("/config"),
    downloads_dir: Path = Path("/downloads"),
    media_dir: Path = Path("/media"),
    fetch: Callable[[str, Path], None] = je_plugin.download,
) -> list[str]:
    changed: list[str] = []
    prepare_dirs(env, config_dir, downloads_dir, media_dir)

    qbit_dir = config_dir / "qbittorrent" / "qBittorrent"
    _ensure_dir(qbit_dir, env.puid, env.pgid)
    qbit_conf = qbit_dir / "qBittorrent.conf"
    if qbit_config.seed_file(qbit_conf, env.qbit_username, env.qbit_password):
        changed.append("qBittorrent WebUI credentials written")
    if os.geteuid() == 0 and qbit_conf.exists():
        os.chown(qbit_conf, env.puid, env.pgid)

    je_cfg = desired["jellyfin_enhanced"]
    if je_cfg["enabled"]:
        jellyfin_dir = config_dir / "jellyfin"
        if je_plugin.install(jellyfin_dir, je_cfg, fetch=fetch):
            changed.append(
                f"Jellyfin Enhanced {je_cfg['version']} installed ({je_cfg['sha256'][:12]}…)"
            )
        data_root = jellyfin_dir / "data"
        plugins_root = data_root / "plugins"
        if os.geteuid() == 0 and data_root.exists():
            os.chown(data_root, env.puid, env.pgid)
        _chown_tree(plugins_root, env.puid, env.pgid)
    return changed
