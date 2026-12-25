import json

import pytest
import requests
from provisioner import apply as provision_apply
from provisioner.services import bazarr, jellyfin, prowlarr, seerr, servarr


class Response:
    def __init__(self, data=None, status=200):
        self.status_code = status
        self._data = data
        self.text = json.dumps(data or {})

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(self.text)


def test_bazarr_first_run_configures_defaults_auth_and_connections(monkeypatch, tmp_path, make_env):
    (tmp_path / "bazarr" / "config").mkdir(parents=True)
    (tmp_path / "bazarr" / "config" / "config.yaml").write_text("auth:\n  apikey: key\n")
    monkeypatch.setattr(bazarr, "CONFIG_DIR", tmp_path)
    settings = {
        "general": {
            "use_sonarr": False,
            "use_radarr": False,
            "serie_default_profile": 1,
            "movie_default_profile": 1,
            "serie_default_enabled": False,
            "movie_default_enabled": False,
        },
        "sonarr": {"ip": "127.0.0.1", "port": 1111, "apikey": ""},
        "radarr": {"ip": "127.0.0.1", "port": 2222, "apikey": ""},
        "auth": {"type": None, "username": ""},
    }
    posted = {}

    def fake_get(url, **kwargs):
        if url.endswith("/system/settings"):
            return Response(settings)
        if url.endswith("/system/languages"):
            return Response([{"code2": "en", "enabled": False}, {"code2": "sv", "enabled": False}])
        if url.endswith("/system/languages/profiles"):
            return Response([])
        raise AssertionError(url)

    def fake_post(url, data=None, **kwargs):
        if url.endswith("/system/account"):
            return Response(status=500)
        posted.update(data)
        return Response(status=204)

    monkeypatch.setattr(bazarr.requests, "get", fake_get)
    monkeypatch.setattr(bazarr.requests, "post", fake_post)
    desired = {"locale": {"subtitle_languages": ["en", "sv"]}}
    arr_info = {"sonarr": {"key": "sk"}, "radarr": {"key": "rk"}}

    bazarr.apply(desired, make_env(), arr_info)

    assert posted["settings-auth-type"] == "form"
    assert posted["settings-auth-username"] == "admin"
    assert posted["settings-auth-password"] == "secret"
    assert posted["settings-general-serie_default_profile"] == "1"
    assert posted["settings-general-movie_default_profile"] == "1"
    assert posted["settings-general-serie_default_enabled"] == "true"
    assert posted["settings-general-movie_default_enabled"] == "true"
    assert posted["settings-general-use_sonarr"] == "true"
    assert posted["settings-general-use_radarr"] == "true"
    assert posted["settings-sonarr-ip"] == "sonarr"
    assert posted["settings-sonarr-port"] == "17202"
    assert posted["settings-sonarr-apikey"] == "sk"
    assert posted["settings-sonarr-ssl"] == "false"
    assert posted["settings-radarr-ip"] == "radarr"
    assert posted["settings-radarr-port"] == "17201"
    assert posted["settings-radarr-apikey"] == "rk"
    profiles = json.loads(posted["languages-profiles"])
    assert len(profiles) == 1
    assert profiles[0]["name"] == "EN and SV"
    assert [item["language"] for item in profiles[0]["items"]] == ["en", "sv"]
    assert posted["languages-enabled"] == ["en", "sv"]


