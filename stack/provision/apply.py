"""Idempotent API wiring for the running stack."""

from __future__ import annotations

import copy
import json
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
import yaml

from .config import Env

CONFIG = Path("/config")
JE_GUID = "f69e946a-4b3c-4e9a-8f0a-8d7c1b2c4d9b"


def _wait_for(url: str, ready=(200,), timeout: float = 150) -> None:
    deadline = time.monotonic() + timeout
    last = "no response"
    while time.monotonic() < deadline:
        try:
            response = requests.get(url, timeout=5)
            if response.status_code in ready:
                return
            last = f"HTTP {response.status_code}"
        except requests.RequestException as exc:
            last = str(exc)
        time.sleep(1)
    raise RuntimeError(f"timed out waiting for {url}: {last}")


def _api_key(app: str) -> str:
    return ET.parse(CONFIG / app / "config.xml").findtext("ApiKey")


def _headers(key: str) -> dict[str, str]:
    return {"X-Api-Key": key}


def _ensure_web_auth(base: str, headers: dict, env: Env, app: str) -> None:
    host = requests.get(f"{base}/config/host", headers=headers, timeout=15).json()
    required = "disabledForLocalAddresses" if env.admin_local_bypass else "enabled"
    allowed_hosts = f"{app},localhost,127.0.0.1" if env.admin_local_bypass else ""
    if host.get("authenticationMethod") == "none":
        host.update(
            {
                "authenticationMethod": "forms",
                "authenticationRequired": required,
                "allowedHosts": allowed_hosts,
                "username": env.admin_user,
                "password": env.admin_password,
                "passwordConfirmation": env.admin_password,
            }
        )
        requests.put(f"{base}/config/host", headers=headers, json=host, timeout=15).raise_for_status()
    elif (
        host.get("authenticationRequired") != required
        or host.get("allowedHosts") != allowed_hosts
    ):
        host.update({"authenticationRequired": required, "allowedHosts": allowed_hosts})
        requests.put(f"{base}/config/host", headers=headers, json=host, timeout=15).raise_for_status()


def apply_qbittorrent(desired: dict, env: Env) -> None:
    base = f"http://host.docker.internal:{env.qbit_webui_port}"
    session = requests.Session()
    session.headers.update({"Referer": f"{base}/", "Origin": base})
    session.post(
        f"{base}/api/v2/auth/login",
        data={"username": env.admin_user, "password": env.admin_password},
        timeout=15,
    ).raise_for_status()

    qbit = desired["qbittorrent"]
    actions = {"stop": 0, "remove": 1, "remove_with_content": 3}
    wanted = {
        "save_path": qbit["save_path"],
        "temp_path": qbit["temp_path"],
        "temp_path_enabled": qbit["temp_path_enabled"],
        "max_ratio_enabled": qbit["seed_ratio"] >= 0,
        "max_ratio": max(qbit["seed_ratio"], 0),
        "max_ratio_act": actions[qbit["share_limit_action"]],
        "max_seeding_time_enabled": False,
        "max_inactive_seeding_time_enabled": False,
        "excluded_file_names_enabled": bool(qbit["excluded_file_names"]),
        "excluded_file_names": "\n".join(qbit["excluded_file_names"]),
        "queueing_enabled": qbit["queueing_enabled"],
        "upnp": qbit["upnp"],
        "locale": qbit["locale"],
    }
    current = session.get(f"{base}/api/v2/app/preferences", timeout=15).json()

    def value(key: str, raw):
        if key in ("save_path", "temp_path") and isinstance(raw, str):
            return raw.rstrip("/")
        return raw

    diff = {k: v for k, v in wanted.items() if value(k, current.get(k)) != value(k, v)}
    if diff:
        session.post(
            f"{base}/api/v2/app/setPreferences", data={"json": json.dumps(diff)}, timeout=15
        ).raise_for_status()

    categories = session.get(f"{base}/api/v2/torrents/categories", timeout=15).json()
    for name in qbit["categories"]:
        if name not in categories:
            session.post(
                f"{base}/api/v2/torrents/createCategory",
                data={"category": name, "savePath": ""},
                timeout=15,
            ).raise_for_status()


