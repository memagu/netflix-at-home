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
    admin_user: str
    admin_password: str
    qbit_webui_port: int
    radarr_port: int
    sonarr_port: int
    bazarr_port: int
    admin_url_base: str
    watch_url: str
    requests_url: str
    public_mode: bool
    admin_local_bypass: bool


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
            admin_user=os.environ["NAH_ADMIN_USER"],
            admin_password=os.environ["NAH_ADMIN_PASSWORD"],
            qbit_webui_port=int(os.environ["NAH_QBIT_WEBUI_PORT"]),
            radarr_port=int(os.environ["NAH_RADARR_PORT"]),
            sonarr_port=int(os.environ["NAH_SONARR_PORT"]),
            bazarr_port=int(os.environ["NAH_BAZARR_PORT"]),
            admin_url_base=os.environ["NAH_ADMIN_URL_BASE"],
            watch_url=os.environ["NAH_WATCH_URL"],
            requests_url=os.environ["NAH_REQUESTS_URL"],
            public_mode=os.environ.get("NAH_PUBLIC_MODE", "false").lower() in ("1", "true", "yes"),
            admin_local_bypass=os.environ.get("NAH_ADMIN_LOCAL_BYPASS", "false").lower()
            in ("1", "true", "yes"),
        )
    except (KeyError, ValueError) as exc:
        raise ConfigError(f"invalid environment: {exc}") from exc
    if env.public_mode and env.admin_password == DEFAULT_PASSWORD:
        raise ConfigError("NAH_PUBLIC_MODE=true requires changing the default NAH_ADMIN_PASSWORD")
    return env