def test_seerr_recovers_after_partial_setup_without_re_auth(monkeypatch, tmp_path, make_env):
    seerr_dir = tmp_path / "seerr"
    seerr_dir.mkdir()
    (seerr_dir / "settings.json").write_text(
        json.dumps({"main": {"apiKey": "key"}, "jellyfin": {"ip": "jellyfin"}})
    )
    monkeypatch.setattr(seerr, "CONFIG_DIR", tmp_path)
    posts = []
    libraries = [
        {"id": "m", "name": "Movies", "enabled": False},
        {"id": "s", "name": "Shows", "enabled": False},
    ]

    def fake_get(url, **kwargs):
        if url.endswith("/settings/public"):
            return Response({"initialized": False})
        if url.endswith("/settings/jellyfin/library"):
            return Response([])
        if url.endswith("/settings/main"):
            return Response({})
        if url.endswith(("/settings/radarr", "/settings/sonarr")):
            return Response([])
        raise AssertionError(url)

    def fake_post(url, json=None, **kwargs):
        posts.append((url, json))
        if url.endswith("/settings/jellyfin/library/sync"):
            return Response(libraries)
        return Response({})

    puts = []

    def fake_put(url, **kwargs):
        puts.append(url)
        return Response({})

    monkeypatch.setattr(seerr.requests, "get", fake_get)
    monkeypatch.setattr(seerr.requests, "post", fake_post)
    monkeypatch.setattr(seerr.requests, "put", fake_put)
    desired = {
        "jellyfin": {"libraries": [{"name": "Movies"}, {"name": "Shows"}]},
        "locale": {
            "ui_language": "en-US",
            "metadata_language": "en",
            "metadata_country": "SE",
        },
        "seerr": {
            "application_title": "Netflix at Home",
            "auto_approve": True,
            "allow_4k": False,
            "show_advanced_requests": False,
        },
    }
    arr_info = {
        "radarr": {"key": "rk", "profile_id": 7, "profile_name": "HD+", "root": "/movies"},
        "sonarr": {"key": "sk", "profile_id": 7, "profile_name": "HD+", "root": "/shows"},
    }
    seerr.apply(desired, make_env(), arr_info)
    urls = [url for url, _ in posts]
    assert not any(url.endswith("/auth/jellyfin") for url in urls)
    assert any(url.endswith("/settings/initialize") for url in urls)
    assert any(url.endswith("/settings/jellyfin/library/sync") for url in urls)
    assert any("/settings/jellyfin/library/" in url for url in puts)
    main = next(body for url, body in posts if url.endswith("/settings/main"))
    assert main["defaultPermissions"] == 160
    radarr = next(body for url, body in posts if url.endswith("/settings/radarr"))
    assert (radarr["hostname"], radarr["port"], radarr["apiKey"]) == ("radarr", 17201, "rk")
    assert radarr["activeProfileName"] == "HD+"
    sonarr = next(body for url, body in posts if url.endswith("/settings/sonarr"))
    assert (sonarr["hostname"], sonarr["port"], sonarr["apiKey"]) == ("sonarr", 17202, "sk")
    assert sonarr["activeDirectory"] == "/shows"


def test_prowlarr_indexer_timeout_treats_server_created_entry_as_success(
    monkeypatch, capsys, make_env
):
    indexer_calls = []

    def fake_get(url, **kwargs):
        if url.endswith("/appprofile"):
            return Response([{"id": 1}])
        if url.endswith("/indexer/schema"):
            return Response([{"name": "1337x", "definitionName": "1337x", "priority": 25}])
        if url.endswith("/indexer"):
            indexer_calls.append(url)
            return Response([] if len(indexer_calls) == 1 else [{"name": "1337x", "tags": [1]}])
        raise AssertionError(url)

    def fake_post(url, **kwargs):
        raise requests.Timeout("slow")

    monkeypatch.setattr(prowlarr.requests, "get", fake_get)
    monkeypatch.setattr(prowlarr.requests, "post", fake_post)
    desired = {"prowlarr": {"indexers": [{"id": "1337x", "solver": True}]}}
    prowlarr._ensure_indexers(desired, make_env(), {}, 1)
    assert "warning" not in capsys.readouterr().out