def _apply_arr(desired: dict, env: Env, app: str, base: str) -> dict:
    key = _api_key(app)
    headers = _headers(key)
    _ensure_web_auth(base, headers, env, app)
    section = desired[app]
    root = section["root_folder"]

    roots = requests.get(f"{base}/rootfolder", headers=headers, timeout=15).json()
    if not any(r["path"].rstrip("/") == root.rstrip("/") for r in roots):
        requests.post(f"{base}/rootfolder", headers=headers, json={"path": root}, timeout=15).raise_for_status()

    schemas = requests.get(f"{base}/downloadclient/schema", headers=headers, timeout=15).json()
    schema = next(s for s in schemas if s["implementation"] == "QBittorrent")
    client = copy.deepcopy(schema)
    client.update(
        {
            "enable": True,
            "name": "qBittorrent",
            "priority": 1,
            "removeCompletedDownloads": section["download_client"]["remove_completed"],
            "removeFailedDownloads": section["download_client"]["remove_failed"],
        }
    )
    category_field = "movieCategory" if app == "radarr" else "tvCategory"
    field_values = {
        "host": "host.docker.internal",
        "port": env.qbit_webui_port,
        "useSsl": False,
        "username": env.admin_user,
        "password": env.admin_password,
        category_field: section["download_client"]["category"],
    }
    for field in client["fields"]:
        if field["name"] in field_values:
            field["value"] = field_values[field["name"]]

    existing = requests.get(f"{base}/downloadclient", headers=headers, timeout=15).json()
    current = next((c for c in existing if c["name"] == "qBittorrent"), None)
    if current is None:
        requests.post(f"{base}/downloadclient", headers=headers, json=client, timeout=15).raise_for_status()
    else:
        current_fields = {f["name"]: f.get("value") for f in current["fields"]}
        desired_fields = {f["name"]: f.get("value") for f in client["fields"]}
        if (
            current_fields != desired_fields
            or current["removeCompletedDownloads"] != client["removeCompletedDownloads"]
            or current["removeFailedDownloads"] != client["removeFailedDownloads"]
        ):
            client["id"] = current["id"]
            requests.put(
                f"{base}/downloadclient/{current['id']}", headers=headers, json=client, timeout=15
            ).raise_for_status()

    profiles = requests.get(f"{base}/qualityprofile", headers=headers, timeout=15).json()
    profile = _ensure_quality_profile(base, headers, profiles, section["quality_profile"])
    return {
        "key": key,
        "profile_id": profile["id"],
        "profile_name": profile["name"],
        "root": root,
    }


def _is_hd_or_uhd(name: str) -> bool:
    return "1080p" in name or "2160p" in name


def _ensure_quality_profile(base: str, headers: dict, profiles: list[dict], name: str) -> dict:
    existing = next((p for p in profiles if p["name"] == name), None)
    if existing:
        if existing.get("upgradeAllowed") is True:
            return existing
        existing["upgradeAllowed"] = True
        response = requests.put(
            f"{base}/qualityprofile/{existing['id']}", headers=headers, json=existing, timeout=15
        )
        response.raise_for_status()
        return response.json()
    profile = copy.deepcopy(next(p for p in profiles if p["name"] == "Ultra-HD"))
    profile.pop("id", None)
    profile["name"] = name
    profile["upgradeAllowed"] = True
    quality_ids = []
    for item in profile["items"]:
        if "quality" in item:
            quality = item["quality"]
            item["allowed"] = _is_hd_or_uhd(quality["name"])
            if item["allowed"]:
                quality_ids.append(quality["id"])
        else:
            for sub in item["items"]:
                sub["allowed"] = _is_hd_or_uhd(sub["quality"]["name"])
                if sub["allowed"]:
                    quality_ids.append(sub["quality"]["id"])
            item["allowed"] = any(sub["allowed"] for sub in item["items"])
    profile["cutoff"] = max(quality_ids)
    response = requests.post(f"{base}/qualityprofile", headers=headers, json=profile, timeout=15)
    response.raise_for_status()
    return response.json()


