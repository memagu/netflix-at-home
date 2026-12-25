import os
import zipfile

import pytest
from provision.config import Env
from provision.je_plugin import sha256_file
from provision.seed import seed
from provision.verify import verify_static


def desired(enabled, sha="0" * 64):
    return {
        "jellyfin_enhanced": {
            "enabled": enabled,
            "version": "1.2.3",
            "url": "https://example.invalid/je.zip",
            "sha256": sha,
        },
        "qbittorrent": {},
    }


@pytest.fixture
def paths(tmp_path):
    return tmp_path / "config", tmp_path / "downloads", tmp_path / "media"


@pytest.fixture
def env():
    return Env(
        puid=1000,
        pgid=1000,
        admin_user="admin",
        admin_password="secret",
        admin_bind_addr="127.0.0.1",
        qbit_webui_port=8080,
        radarr_port=7878,
        sonarr_port=8989,
        bazarr_port=6767,
        admin_url_base="http://localhost",
        watch_url="http://watch",
        requests_url="http://requests",
        public_mode=False,
        admin_local_bypass=False,
    )


def test_seed_without_je(paths, env):
    config, downloads, media = paths
    changes = seed(desired(False), env, config, downloads, media)
    assert len(changes) == 1
    assert verify_static(desired(False), env, config, downloads, media) == []
    assert (media / "movies").is_dir()


def test_seed_with_je_is_idempotent(paths, env, tmp_path):
    config, downloads, media = paths
    archive = tmp_path / "je.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("Jellyfin.Plugin.JellyfinEnhanced.dll", b"dll")
    cfg = desired(True, sha256_file(archive))

    def fetch(url, dest):
        dest.write_bytes(archive.read_bytes())

    assert len(seed(cfg, env, config, downloads, media, fetch=fetch)) == 2
    assert verify_static(cfg, env, config, downloads, media) == []
    assert seed(cfg, env, config, downloads, media, fetch=fetch) == []


def test_verify_reports_specific_problems(paths, env):
    config, downloads, media = paths
    seed(desired(False), env, config, downloads, media)
    qbit_conf = config / "qbittorrent" / "qBittorrent" / "qBittorrent.conf"
    qbit_conf.unlink()
    failures = verify_static(desired(False), env, config, downloads, media)
    assert any("qBittorrent WebUI credentials" in failure for failure in failures)

    (downloads / "incomplete").rmdir()
    failures = verify_static(desired(False), env, config, downloads, media)
    assert any("missing runtime directory" in failure for failure in failures)


def test_seed_chowns_root_owned_paths(monkeypatch, paths, env):
    config, downloads, media = paths
    chowns = []
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "chown", lambda path, uid, gid: chowns.append((path, uid, gid)))
    seed(desired(False), env, config, downloads, media)
    assert all(uid == 1000 and gid == 1000 for _, uid, gid in chowns)
    assert any(
        path == config / "qbittorrent" / "qBittorrent" / "qBittorrent.conf" for path, _, _ in chowns
    )
