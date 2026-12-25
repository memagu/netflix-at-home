import configparser
import stat

from provisioner.seed.qbit_config import (
    credentials_match,
    hash_password,
    password_matches,
    seed_file,
)


def test_hash_roundtrip():
    stored = hash_password("secret")
    assert password_matches(stored, "secret")
    assert not password_matches(stored, "wrong")
    assert not password_matches("bogus", "secret")


def test_seed_new_file(tmp_path):
    path = tmp_path / "qBittorrent.conf"
    assert seed_file(path, "admin", "secret")
    assert credentials_match(path, "admin", "secret")
    config = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    config.optionxform = str
    config.read(path)
    assert config["LegalNotice"]["Accepted"] == "true"
    assert config["WebUI"]["Address"] == "*"
    assert config["Network"]["PortForwardingEnabled"] == "false"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_preserves_webui_settings_and_removes_legacy_keys(tmp_path):
    path = tmp_path / "qBittorrent.conf"
    path.write_text(
        "[Preferences]\nWebUI\\Username=old\nWebUI\\Password_PBKDF2=@ByteArray(x:y)\n"
        "Connection\\UPnP=true\n\n[WebUI]\nAddress=10.0.0.5\nCSRFProtection=false\n"
        'Username=old\nPassword_PBKDF2="@ByteArray(x:y)"\n'
    )
    assert seed_file(path, "admin", "secret")
    text = path.read_text()
    assert "WebUI\\Username" not in text
    assert "CSRFProtection=false" in text
    assert "Address=10.0.0.5" in text
    assert "Connection\\UPnP=true" in text
    assert credentials_match(path, "admin", "secret")
    assert not seed_file(path, "admin", "secret")

    assert seed_file(path, "admin", "new-secret")
    text = path.read_text()
    assert "CSRFProtection=false" in text
    assert credentials_match(path, "admin", "new-secret")
    assert not credentials_match(path, "admin", "secret")