def apply_arr(desired: dict, env: Env) -> dict:
    radarr = _apply_arr(desired, env, "radarr", "http://radarr:7878/api/v3")
    sonarr = _apply_arr(desired, env, "sonarr", "http://sonarr:8989/api/v3")
    return {"radarr": radarr, "sonarr": sonarr}


def apply_prowlarr(desired: dict, arr_info: dict, env: Env) -> None:
    key = _api_key("prowlarr")
    headers = _headers(key)
    base = "http://prowlarr:9696/api/v1"
    _ensure_web_auth(base, headers, env, "prowlarr")

    solver_tag = None
    solver = desired["solver"]
    if solver["enabled"]:
        tags = requests.get(f"{base}/tag", headers=headers, timeout=15).json()
        tag = next((t for t in tags if t["label"] == solver["tag"]), None)
        if tag is None:
            tag = requests.post(
                f"{base}/tag", headers=headers, json={"label": solver["tag"]}, timeout=15
            ).json()
        solver_tag = tag["id"]

        proxies = requests.get(f"{base}/indexerproxy", headers=headers, timeout=15).json()
        if not any(p["implementation"] == "FlareSolverr" for p in proxies):
            schemas = requests.get(f"{base}/indexerproxy/schema", headers=headers, timeout=15).json()
            proxy = copy.deepcopy(next(s for s in schemas if s["implementation"] == "FlareSolverr"))
            proxy["name"] = "FlareSolverr"
            proxy["tags"] = [solver_tag]
            for field in proxy["fields"]:
                if field["name"] == "host":
                    field["value"] = "http://flaresolverr:8191/"
                if field["name"] == "requestTimeout":
                    field["value"] = solver["request_timeout"]
            requests.post(f"{base}/indexerproxy", headers=headers, json=proxy, timeout=15).raise_for_status()

    applications = requests.get(f"{base}/applications", headers=headers, timeout=15).json()
    app_schemas = requests.get(f"{base}/applications/schema", headers=headers, timeout=15).json()
    for name, url in (("Radarr", "http://radarr:7878"), ("Sonarr", "http://sonarr:8989")):
        if any(a["name"] == name for a in applications):
            continue
        app = copy.deepcopy(next(s for s in app_schemas if s["implementation"] == name))
        app.update({"name": name, "implementation": name, "syncLevel": 2})
        values = {
            "prowlarrUrl": "http://prowlarr:9696",
            "baseUrl": url,
            "apiKey": arr_info[name.lower()]["key"],
        }
        for field in app["fields"]:
            if field["name"] in values:
                field["value"] = values[field["name"]]
        requests.post(f"{base}/applications", headers=headers, json=app, timeout=15).raise_for_status()

    profiles = requests.get(f"{base}/appprofile", headers=headers, timeout=15).json()
    profile_id = profiles[0]["id"]
    schemas = requests.get(f"{base}/indexer/schema", headers=headers, timeout=15).json()
    existing = {i["name"] for i in requests.get(f"{base}/indexer", headers=headers, timeout=15).json()}
    entries = sorted(desired["prowlarr"]["indexers"], key=lambda e: bool(e.get("solver")))
    for entry in entries:
        schema = next(
            (
                s
                for s in schemas
                if (
                    entry.get("id")
                    and s.get("definitionName", "").lower() == entry["id"].lower()
                )
                or (
                    entry.get("name")
                    and s.get("name", "").lower() == entry["name"].lower()
                )
            ),
            None,
        )
        if schema is None or schema["name"] in existing:
            continue
        indexer = copy.deepcopy(schema)
        indexer.update(
            {
                "enable": True,
                "appProfileId": profile_id,
                "priority": schema.get("priority", 25),
                "tags": [solver_tag] if entry.get("solver") and solver_tag else [],
            }
        )
        try:
            requests.post(f"{base}/indexer", headers=headers, json=indexer, timeout=180).raise_for_status()
            existing.add(indexer["name"])
        except requests.RequestException as exc:
            created = {
                i["name"]
                for i in requests.get(f"{base}/indexer", headers=headers, timeout=15).json()
            }
            if indexer["name"] in created:
                existing.add(indexer["name"])
            else:
                print(f"warning: indexer {schema['name']} not added: {exc}")

    requests.post(
        f"{base}/command",
        headers=headers,
        json={"name": "ApplicationIndexerSync"},
        timeout=15,
    ).raise_for_status()


