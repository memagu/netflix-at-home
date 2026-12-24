"""Install a pinned Jellyfin Enhanced zip into Jellyfin's plugin directory."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Callable

import requests


class SeedError(Exception):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path) -> None:
    if not url.startswith("https://"):
        raise SeedError(f"refusing non-HTTPS download: {url}")
    with requests.get(
        url, stream=True, timeout=60, headers={"User-Agent": "netflix-at-home-provisioner"}
    ) as response:
        response.raise_for_status()
        with dest.open("wb") as out:
            for chunk in response.iter_content(1024 * 1024):
                out.write(chunk)


def plugin_path(jellyfin_config_dir: Path, config: dict) -> Path:
    return (
        jellyfin_config_dir
        / "data"
        / "plugins"
        / f"JellyfinEnhanced_{config['version']}"
    )


def installed(jellyfin_config_dir: Path, config: dict) -> bool:
    target = plugin_path(jellyfin_config_dir, config)
    marker = target / ".installed.json"
    if not marker.exists():
        return False
    try:
        meta = json.loads(marker.read_text())
    except ValueError:
        return False
    return meta.get("sha256") == config["sha256"].lower() and all(
        (target / name).is_file() for name in meta.get("files", [])
    )


def install(
    jellyfin_config_dir: Path,
    config: dict,
    fetch: Callable[[str, Path], None] = download,
) -> bool:
    if installed(jellyfin_config_dir, config):
        return False

    target = plugin_path(jellyfin_config_dir, config)
    plugins_dir = target.parent
    plugins_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=plugins_dir) as tmp:
        tmp_path = Path(tmp)
        archive = tmp_path / "plugin.zip"
        fetch(config["url"], archive)
        expected = config["sha256"].lower()
        actual = sha256_file(archive)
        if actual != expected:
            raise SeedError(f"checksum mismatch: expected {expected}, got {actual}")

        extracted = tmp_path / "extracted"
        extracted.mkdir()
        with zipfile.ZipFile(archive) as zf:
            for name in zf.namelist():
                rel = Path(name)
                if rel.is_absolute() or ".." in rel.parts:
                    raise SeedError(f"unsafe path in plugin archive: {name}")
                if name.endswith("/"):
                    continue
                dest = extracted / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(name))

        files = [p.relative_to(extracted).as_posix() for p in extracted.rglob("*") if p.is_file()]
        if not any(name.endswith(".dll") for name in files):
            raise SeedError("plugin archive contains no DLL")
        if target.exists():
            shutil.rmtree(target)
        extracted.rename(target)

    (target / ".installed.json").write_text(
        json.dumps({"version": config["version"], "sha256": expected, "files": files})
    )
    return True
