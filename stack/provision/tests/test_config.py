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


ENV_KEYS = {
    "PUID": "1000",
    "PGID": "1000",
    "QBIT_USERNAME": "u",
    "QBIT_PASSWORD": "p",
    "QBIT_WEBUI_PORT": "8080",
    "JELLYFIN_ADMIN_USER": "admin",
    "JELLYFIN_ADMIN_PASSWORD": "secret",
    "WATCH_URL": "http://watch",
    "REQUESTS_URL": "http://requests",
}


def test_load_env(monkeypatch):
    for key, value in ENV_KEYS.items():
        monkeypatch.setenv(key, value)
    env = load_env()
    assert (env.puid, env.qbit_username, env.qbit_webui_port) == (1000, "u", 8080)


def test_load_env_missing(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ConfigError):
        load_env()


def test_public_mode_rejects_default_passwords(monkeypatch):
    for key, value in ENV_KEYS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("QBIT_PASSWORD", "change-this-password")
    monkeypatch.setenv("PUBLIC_MODE", "true")
    with pytest.raises(ConfigError):
        load_env()
