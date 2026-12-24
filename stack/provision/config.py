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
        return Env(
            puid=int(os.environ["PUID"]),
            pgid=int(os.environ["PGID"]),
            qbit_username=os.environ["QBIT_USERNAME"],
            qbit_password=os.environ["QBIT_PASSWORD"],
        )
    except (KeyError, ValueError) as exc:
        raise ConfigError(f"invalid environment: {exc}") from exc
