"""Desired state, environment, and shared paths."""

from __future__ import annotations

import os
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

CONFIG_DIR = Path("/config")
DOWNLOADS_DIR = Path("/downloads")
MEDIA_DIR = Path("/media")
APPS = ("qbittorrent", "prowlarr", "radarr", "sonarr", "bazarr", "jellyfin", "seerr")
DEFAULT_PASSWORD = "change-this-password"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Service:
    name: str
    port: int
    api: str = ""

    @property
    def host(self) -> str:
        return self.name

    @property
    def root_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def api_url(self) -> str:
        return f"{self.root_url}/{self.api}" if self.api else self.root_url


@dataclass(frozen=True)
class Topology:
    radarr: Service
    sonarr: Service
    prowlarr: Service
    bazarr: Service
    jellyfin: Service
    seerr: Service
    flaresolverr: Service

    @property
    def arr(self) -> tuple[Service, Service]:
        return self.radarr, self.sonarr


@dataclass(frozen=True)
class Env:
    puid: int
    pgid: int
    admin_user: str
    admin_password: str
    admin_bind_addr: str
    qbit_webui_port: int
    radarr_port: int
    sonarr_port: int
    bazarr_port: int
    admin_url_base: str
    watch_url: str
    requests_url: str
    public_mode: bool
    admin_local_bypass: bool
    services: Topology


def load_desired(path: str | Path) -> dict:
    try:
        desired = tomllib.loads(Path(path).read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc

    for section in (
        "locale",
        "jellyfin",
        "jellyfin_enhanced",
        "qbittorrent",
        "radarr",
        "sonarr",
        "prowlarr",
        "solver",
        "seerr",
    ):
        if section not in desired:
            raise ConfigError(f"{path}: missing [{section}]")
    je = desired["jellyfin_enhanced"]
    if not isinstance(je.get("enabled"), bool):
        raise ConfigError(f"{path}: jellyfin_enhanced.enabled must be a boolean")
    if je["enabled"] and not all(je.get(key) for key in ("version", "url", "sha256")):
        raise ConfigError(f"{path}: jellyfin_enhanced needs version, url and sha256")
    return desired


def _required(name: str) -> str:
    try:
        return os.environ[name]
    except KeyError as exc:
        raise ConfigError(f"missing environment variable: {name}") from exc


def _required_int(name: str) -> int:
    try:
        return int(_required(name))
    except ValueError as exc:
        raise ConfigError(f"invalid integer environment variable: {name}") from exc


def load_env() -> Env:
    env = Env(
        puid=_required_int("PUID"),
        pgid=_required_int("PGID"),
        admin_user=_required("NAH_ADMIN_USER"),
        admin_password=_required("NAH_ADMIN_PASSWORD"),
        admin_bind_addr=_required("NAH_ADMIN_BIND_ADDR"),
        qbit_webui_port=_required_int("NAH_QBIT_WEBUI_PORT"),
        radarr_port=_required_int("NAH_RADARR_PORT"),
        sonarr_port=_required_int("NAH_SONARR_PORT"),
        bazarr_port=_required_int("NAH_BAZARR_PORT"),
        admin_url_base=_required("NAH_ADMIN_URL_BASE"),
        watch_url=_required("NAH_WATCH_URL"),
        requests_url=_required("NAH_REQUESTS_URL"),
        public_mode=_flag(_required("NAH_PUBLIC_MODE")),
        admin_local_bypass=_flag(_required("NAH_ADMIN_LOCAL_BYPASS")),
        services=Topology(
            radarr=Service("radarr", _required_int("NAH_RADARR_INTERNAL_PORT"), "api/v3"),
            sonarr=Service("sonarr", _required_int("NAH_SONARR_INTERNAL_PORT"), "api/v3"),
            prowlarr=Service("prowlarr", _required_int("NAH_PROWLARR_INTERNAL_PORT"), "api/v1"),
            bazarr=Service("bazarr", _required_int("NAH_BAZARR_INTERNAL_PORT"), "api"),
            jellyfin=Service("jellyfin", _required_int("NAH_JELLYFIN_INTERNAL_PORT")),
            seerr=Service("seerr", _required_int("NAH_SEERR_INTERNAL_PORT"), "api/v1"),
            flaresolverr=Service("flaresolverr", _required_int("NAH_FLARESOLVERR_INTERNAL_PORT")),
        ),
    )
    if env.public_mode and (env.admin_password == DEFAULT_PASSWORD or len(env.admin_password) < 12):
        raise ConfigError(
            "NAH_PUBLIC_MODE=true requires a non-default NAH_ADMIN_PASSWORD of at least 12 characters"
        )
    if env.admin_local_bypass and (
        env.public_mode or env.admin_bind_addr not in ("127.0.0.1", "localhost")
    ):
        raise ConfigError(
            "NAH_ADMIN_LOCAL_BYPASS=true requires loopback NAH_ADMIN_BIND_ADDR and NAH_PUBLIC_MODE=false"
        )
    return env


def _flag(name: str) -> bool:
    return name.lower() in ("1", "true", "yes")


def read_api_key(app: str) -> str:
    key = ET.parse(CONFIG_DIR / app / "config.xml").findtext("ApiKey")
    if not key:
        raise RuntimeError(f"{app}: API key not found in config.xml")
    return key


def runtime_dirs(
    config_dir: Path = CONFIG_DIR,
    downloads_dir: Path = DOWNLOADS_DIR,
    media_dir: Path = MEDIA_DIR,
) -> list[Path]:
    dirs = [config_dir, *(config_dir / app for app in APPS)]
    dirs += [downloads_dir, downloads_dir / "incomplete"]
    dirs += [media_dir, media_dir / "movies", media_dir / "shows"]
    return dirs
