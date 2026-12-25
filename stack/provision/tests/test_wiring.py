from provision.jellyfin_enhanced import link_mappings
from provision.prowlarr import match_indexer_schema
from provision.qbittorrent import desired_preferences, preference_diff
from provision.seerr import _server_payload, desired_permissions
from provision.servarr import expected_web_auth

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
    payload = _server_payload("Radarr", "radarr", 7878, info)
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
