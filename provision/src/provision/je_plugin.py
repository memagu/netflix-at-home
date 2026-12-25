"""Install a pinned Jellyfin Enhanced zip into Jellyfin's plugin directory."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

import requests

JE_GUID = "f69e946a-4b3c-4e9a-8f0a-8d7c1b2c4d9b"
PLUGIN_DIR_PREFIX = "JellyfinEnhanced"


class SeedError(Exception):
    pass


def sha256_file(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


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


def plugins_dir(jellyfin_config_dir: Path) -> Path:
    return jellyfin_config_dir / "data" / "plugins"


def plugin_path(jellyfin_config_dir: Path, config: dict) -> Path:
    return plugins_dir(jellyfin_config_dir) / f"JellyfinEnhanced_{config['version']}"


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
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(extracted)

        files = [p.relative_to(extracted).as_posix() for p in extracted.rglob("*") if p.is_file()]
        if not any(name.endswith(".dll") for name in files):
            raise SeedError("plugin archive contains no DLL")
        if target.exists():
            shutil.rmtree(target)
        extracted.rename(target)

    (target / ".installed.json").write_text(
        json.dumps({"version": config["version"], "sha256": expected, "files": files})
    )
    for sibling in target.parent.glob(f"{PLUGIN_DIR_PREFIX}_*"):
        if sibling != target and sibling.is_dir():
            shutil.rmtree(sibling)
    return True
