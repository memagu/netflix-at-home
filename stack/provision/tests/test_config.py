import pytest

from provision.config import ConfigError, load_desired, load_env

DESIRED = """\
[jellyfin_enhanced]
enabled = true
version = "1.0"
asset = "a.zip"
url = "https://example.invalid/a.zip"
sha256 = "aaaa"

[qbittorrent]
save_path = "/downloads"
"""


def test_loads_valid_config(tmp_path):
    path = tmp_path / "desired.toml"
    path.write_text(DESIRED)
    assert load_desired(path)["qbittorrent"]["save_path"] == "/downloads"


def test_missing_section(tmp_path):
    path = tmp_path / "desired.toml"
    path.write_text("[jellyfin_enhanced]\nenabled = false\n")
    with pytest.raises(ConfigError):
        load_desired(path)


def test_je_requires_pin_fields(tmp_path):
    path = tmp_path / "desired.toml"
    path.write_text(DESIRED.replace('sha256 = "aaaa"', 'sha256 = ""'))
    with pytest.raises(ConfigError):
        load_desired(path)


def test_load_env(monkeypatch):
    monkeypatch.setenv("PUID", "1000")
    monkeypatch.setenv("PGID", "1000")
    monkeypatch.setenv("QBIT_USERNAME", "u")
    monkeypatch.setenv("QBIT_PASSWORD", "p")
    env = load_env()
    assert (env.puid, env.pgid, env.qbit_username) == (1000, 1000, "u")


def test_load_env_missing(monkeypatch):
    for key in ("PUID", "PGID", "QBIT_USERNAME", "QBIT_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ConfigError):
        load_env()
