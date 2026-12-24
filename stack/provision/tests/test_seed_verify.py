import zipfile

import pytest

from provision.config import Env
from provision.je_plugin import sha256_file
from provision.seed import seed
from provision.verify import verify


def desired(enabled, sha="0" * 64):
    return {
        "jellyfin_enhanced": {
            "enabled": enabled,
            "version": "1.2.3",
            "asset": "je.zip",
            "url": "https://example.invalid/je.zip",
            "sha256": sha,
        },
        "qbittorrent": {},
    }


@pytest.fixture
def paths(tmp_path):
    return tmp_path / "config", tmp_path / "downloads", tmp_path / "media"


def test_seed_without_je(paths):
    config, downloads, media = paths
    env = Env(1000, 1000, "admin", "secret")
    changes = seed(desired(False), env, config, downloads, media)
    assert len(changes) == 1
    assert verify(desired(False), env, config, downloads, media) == []
    assert (media / "movies").is_dir()


def test_seed_with_je_is_idempotent(paths, tmp_path):
    config, downloads, media = paths
    env = Env(1000, 1000, "admin", "secret")
    archive = tmp_path / "je.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("Jellyfin.Plugin.JellyfinEnhanced.dll", b"dll")
    cfg = desired(True, sha256_file(archive))

    def fetch(url, dest):
        dest.write_bytes(archive.read_bytes())

    assert len(seed(cfg, env, config, downloads, media, fetch=fetch)) == 2
    assert verify(cfg, env, config, downloads, media) == []
    assert seed(cfg, env, config, downloads, media, fetch=fetch) == []


def test_verify_reports_missing(paths):
    config, downloads, media = paths
    env = Env(1000, 1000, "admin", "secret")
    assert verify(desired(False), env, config, downloads, media)
