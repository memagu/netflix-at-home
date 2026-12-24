"""Load and validate desired state and environment settings."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


class ConfigError(Exception):
    """Invalid or missing configuration."""


@dataclass(frozen=True)
class EnvSettings:
    puid: int
    pgid: int
    qbit_username: str
    qbit_password: str


def load_desired(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except OSError as exc:
        raise ConfigError(f"cannot read desired config {path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from exc

    je = data.get("jellyfin_enhanced")
    if not isinstance(je, dict):
        raise ConfigError("missing [jellyfin_enhanced] section")
    if not isinstance(je.get("enabled"), bool):
        raise ConfigError("jellyfin_enhanced.enabled must be a boolean")
    if je["enabled"]:
        for key in ("version", "asset", "url", "sha256"):
            if not isinstance(je.get(key), str) or not je[key].strip():
                raise ConfigError(f"jellyfin_enhanced.{key} is required when enabled")
        sha = je["sha256"].lower()
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ConfigError("jellyfin_enhanced.sha256 must be a 64-character hex digest")
        if not je["url"].startswith("https://"):
            raise ConfigError("jellyfin_enhanced.url must be https://")

    qbit = data.get("qbittorrent")
    if not isinstance(qbit, dict):
        raise ConfigError("missing [qbittorrent] section")
    for key in ("save_path", "temp_path", "locale"):
        if not isinstance(qbit.get(key), str) or not qbit[key]:
            raise ConfigError(f"qbittorrent.{key} must be a non-empty string")
    for key in ("temp_path_enabled", "queueing_enabled", "upnp"):
        if not isinstance(qbit.get(key), bool):
            raise ConfigError(f"qbittorrent.{key} must be a boolean")
    if not isinstance(qbit.get("seed_ratio"), (int, float)) or isinstance(
        qbit.get("seed_ratio"), bool
    ):
        raise ConfigError("qbittorrent.seed_ratio must be a number")
    if qbit["share_limit_action"] not in ("stop", "remove", "remove_with_content"):
        raise ConfigError(
            "qbittorrent.share_limit_action must be stop, remove or remove_with_content"
        )
    excluded = qbit.get("excluded_file_names")
    if not isinstance(excluded, list) or not all(isinstance(x, str) for x in excluded):
        raise ConfigError("qbittorrent.excluded_file_names must be a list of strings")
    categories = qbit.get("categories")
    if not isinstance(categories, list) or not all(isinstance(x, str) for x in categories):
        raise ConfigError("qbittorrent.categories must be a list of strings")

    indexers = data.get("prowlarr", {}).get("indexers", [])
    if not isinstance(indexers, list):
        raise ConfigError("prowlarr.indexers must be an array of tables")
    for idx, entry in enumerate(indexers):
        if not isinstance(entry, dict):
            raise ConfigError(f"prowlarr.indexers[{idx}] must be a table")
        has_id = isinstance(entry.get("id"), str) and bool(entry["id"].strip())
        has_name = isinstance(entry.get("name"), str) and bool(entry["name"].strip())
        if has_id == has_name:
            raise ConfigError(
                f"prowlarr.indexers[{idx}] needs exactly one of id or name"
            )
        if "solver" in entry and not isinstance(entry["solver"], bool):
            raise ConfigError(f"prowlarr.indexers[{idx}].solver must be a boolean")
        if "tags" in entry and (
            not isinstance(entry["tags"], list)
            or not all(isinstance(t, str) for t in entry["tags"])
        ):
            raise ConfigError(f"prowlarr.indexers[{idx}].tags must be a list of strings")

    return data


def load_env(environ: Mapping[str, str] | None = None) -> EnvSettings:
    env = os.environ if environ is None else environ
    try:
        puid = int(env.get("PUID", ""))
        pgid = int(env.get("PGID", ""))
    except ValueError as exc:
        raise ConfigError("PUID and PGID must be integers") from exc
    if puid < 0 or pgid < 0:
        raise ConfigError("PUID and PGID must be non-negative")
    username = env.get("QBIT_USERNAME", "").strip()
    password = env.get("QBIT_PASSWORD", "")
    if not username or not password:
        raise ConfigError("QBIT_USERNAME and QBIT_PASSWORD are required")
    return EnvSettings(puid=puid, pgid=pgid, qbit_username=username, qbit_password=password)
