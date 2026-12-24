from provision.qbit_config import (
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
    text = path.read_text()
    assert "[LegalNotice]\nAccepted=true" in text
    assert "[WebUI]\nAddress=*" in text


def test_idempotent_and_updates_password_keeping_settings(tmp_path):
    path = tmp_path / "qBittorrent.conf"
    path.write_text("[BitTorrent]\nSession\\Port=6881\n")
    assert seed_file(path, "admin", "secret")
    assert not seed_file(path, "admin", "secret")
    assert "Session\\Port=6881" in path.read_text()

    assert seed_file(path, "admin", "new-secret")
    assert credentials_match(path, "admin", "new-secret")
    assert not credentials_match(path, "admin", "secret")
    assert "Session\\Port=6881" in path.read_text()
