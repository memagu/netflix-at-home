"""Load desired.toml and environment settings."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Env:
    puid: int
    pgid: int
    qbit_username: str
    qbit_password: str
    qbit_webui_port: int
    jellyfin_admin_user: str
    jellyfin_admin_password: str
    watch_url: str
    requests_url: str
    public_mode: bool


DEFAULT_PASSWORD = "change-this-password"


def load_desired(path: str | Path) -> dict:
    try:
        desired = tomllib.loads(Path(path).read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc

    for section in ("jellyfin_enhanced", "qbittorrent"):
        if section not in desired:
            raise ConfigError(f"{path}: missing [{section}]")
    je = desired["jellyfin_enhanced"]
    if je.get("enabled") and not all(
        je.get(key) for key in ("version", "asset", "url", "sha256")
    ):
        raise ConfigError(
            f"{path}: jellyfin_enhanced needs version, asset, url and sha256"
        )
    return desired


def load_env() -> Env:
    try:
        env = Env(
            puid=int(os.environ["PUID"]),
            pgid=int(os.environ["PGID"]),
            qbit_username=os.environ["QBIT_USERNAME"],
            qbit_password=os.environ["QBIT_PASSWORD"],
            qbit_webui_port=int(os.environ["QBIT_WEBUI_PORT"]),
            jellyfin_admin_user=os.environ["JELLYFIN_ADMIN_USER"],
            jellyfin_admin_password=os.environ["JELLYFIN_ADMIN_PASSWORD"],
            watch_url=os.environ["WATCH_URL"],
            requests_url=os.environ["REQUESTS_URL"],
            public_mode=os.environ.get("PUBLIC_MODE", "false").lower() in ("1", "true", "yes"),
        )
    except (KeyError, ValueError) as exc:
        raise ConfigError(f"invalid environment: {exc}") from exc
    if env.public_mode and DEFAULT_PASSWORD in (env.qbit_password, env.jellyfin_admin_password):
        raise ConfigError("PUBLIC_MODE=true requires changing the default qBittorrent/Jellyfin passwords")
    return env
