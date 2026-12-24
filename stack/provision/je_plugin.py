"""Install a pinned Jellyfin Enhanced release zip into Jellyfin's plugin directory."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Mapping

PLUGIN_DIR_PREFIX = "JellyfinEnhanced"


class SeedError(Exception):
    """Seeding failed."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path) -> None:
    if not url.startswith("https://"):
        raise SeedError(f"refusing non-HTTPS download: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "netflix-at-home-provisioner"})
    with urllib.request.urlopen(request, timeout=60) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)


def _extract_safe(archive: Path, target: Path) -> list[str]:
    files: list[str] = []
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename
            if info.is_dir():
                continue
            pure = Path(name)
            if pure.is_absolute() or ".." in pure.parts or "\\" in name:
                raise SeedError(f"unsafe path in plugin archive: {name}")
            dest = target / pure
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, dest.open("wb") as out:
                shutil.copyfileobj(src, out)
            files.append(pure.as_posix())
    if not any(f.lower().endswith(".dll") for f in files):
        raise SeedError("plugin archive contains no DLL")
    return files


def plugin_path(jellyfin_config_dir: Path, config: Mapping[str, object]) -> Path:
    return (
        jellyfin_config_dir
        / "data"
        / "plugins"
        / f"{PLUGIN_DIR_PREFIX}_{config['version']}"
    )


def is_installed(jellyfin_config_dir: Path, config: Mapping[str, object]) -> bool:
    target = plugin_path(jellyfin_config_dir, config)
    marker = target / ".installed.json"
    if not marker.exists():
        return False
    try:
        meta = json.loads(marker.read_text())
    except (OSError, ValueError):
        return False
    if meta.get("sha256") != str(config["sha256"]).lower():
        return False
    files = meta.get("files")
    return isinstance(files, list) and all((target / f).exists() for f in files)


def install(
    jellyfin_config_dir: Path,
    config: Mapping[str, object],
    fetch: Callable[[str, Path], None] = download,
) -> bool:
    """Install the pinned plugin; return True if anything changed."""
    if is_installed(jellyfin_config_dir, config):
        return False
    target = plugin_path(jellyfin_config_dir, config)
    plugins_root = target.parent
    plugins_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".je-", dir=plugins_root))
    try:
        archive = work / "plugin.zip"
        fetch(str(config["url"]), archive)
        actual = sha256_file(archive)
        expected = str(config["sha256"]).lower()
        if actual != expected:
            raise SeedError(f"plugin checksum mismatch: expected {expected}, got {actual}")
        extracted = work / "extract"
        extracted.mkdir()
        files = _extract_safe(archive, extracted)
        if target.exists():
            shutil.rmtree(target)
        extracted.replace(target)
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise
    else:
        shutil.rmtree(work, ignore_errors=True)
    marker = target / ".installed.json"
    marker.write_text(
        json.dumps(
            {
                "version": config["version"],
                "asset": config["asset"],
                "sha256": str(config["sha256"]).lower(),
                "files": files,
            },
            indent=2,
        )
    )
    return True


def problems(jellyfin_config_dir: Path, config: Mapping[str, object]) -> list[str]:
    if not is_installed(jellyfin_config_dir, config):
        return [
            f"Jellyfin Enhanced {config.get('version')} is not installed or checksum marker differs"
        ]
    return []