def apply_jellyfin(desired: dict, env: Env) -> dict:
    base = "http://jellyfin:8096"
    session = requests.Session()
    public = session.get(f"{base}/System/Info/Public", timeout=15).json()
    locale = desired["locale"]
    jellyfin = desired["jellyfin"]
    auth_headers = {
        "Authorization": 'MediaBrowser Client="netflix-at-home-provisioner", Device="provisioner", DeviceId="provisioner", Version="1.0"'
    }
    if not public["StartupWizardCompleted"]:
        session.post(
            f"{base}/Startup/Configuration",
            json={
                "ServerName": jellyfin["server_name"],
                "UICulture": locale["ui_language"],
                "MetadataCountryCode": locale["metadata_country"],
                "PreferredMetadataLanguage": locale["metadata_language"],
            },
            timeout=15,
        ).raise_for_status()
        existing_admin = session.post(
            f"{base}/Users/AuthenticateByName",
            headers=auth_headers,
            json={"Username": env.admin_user, "Pw": env.admin_password},
            timeout=15,
        )
        if existing_admin.status_code != 200:
            session.get(f"{base}/Startup/User", timeout=15)
            user = session.post(
                f"{base}/Startup/User",
                json={"Name": env.admin_user, "Password": env.admin_password},
                timeout=15,
            )
            if user.status_code in (400, 403):
                raise RuntimeError(
                    "Jellyfin setup wizard already has a different admin account; "
                    "reset config/jellyfin or set NAH_ADMIN_USER/NAH_ADMIN_PASSWORD to that account"
                )
            user.raise_for_status()
        session.post(
            f"{base}/Startup/RemoteAccess",
            json={
                "EnableRemoteAccess": jellyfin["remote_access"],
                "EnableAutomaticPortMapping": jellyfin["auto_port_mapping"],
            },
            timeout=15,
        ).raise_for_status()
        session.post(f"{base}/Startup/Complete", timeout=15).raise_for_status()

    auth = session.post(
        f"{base}/Users/AuthenticateByName",
        headers=auth_headers,
        json={"Username": env.admin_user, "Pw": env.admin_password},
        timeout=15,
    )
    if auth.status_code != 200:
        raise RuntimeError(
            f"Jellyfin admin login failed (HTTP {auth.status_code}); check NAH_ADMIN_USER/NAH_ADMIN_PASSWORD"
        )
    token = auth.json()["AccessToken"]
    headers = {"Authorization": f'MediaBrowser Token="{token}"'}

    libraries = session.get(f"{base}/Library/VirtualFolders", headers=headers, timeout=15).json()
    names = {library["Name"] for library in libraries}
    for library in jellyfin["libraries"]:
        if library["name"] in names:
            continue
        session.post(
            f"{base}/Library/VirtualFolders",
            params={
                "name": library["name"],
                "collectionType": library["collection_type"],
                "refreshLibrary": "false",
            },
            headers=headers,
            json={
                "LibraryOptions": {
                    "PathInfos": [{"Path": library["path"]}],
                    "PreferredMetadataLanguage": locale["metadata_language"],
                    "MetadataCountryCode": locale["metadata_country"],
                }
            },
            timeout=15,
        ).raise_for_status()
    return {"base": base, "headers": headers}


