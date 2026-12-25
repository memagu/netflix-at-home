"""Seerr setup and wiring."""

from __future__ import annotations

import json

import requests

from ..config import CONFIG_DIR, Env, Service, read_api_key

REQUEST_PERMISSION = 32
AUTO_APPROVE_PERMISSION = 128


def desired_permissions(desired: dict) -> int:
    return REQUEST_PERMISSION | (AUTO_APPROVE_PERMISSION if desired["seerr"]["auto_approve"] else 0)


def api_key() -> str:
    return json.loads((CONFIG_DIR / "seerr" / "settings.json").read_text())["main"]["apiKey"]


def api_headers() -> dict[str, str]:
    return {"X-Api-Key": api_key()}


def expected_main_settings(desired: dict, env: Env) -> dict:
    locale = desired["locale"]
    seerr = desired["seerr"]
    return {
        "applicationTitle": seerr["application_title"],
        "applicationUrl": env.requests_url,
        "discoverRegion": locale["metadata_country"],
        "streamingRegion": locale["metadata_country"],
        "originalLanguage": locale["metadata_language"],
        "locale": locale["ui_language"].split("-")[0],
        "defaultPermissions": desired_permissions(desired),
    }


def _ensure_server(env: Env, headers: dict, kind: str, payload: dict) -> None:
    api_url = env.services.seerr.api_url
    servers = requests.get(f"{api_url}/settings/{kind}", headers=headers, timeout=15).json()
    current = next((s for s in servers if s["name"] == payload["name"]), None)
    if current is None:
        requests.post(
            f"{api_url}/settings/{kind}", headers=headers, json=payload, timeout=30
        ).raise_for_status()
    elif any(current.get(key) != value for key, value in payload.items()):
        body = {key: value for key, value in {**current, **payload}.items() if key != "id"}
        requests.put(
            f"{api_url}/settings/{kind}/{current['id']}",
            headers=headers,
            json=body,
            timeout=30,
        ).raise_for_status()


def _server_payload(service: Service, info: dict) -> dict:
    return {
        "name": service.name.capitalize(),
        "hostname": service.host,
        "port": service.port,
        "apiKey": info["key"],
        "useSsl": False,
        "baseUrl": "",
        "activeProfileId": info["profile_id"],
        "activeProfileName": info["profile_name"],
        "activeDirectory": info["root"],
        "tags": [],
        "is4k": False,
        "isDefault": True,
        "externalUrl": "",
        "syncEnabled": True,
        "preventSearch": False,
        "tagRequests": False,
        "overrideRule": [],
    }


def apply(desired: dict, env: Env, arr_info: dict) -> str:
    services = env.services
    api_url = services.seerr.api_url
    settings = json.loads((CONFIG_DIR / "seerr" / "settings.json").read_text())
    key = settings["main"]["apiKey"]
    headers = api_headers()
    public = requests.get(f"{api_url}/settings/public", timeout=15).json()

    if not public["initialized"] and not settings.get("jellyfin", {}).get("ip"):
        requests.post(
            f"{api_url}/auth/jellyfin",
            json={
                "username": env.admin_user,
                "password": env.admin_password,
                "hostname": services.jellyfin.host,
                "port": services.jellyfin.port,
                "urlBase": "",
                "useSsl": False,
                "serverType": 2,
            },
            timeout=30,
        ).raise_for_status()

    library_names = [library["name"] for library in desired["jellyfin"]["libraries"]]
    libraries = requests.get(
        f"{api_url}/settings/jellyfin/library", headers=headers, timeout=15
    ).json()
    if not all(
        any(library["name"] == name and library["enabled"] for library in libraries)
        for name in library_names
    ):
        libraries = requests.post(
            f"{api_url}/settings/jellyfin/library/sync", headers=headers, json={}, timeout=30
        ).json()
        for library in libraries:
            if library["name"] in library_names and not library["enabled"]:
                requests.put(
                    f"{api_url}/settings/jellyfin/library/{library['id']}",
                    headers=headers,
                    json={"enabled": True},
                    timeout=15,
                ).raise_for_status()

    main_settings = expected_main_settings(desired, env)
    current_main = requests.get(f"{api_url}/settings/main", headers=headers, timeout=15).json()
    if any(current_main.get(key) != value for key, value in main_settings.items()):
        requests.post(
            f"{api_url}/settings/main", headers=headers, json=main_settings, timeout=15
        ).raise_for_status()

    radarr = _server_payload(services.radarr, arr_info["radarr"])
    radarr["minimumAvailability"] = "released"
    _ensure_server(env, headers, "radarr", radarr)

    sonarr = _server_payload(services.sonarr, arr_info["sonarr"])
    sonarr.update(
        {
            "seriesType": "standard",
            "animeSeriesType": "standard",
            "enableSeasonFolders": True,
            "monitorNewItems": "all",
        }
    )
    _ensure_server(env, headers, "sonarr", sonarr)

    if not public["initialized"]:
        requests.post(
            f"{api_url}/settings/initialize", headers=headers, json={}, timeout=15
        ).raise_for_status()
    return key


def verify(desired: dict, env: Env) -> list[str]:
    api_url = env.services.seerr.api_url
    failures = []
    headers = api_headers()
    public = requests.get(f"{api_url}/settings/public", timeout=15).json()
    if not public["initialized"]:
        failures.append("seerr: not initialized")
    main_settings = requests.get(f"{api_url}/settings/main", headers=headers, timeout=15).json()
    for key, value in expected_main_settings(desired, env).items():
        if main_settings.get(key) != value:
            failures.append(f"seerr: main setting {key} differs from desired state")

    library_names = [library["name"] for library in desired["jellyfin"]["libraries"]]
    libraries = requests.get(
        f"{api_url}/settings/jellyfin/library", headers=headers, timeout=15
    ).json()
    for name in library_names:
        if not any(library["name"] == name and library["enabled"] for library in libraries):
            failures.append(f"seerr: Jellyfin library {name} not enabled")

    for service in env.services.arr:
        kind = service.name
        title = service.name.capitalize()
        servers = requests.get(f"{api_url}/settings/{kind}", headers=headers, timeout=15).json()
        server = next((s for s in servers if s["name"] == title), None)
        if server is None:
            failures.append(f"seerr: {title} server missing")
            continue
        desired_section = desired[service.name]
        checks = {
            "hostname": service.host,
            "port": service.port,
            "apiKey": read_api_key(service.name),
            "activeProfileName": desired_section["quality_profile"],
            "activeDirectory": desired_section["root_folder"],
            "syncEnabled": True,
        }
        for key, value in checks.items():
            if server.get(key) != value:
                failures.append(f"seerr: {title} {key} differs from desired state")
    return failures
