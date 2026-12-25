from provisioner.config import RADARR
from provisioner.services import servarr
from provisioner.services.arr import _ensure_download_client, download_client_config
from provisioner.services.jellyfin_enhanced import link_mappings
from provisioner.services.prowlarr import match_indexer_schema
from provisioner.services.qbittorrent import desired_preferences, preference_diff
from provisioner.services.seerr import _server_payload, desired_permissions
from provisioner.services.servarr import expected_web_auth

QBIT = {
    "save_path": "/downloads/",
    "temp_path": "/downloads/incomplete/",
    "temp_path_enabled": False,
    "seed_ratio": 1.2,
    "share_limit_action": "stop",
    "excluded_file_names": ["*.lnk"],
    "queueing_enabled": True,
    "upnp": False,
    "locale": "en",
}


def test_qbit_preferences_for_ratio_and_unlimited():
    prefs = desired_preferences(QBIT)
    assert prefs["max_ratio_enabled"] is True
    assert prefs["max_ratio"] == 1.2
    assert prefs["max_ratio_act"] == 0
    assert prefs["excluded_file_names"] == "*.lnk"

    unlimited = dict(QBIT, seed_ratio=-1)
    prefs = desired_preferences(unlimited)
    assert prefs["max_ratio_enabled"] is False
    current = {**prefs, "save_path": "/downloads", "temp_path": "/downloads/incomplete"}
    assert preference_diff(unlimited, current) == {}


def test_indexer_schema_matching_by_id_or_name():
    schemas = [
        {"name": "1337x", "definitionName": "1337x"},
        {"name": "Knaben", "definitionName": "Knaben"},
    ]
    assert match_indexer_schema(schemas, {"id": "1337x"})["name"] == "1337x"
    assert match_indexer_schema(schemas, {"name": "knaben"})["name"] == "Knaben"
    assert match_indexer_schema(schemas, {"id": "missing"}) is None


def test_seerr_permissions_follow_auto_approve():
    assert desired_permissions({"seerr": {"auto_approve": True}}) == 160
    assert desired_permissions({"seerr": {"auto_approve": False}}) == 32


def test_seerr_server_payload():
    info = {"key": "k", "profile_id": 7, "profile_name": "HD+", "root": "/movies"}
    payload = _server_payload(RADARR, info)
    assert payload["name"] == "Radarr"
    assert payload["hostname"] == "radarr"
    assert payload["port"] == 7878
    assert payload["apiKey"] == "k"
    assert payload["activeProfileName"] == "HD+"
    assert payload["syncEnabled"] is True
    assert payload["activeDirectory"] == "/movies"


def test_web_auth_expected_fields(make_env):
    assert expected_web_auth(make_env(), "radarr") == {
        "authenticationMethod": "forms",
        "authenticationRequired": "enabled",
        "allowedHosts": "",
    }
    assert expected_web_auth(make_env(admin_local_bypass=True), "radarr")["allowedHosts"] == (
        "radarr,localhost,127.0.0.1"
    )


def test_je_link_mappings(make_env):
    env = make_env(watch_url="https://watch.example/", admin_url_base="http://homelab")
    assert link_mappings(env)["Sonarr"] == "https://watch.example|http://homelab:8989"


def test_login_works_uses_login_cookie(monkeypatch):
    class Session:
        def __init__(self, home_status):
            self.home_status = home_status
            self.posted = None

        def post(self, url, data=None, **kwargs):
            self.posted = (url, data)
            return object()

        def get(self, url, **kwargs):
            class R:
                status_code = self.home_status

            return R()

    monkeypatch.setattr(servarr.requests, "Session", lambda: Session(200))
    assert servarr.login_works("http://radarr:7878", "u", "p")
    monkeypatch.setattr(servarr.requests, "Session", lambda: Session(302))
    assert not servarr.login_works("http://radarr:7878", "u", "p")


def test_download_client_password_rotation_updates_existing(monkeypatch, make_env):
    schema = {
        "implementation": "QBittorrent",
        "fields": [
            {"name": "host", "value": "old"},
            {"name": "password", "value": None, "privacy": "password"},
        ],
    }
    desired = {
        "download_client": {"category": "radarr", "remove_completed": True, "remove_failed": True}
    }
    wanted = download_client_config(
        desired, make_env(admin_password="new-password"), "radarr", schema
    )
    assert {f["name"]: f["value"] for f in wanted["fields"]}["password"] == "new-password"
    existing = {
        "id": 3,
        "name": "qBittorrent",
        "fields": [{"name": "password", "value": "********", "privacy": "password"}],
    }
    puts = []
    monkeypatch.setattr(
        "provisioner.services.arr.requests.get",
        lambda *args, **kwargs: type("R", (), {"json": lambda self: [existing]})(),
    )
    monkeypatch.setattr(
        "provisioner.services.arr.requests.put",
        lambda url, headers=None, json=None, **kwargs: (
            puts.append((url, json)) or type("R", (), {"raise_for_status": lambda self: None})()
        ),
    )
    _ensure_download_client("http://radarr:7878/api/v3", {}, wanted)
    assert puts and puts[0][1]["fields"][1]["value"] == "new-password"