def apply_seerr(desired: dict, env: Env, arr_info: dict) -> str:
    settings = json.loads((CONFIG / "seerr" / "settings.json").read_text())
    key = settings["main"]["apiKey"]
    headers = _headers(key)
    base = "http://seerr:5055/api/v1"
    public = requests.get(f"{base}/settings/public", timeout=15).json()

    if not public["initialized"]:
        requests.post(
            f"{base}/auth/jellyfin",
            json={
                "username": env.admin_user,
                "password": env.admin_password,
                "hostname": "jellyfin",
                "port": 8096,
                "urlBase": "",
                "useSsl": False,
                "serverType": 2,
            },
            timeout=30,
        ).raise_for_status()

    library_names = {library["name"] for library in desired["jellyfin"]["libraries"]}
    libraries = requests.get(f"{base}/settings/jellyfin/library", headers=headers, timeout=15).json()
    if not all(
        any(library["name"] == name and library["enabled"] for library in libraries)
        for name in library_names
    ):
        libraries = requests.post(
            f"{base}/settings/jellyfin/library/sync", headers=headers, json={}, timeout=30
        ).json()
        for library in libraries:
            if library["name"] in library_names and not library["enabled"]:
                requests.put(
                    f"{base}/settings/jellyfin/library/{library['id']}",
                    headers=headers,
                    json={"enabled": True},
                    timeout=15,
                ).raise_for_status()

    locale = desired["locale"]
    seerr = desired["seerr"]
    main_settings = {
        "applicationTitle": seerr["application_title"],
        "applicationUrl": env.requests_url,
        "discoverRegion": locale["metadata_country"],
        "streamingRegion": locale["metadata_country"],
        "originalLanguage": locale["metadata_language"],
        "locale": locale["ui_language"].split("-")[0],
        "defaultPermissions": 32 | (128 if seerr["auto_approve"] else 0),
    }
    current_main = requests.get(f"{base}/settings/main", headers=headers, timeout=15).json()
    if any(current_main.get(k) != v for k, v in main_settings.items()):
        requests.post(f"{base}/settings/main", headers=headers, json=main_settings, timeout=15).raise_for_status()

    radarr_payload = {
        "name": "Radarr",
        "hostname": "radarr",
        "port": 7878,
        "apiKey": arr_info["radarr"]["key"],
        "useSsl": False,
        "baseUrl": "",
        "activeProfileId": arr_info["radarr"]["profile_id"],
        "activeProfileName": arr_info["radarr"]["profile_name"],
        "activeDirectory": arr_info["radarr"]["root"],
        "tags": [],
        "is4k": False,
        "isDefault": True,
        "externalUrl": "",
        "syncEnabled": True,
        "preventSearch": False,
        "tagRequests": False,
        "overrideRule": [],
        "minimumAvailability": "released",
    }
    _ensure_seerr_server(base, headers, "radarr", radarr_payload)

    sonarr_payload = {
        "name": "Sonarr",
        "hostname": "sonarr",
        "port": 8989,
        "apiKey": arr_info["sonarr"]["key"],
        "useSsl": False,
        "baseUrl": "",
        "activeProfileId": arr_info["sonarr"]["profile_id"],
        "activeProfileName": arr_info["sonarr"]["profile_name"],
        "activeDirectory": arr_info["sonarr"]["root"],
        "tags": [],
        "is4k": False,
        "isDefault": True,
        "externalUrl": "",
        "syncEnabled": True,
        "preventSearch": False,
        "tagRequests": False,
        "overrideRule": [],
        "seriesType": "standard",
        "animeSeriesType": "standard",
        "enableSeasonFolders": True,
        "monitorNewItems": "all",
    }
    _ensure_seerr_server(base, headers, "sonarr", sonarr_payload)

    if not public["initialized"]:
        requests.post(f"{base}/settings/initialize", headers=headers, json={}, timeout=15).raise_for_status()
    return key


