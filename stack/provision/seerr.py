"""Seerr setup and wiring."""

from __future__ import annotations

import json

import requests

from .config import CONFIG_DIR, Env


def desired_permissions(desired: dict) -> int:
    return 32 | (128 if desired["seerr"]["auto_approve"] else 0)


def _ensure_server(base: str, headers: dict, kind: str, payload: dict) -> None:
    servers = requests.get(f"{base}/settings/{kind}", headers=headers, timeout=15).json()
    current = next((s for s in servers if s["name"] == payload["name"]), None)
    if current is None:
        requests.post(
            f"{base}/settings/{kind}", headers=headers, json=payload, timeout=30
        ).raise_for_status()
    elif any(current.get(key) != value for key, value in payload.items()):
        body = {key: value for key, value in {**current, **payload}.items() if key != "id"}
        requests.put(
            f"{base}/settings/{kind}/{current['id']}", headers=headers, json=body, timeout=30
        ).raise_for_status()


def _server_payload(name: str, hostname: str, port: int, info: dict) -> dict:
    return {
        "name": name,
        "hostname": hostname,
        "port": port,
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


def apply_seerr(desired: dict, env: Env, arr_info: dict) -> str:
    settings = json.loads((CONFIG_DIR / "seerr" / "settings.json").read_text())
    key = settings["main"]["apiKey"]
    headers = {"X-Api-Key": key}
    base = "http://seerr:5055/api/v1"
    public = requests.get(f"{base}/settings/public", timeout=15).json()

    if not public["initialized"] and not settings.get("jellyfin", {}).get("ip"):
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

    library_names = [library["name"] for library in desired["jellyfin"]["libraries"]]
    libraries = requests.get(
        f"{base}/settings/jellyfin/library", headers=headers, timeout=15
    ).json()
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
        "defaultPermissions": desired_permissions(desired),
    }
    current_main = requests.get(f"{base}/settings/main", headers=headers, timeout=15).json()
    if any(current_main.get(key) != value for key, value in main_settings.items()):
        requests.post(
            f"{base}/settings/main", headers=headers, json=main_settings, timeout=15
        ).raise_for_status()

    radarr = _server_payload("Radarr", "radarr", 7878, arr_info["radarr"])
    radarr["minimumAvailability"] = "released"
    _ensure_server(base, headers, "radarr", radarr)

    sonarr = _server_payload("Sonarr", "sonarr", 8989, arr_info["sonarr"])
    sonarr.update(
        {
            "seriesType": "standard",
            "animeSeriesType": "standard",
            "enableSeasonFolders": True,
            "monitorNewItems": "all",
        }
    )
    _ensure_server(base, headers, "sonarr", sonarr)

    if not public["initialized"]:
        requests.post(
            f"{base}/settings/initialize", headers=headers, json={}, timeout=15
        ).raise_for_status()
    return key