def test_servarr_reconciles_credentials_when_login_fails(monkeypatch, make_env):
    host = {
        "authenticationMethod": "forms",
        "authenticationRequired": "enabled",
        "allowedHosts": "",
    }
    puts = []
    monkeypatch.setattr(servarr, "api_headers", lambda app: {})
    monkeypatch.setattr(servarr, "login_works", lambda *args: False)
    monkeypatch.setattr(servarr.requests, "get", lambda *args, **kwargs: Response(host))
    monkeypatch.setattr(
        servarr.requests,
        "put",
        lambda url, headers=None, json=None, **kwargs: puts.append(json) or Response({}),
    )
    env = make_env(admin_local_bypass=True)
    servarr.ensure_web_auth(
        env.services.radarr.api_url,
        env.services.radarr.root_url,
        "radarr",
        env,
    )
    assert len(puts) == 1
    assert puts[0]["username"] == "admin"
    assert puts[0]["password"] == "secret"
    assert puts[0]["authenticationRequired"] == "disabledForLocalAddresses"
    assert puts[0]["allowedHosts"] == "radarr,localhost,127.0.0.1"


def test_jellyfin_wizard_reports_existing_different_admin(make_env):
    class Session:
        def post(self, url, **kwargs):
            if url.endswith("/Users/AuthenticateByName"):
                return Response(status=401)
            if url.endswith("/Startup/User"):
                return Response(status=403)
            return Response(status=204)

        def get(self, url, **kwargs):
            return Response({})

    desired = {
        "locale": {
            "ui_language": "en-US",
            "metadata_language": "en",
            "metadata_country": "SE",
        },
        "jellyfin": {
            "server_name": "netflix-at-home",
            "remote_access": True,
            "auto_port_mapping": False,
        },
    }
    with pytest.raises(RuntimeError, match="reset config/jellyfin"):
        jellyfin._setup_wizard(Session(), desired, make_env())


def test_prowlarr_verify_reports_missing_indexer(monkeypatch, make_env):
    from provisioner.services.prowlarr import _application_payload

    monkeypatch.setattr(prowlarr, "web_auth_problems", lambda *args: [])
    monkeypatch.setattr(prowlarr, "api_headers", lambda app: {})
    monkeypatch.setattr(prowlarr, "read_api_key", lambda app: "k")
    env = make_env()
    schemas = [{"implementation": s.name.capitalize(), "fields": []} for s in env.services.arr]
    apps = [
        _application_payload(
            env,
            service,
            next(s for s in schemas if s["implementation"] == service.name.capitalize()),
            {service.name: {"key": "k"}},
            "fullSync",
        )
        for service in env.services.arr
    ]

    def fake_get(url, **kwargs):
        if url.endswith("/applications/schema"):
            return Response(schemas)
        if url.endswith("/applications"):
            return Response(apps)
        if url.endswith("/indexer/schema"):
            return Response([{"name": "1337x", "definitionName": "1337x"}])
        if url.endswith("/indexer"):
            return Response([])
        raise AssertionError(url)

    monkeypatch.setattr(prowlarr.requests, "get", fake_get)
    desired = {
        "prowlarr": {"sync_level": "fullSync", "indexers": [{"id": "1337x"}]},
        "solver": {"enabled": False},
    }
    warnings = prowlarr.indexer_warnings(desired, env)
    assert any("indexer 1337x missing" in warning for warning in warnings)


def test_create_indexer_warns_after_retry(monkeypatch, capsys, make_env):
    monkeypatch.setattr(
        prowlarr.requests,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(requests.Timeout("slow")),
    )
    monkeypatch.setattr(prowlarr.requests, "get", lambda *args, **kwargs: Response([]))
    monkeypatch.setattr(prowlarr.time, "sleep", lambda _: None)
    assert not prowlarr._create_indexer(
        make_env(), {"name": "Slow", "definitionName": "slow"}, 1, [], {}
    )
    assert "warning: indexer Slow not added" in capsys.readouterr().out


def test_wait_for_retries_until_json_is_ready(monkeypatch):
    class Empty(Response):
        def json(self):
            raise ValueError("empty body")

    responses = iter([Empty(), Response({"ok": True})])
    monkeypatch.setattr(provision_apply.requests, "get", lambda *a, **k: next(responses))
    monkeypatch.setattr(provision_apply.time, "sleep", lambda _: None)

    provision_apply.wait_for(
        "http://jellyfin/System/Info/Public", validate=lambda r: r.json()["ok"]
    )
