from pathlib import Path

import pytest
from provisioner.config import ConfigError, load_desired, load_env

DESIRED = """\
[jellyfin_enhanced]
enabled = true
version = "1.0"
url = "https://example.invalid/a.zip"
sha256 = "aaaa"

[qbittorrent]
save_path = "/downloads"

[locale]
ui_language = "en-US"
metadata_language = "en"
metadata_country = "SE"
subtitle_languages = ["en"]

[jellyfin]
server_name = "test"

[radarr]
root_folder = "/movies"

[sonarr]
root_folder = "/shows"

[prowlarr]
sync_level = "fullSync"

[solver]
enabled = false

[seerr]
auto_approve = true
"""

ENV_KEYS = {
    "PUID": "1000",
    "PGID": "1000",
    "NAH_ADMIN_USER": "u",
    "NAH_ADMIN_PASSWORD": "long-enough-password",
    "NAH_ADMIN_BIND_ADDR": "127.0.0.1",
    "NAH_QBIT_WEBUI_PORT": "19180",
    "NAH_RADARR_PORT": "17101",
    "NAH_SONARR_PORT": "17102",
    "NAH_BAZARR_PORT": "17103",
    "NAH_ADMIN_URL_BASE": "http://admin.test",
    "NAH_WATCH_URL": "http://watch.test:17205",
    "NAH_REQUESTS_URL": "http://requests.test:17206",
    "NAH_PUBLIC_MODE": "false",
    "NAH_ADMIN_LOCAL_BYPASS": "false",
    "NAH_JELLYFIN_INTERNAL_PORT": "17205",
    "NAH_SEERR_INTERNAL_PORT": "17206",
    "NAH_RADARR_INTERNAL_PORT": "17201",
    "NAH_SONARR_INTERNAL_PORT": "17202",
    "NAH_PROWLARR_INTERNAL_PORT": "17203",
    "NAH_BAZARR_INTERNAL_PORT": "17204",
    "NAH_FLARESOLVERR_INTERNAL_PORT": "17207",
}


@pytest.fixture
def env(monkeypatch):
    for key, value in ENV_KEYS.items():
        monkeypatch.setenv(key, value)


def test_shipped_stack_toml_loads():
    root = Path(__file__).resolve().parents[2]
    assert load_desired(root / "stack.toml")["jellyfin"]["libraries"]


def test_loads_valid_config(tmp_path):
    path = tmp_path / "stack.toml"
    path.write_text(DESIRED)
    assert load_desired(path)["qbittorrent"]["save_path"] == "/downloads"


def test_missing_section(tmp_path):
    path = tmp_path / "stack.toml"
    path.write_text("[jellyfin_enhanced]\nenabled = false\n")
    with pytest.raises(ConfigError):
        load_desired(path)


def test_je_requires_pin_fields(tmp_path):
    path = tmp_path / "stack.toml"
    path.write_text(DESIRED.replace('sha256 = "aaaa"', 'sha256 = ""'))
    with pytest.raises(ConfigError):
        load_desired(path)


def test_load_env(env):
    loaded = load_env()
    assert loaded.admin_user == "u"
    assert loaded.qbit_webui_port == 19180
    assert loaded.watch_url == "http://watch.test:17205"
    assert loaded.admin_bind_addr == "127.0.0.1"
    assert loaded.services.radarr.root_url == "http://radarr:17201"
    assert loaded.services.flaresolverr.root_url == "http://flaresolverr:17207"
    assert not loaded.public_mode
    assert not loaded.admin_local_bypass


def test_load_env_missing(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ConfigError):
        load_env()


@pytest.mark.parametrize("key", ("NAH_RADARR_INTERNAL_PORT", "NAH_WATCH_URL"))
def test_load_env_requires_key(env, monkeypatch, key):
    monkeypatch.delenv(key)
    with pytest.raises(ConfigError):
        load_env()


def test_public_mode_rejects_weak_password(env, monkeypatch):
    monkeypatch.setenv("NAH_PUBLIC_MODE", "true")
    monkeypatch.setenv("NAH_ADMIN_PASSWORD", "change-this-password")
    with pytest.raises(ConfigError):
        load_env()
    monkeypatch.setenv("NAH_ADMIN_PASSWORD", "short")
    with pytest.raises(ConfigError):
        load_env()
    monkeypatch.setenv("NAH_ADMIN_PASSWORD", "12345678901")
    with pytest.raises(ConfigError):
        load_env()
    monkeypatch.setenv("NAH_ADMIN_PASSWORD", "123456789012")
    assert load_env().public_mode


def test_public_mode_allows_default_password_when_disabled(env, monkeypatch):
    monkeypatch.setenv("NAH_ADMIN_PASSWORD", "change-this-password")
    assert not load_env().public_mode


def test_local_bypass_requires_loopback_and_not_public(env, monkeypatch):
    monkeypatch.setenv("NAH_ADMIN_LOCAL_BYPASS", "true")
    assert load_env().admin_local_bypass
    monkeypatch.setenv("NAH_ADMIN_BIND_ADDR", "0.0.0.0")
    with pytest.raises(ConfigError):
        load_env()
    monkeypatch.setenv("NAH_ADMIN_BIND_ADDR", "127.0.0.1")
    monkeypatch.setenv("NAH_PUBLIC_MODE", "true")
    with pytest.raises(ConfigError):
        load_env()
