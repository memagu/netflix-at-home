import zipfile

import pytest
from provisioner.seed.je_plugin import SeedError, download, install, installed, sha256_file


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


@pytest.fixture
def cfg(tmp_path):
    archive = tmp_path / "je.zip"
    make_zip(archive, {"Jellyfin.Plugin.JellyfinEnhanced.dll": b"dll"})
    return archive, {
        "enabled": True,
        "version": "1.2.3",
        "asset": "je.zip",
        "url": "https://example.invalid/je.zip",
        "sha256": sha256_file(archive),
    }


def fetch_from(archive):
    def fetch(url, dest):
        dest.write_bytes(archive.read_bytes())

    return fetch


def test_install_and_idempotent(tmp_path, cfg):
    archive, config = cfg
    jf = tmp_path / "jellyfin"
    assert install(jf, config, fetch=fetch_from(archive))
    dll = (
        jf / "data" / "plugins" / "JellyfinEnhanced_1.2.3" / "Jellyfin.Plugin.JellyfinEnhanced.dll"
    )
    assert dll.read_bytes() == b"dll"
    assert installed(jf, config)
    assert not install(jf, config, fetch=fetch_from(archive))


def test_checksum_mismatch(tmp_path, cfg):
    _, config = cfg
    bad = tmp_path / "bad.zip"
    make_zip(bad, {"x.dll": b"x"})
    jf = tmp_path / "jellyfin"
    with pytest.raises(SeedError):
        install(jf, config, fetch=fetch_from(bad))
    assert not installed(jf, config)


def test_failed_upgrade_keeps_installed_version(tmp_path, cfg):
    archive, config = cfg
    jf = tmp_path / "jellyfin"
    assert install(jf, config, fetch=fetch_from(archive))
    bad = tmp_path / "bad.zip"
    make_zip(bad, {"x.dll": b"x"})
    with pytest.raises(SeedError):
        install(jf, dict(config, version="1.2.4"), fetch=fetch_from(bad))
    assert installed(jf, config)


def test_requires_dll(tmp_path, cfg):
    _, config = cfg
    bad = tmp_path / "nodll.zip"
    make_zip(bad, {"readme.txt": b"x"})
    with pytest.raises(SeedError):
        install(
            tmp_path / "jellyfin",
            dict(config, sha256=sha256_file(bad)),
            fetch=fetch_from(bad),
        )


def test_download_rejects_non_https(tmp_path):
    with pytest.raises(SeedError):
        download("http://example.invalid/x.zip", tmp_path / "x.zip")


def test_successful_upgrade_removes_old_version(tmp_path, cfg):
    archive, config = cfg
    jf = tmp_path / "jellyfin"
    assert install(jf, config, fetch=fetch_from(archive))
    new_archive = tmp_path / "je-new.zip"
    make_zip(new_archive, {"Jellyfin.Plugin.JellyfinEnhanced.dll": b"new"})
    new_config = dict(config, version="1.2.4", sha256=sha256_file(new_archive))
    assert install(jf, new_config, fetch=fetch_from(new_archive))
    assert installed(jf, new_config)
    assert not installed(jf, config)
    assert not (jf / "data" / "plugins" / "JellyfinEnhanced_1.2.3").exists()