def _ensure_seerr_server(base: str, headers: dict, kind: str, payload: dict) -> None:
    servers = requests.get(f"{base}/settings/{kind}", headers=headers, timeout=15).json()
    current = next((s for s in servers if s["name"] == payload["name"]), None)
    if current is None:
        requests.post(f"{base}/settings/{kind}", headers=headers, json=payload, timeout=30).raise_for_status()
    elif any(current.get(key) != value for key, value in payload.items()):
        body = {key: value for key, value in {**current, **payload}.items() if key != "id"}
        requests.put(
            f"{base}/settings/{kind}/{current['id']}",
            headers=headers,
            json=body,
            timeout=30,
        ).raise_for_status()


def apply_bazarr(desired: dict, arr_info: dict) -> None:
    config = yaml.safe_load((CONFIG / "bazarr" / "config" / "config.yaml").read_text())
    key = config["auth"]["apikey"]
    headers = {"X-API-Key": key}
    base = "http://bazarr:6767/api"

    settings = requests.get(f"{base}/system/settings", headers=headers, timeout=15).json()
    form: dict = {}
    if (
        not settings["general"]["use_sonarr"]
        or settings["sonarr"]["ip"] != "sonarr"
        or settings["sonarr"]["apikey"] != arr_info["sonarr"]["key"]
    ):
        form.update(
            {
                "settings-general-use_sonarr": "true",
                "settings-sonarr-ip": "sonarr",
                "settings-sonarr-port": "8989",
                "settings-sonarr-ssl": "false",
                "settings-sonarr-base_url": "",
                "settings-sonarr-apikey": arr_info["sonarr"]["key"],
            }
        )
    if (
        not settings["general"]["use_radarr"]
        or settings["radarr"]["ip"] != "radarr"
        or settings["radarr"]["apikey"] != arr_info["radarr"]["key"]
    ):
        form.update(
            {
                "settings-general-use_radarr": "true",
                "settings-radarr-ip": "radarr",
                "settings-radarr-port": "7878",
                "settings-radarr-ssl": "false",
                "settings-radarr-base_url": "",
                "settings-radarr-apikey": arr_info["radarr"]["key"],
            }
        )

    languages = desired["locale"]["subtitle_languages"]
    enabled_languages = {
        item["code2"]
        for item in requests.get(f"{base}/system/languages", headers=headers, timeout=15).json()
        if item["enabled"]
    }
    if enabled_languages != set(languages):
        form["languages-enabled"] = languages

    profiles = requests.get(f"{base}/system/languages/profiles", headers=headers, timeout=15).json()
    profile_name = " and ".join(code.upper() for code in languages)
    profile = next((p for p in profiles if p["name"] == profile_name), None)
    if profile is None:
        profile_id = max([p["profileId"] for p in profiles] + [0]) + 1
        profile = {
            "profileId": profile_id,
            "name": profile_name,
            "cutoff": None,
            "originalFormat": None,
            "tag": None,
            "items": [
                {
                    "id": index,
                    "language": code,
                    "audio_exclude": "False",
                    "hi": "False",
                    "forced": "False",
                }
                for index, code in enumerate(languages, 1)
            ],
            "mustContain": [],
            "mustNotContain": [],
        }
        form["languages-profiles"] = json.dumps([*profiles, profile])
    elif (
        settings["general"]["serie_default_profile"] != profile["profileId"]
        or settings["general"]["movie_default_profile"] != profile["profileId"]
    ):
        form.update(
            {
                "settings-general-serie_default_profile": str(profile["profileId"]),
                "settings-general-movie_default_profile": str(profile["profileId"]),
            }
        )
    if form:
        requests.post(f"{base}/system/settings", headers=headers, data=form, timeout=15).raise_for_status()


def apply_jellyfin_enhanced(desired: dict, env: Env, jellyfin_info: dict, arr_info: dict, seerr_key: str) -> None:
    je = desired["jellyfin_enhanced"]
    if not je["enabled"]:
        return
    url = f"{jellyfin_info['base']}/Plugins/{JE_GUID}/Configuration"
    current = requests.get(url, headers=jellyfin_info["headers"], timeout=15).json()
    seerr = desired["seerr"]
    watch = env.watch_url.rstrip("/")
    admin_base = env.admin_url_base.rstrip("/")
    sonarr_link = f"{admin_base}:{env.sonarr_port}"
    radarr_link = f"{admin_base}:{env.radarr_port}"
    bazarr_link = f"{admin_base}:{env.bazarr_port}"
    config = {
        "JellyseerrEnabled": je["seerr_integration"],
        "JellyseerrUrls": "http://seerr:5055",
        "JellyseerrApiKey": seerr_key,
        "JellyseerrUrlMappings": f"{env.watch_url.rstrip('/')}|{env.requests_url.rstrip('/')}",
        "JellyseerrShowSearchResults": je["show_search_results"],
        "JellyseerrAutoImportUsers": je["auto_import_users"],
        "JellyseerrShowAdvanced": seerr["show_advanced_requests"],
        "JellyseerrEnable4KRequests": seerr["allow_4k"],
        "JellyseerrEnable4KTvRequests": seerr["allow_4k"],
        "DownloadsPageEnabled": je["requests_page"],
        "DownloadsUseNativeTab": True,
        "ShowDownloadsInRequests": je["downloads_in_requests"],
        "ArrLinksEnabled": True,
        "SonarrUrl": "http://sonarr:8989",
        "RadarrUrl": "http://radarr:7878",
        "BazarrUrl": "http://bazarr:6767",
        "SonarrUrlMappings": f"{watch}|{sonarr_link}",
        "RadarrUrlMappings": f"{watch}|{radarr_link}",
        "BazarrUrlMappings": f"{watch}|{bazarr_link}",
        "SonarrApiKey": arr_info["sonarr"]["key"],
        "RadarrApiKey": arr_info["radarr"]["key"],
        "SonarrInstances": json.dumps(
            [
                {
                    "Name": "Sonarr",
                    "Url": "http://sonarr:8989",
                    "ApiKey": arr_info["sonarr"]["key"],
                    "UrlMappings": f"{watch}|{sonarr_link}",
                    "PathMappings": "",
                    "Enabled": True,
                }
            ]
        ),
        "RadarrInstances": json.dumps(
            [
                {
                    "Name": "Radarr",
                    "Url": "http://radarr:7878",
                    "ApiKey": arr_info["radarr"]["key"],
                    "UrlMappings": f"{watch}|{radarr_link}",
                    "PathMappings": "",
                    "Enabled": True,
                }
            ]
        ),
        "ElsewhereEnabled": False,
        "AutoPauseEnabled": False,
        "RandomButtonEnabled": False,
        "PauseScreenEnabled": False,
        "BookmarksEnabled": False,
    }
    if any(current.get(k) != v for k, v in config.items()):
        current.update(config)
        requests.post(url, headers=jellyfin_info["headers"], json=current, timeout=15).raise_for_status()


def apply(desired: dict, env: Env) -> None:
    # Jellyfin setup runs first, as soon as the server is ready, to avoid racing
    # with someone opening the web setup wizard.
    _wait_for("http://jellyfin:8096/System/Info", ready=(200, 401))
    jellyfin_info = apply_jellyfin(desired, env)
    print("applied Jellyfin")

    _wait_for(f"http://host.docker.internal:{env.qbit_webui_port}/")
    apply_qbittorrent(desired, env)
    print("applied qBittorrent")

    _wait_for("http://radarr:7878/ping")
    _wait_for("http://sonarr:8989/ping")
    arr_info = apply_arr(desired, env)
    print("applied Radarr/Sonarr")

    _wait_for("http://seerr:5055/api/v1/settings/public")
    seerr_key = apply_seerr(desired, env, arr_info)
    print("applied Seerr")

    apply_jellyfin_enhanced(desired, env, jellyfin_info, arr_info, seerr_key)
    print("applied Jellyfin Enhanced")

    _wait_for("http://bazarr:6767/api/system/ping")
    apply_bazarr(desired, arr_info)
    print("applied Bazarr")

    _wait_for("http://prowlarr:9696/ping")
    apply_prowlarr(desired, arr_info, env)
    print("applied Prowlarr")
