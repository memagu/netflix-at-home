"""Jellyfin Enhanced plugin configuration."""

from __future__ import annotations

import json

import requests

from ..config import Env, read_api_key
from ..seed.je_plugin import JE_GUID
from . import jellyfin, seerr


def link_mappings(env: Env) -> dict:
    watch = env.watch_url.rstrip("/")
    admin_base = env.admin_url_base.rstrip("/")
    return {
        app: f"{watch}|{admin_base}:{port}"
        for app, port in (
            ("Sonarr", env.sonarr_port),
            ("Radarr", env.radarr_port),
            ("Bazarr", env.bazarr_port),
        )
    }


def _library_path(desired: dict, collection_type: str) -> str:
    return next(
        library["path"]
        for library in desired["jellyfin"]["libraries"]
        if library["collection_type"] == collection_type
    )


def _instance(name: str, url: str, api_key: str, mapping: str, path_mapping: str) -> dict:
    return {
        "Name": name,
        "Url": url,
        "ApiKey": api_key,
        "UrlMappings": mapping,
        "PathMappings": path_mapping,
        "Enabled": True,
    }


def expected_config(desired: dict, env: Env, arr_info: dict, seerr_key: str) -> dict:
    je = desired["jellyfin_enhanced"]
    seerr_desired = desired["seerr"]
    services = env.services
    mappings = link_mappings(env)
    watch = env.watch_url.rstrip("/")
    sonarr = _instance(
        "Sonarr",
        services.sonarr.root_url,
        arr_info["sonarr"]["key"],
        mappings["Sonarr"],
        f"{_library_path(desired, 'tvshows')}|{arr_info['sonarr']['root']}",
    )
    radarr = _instance(
        "Radarr",
        services.radarr.root_url,
        arr_info["radarr"]["key"],
        mappings["Radarr"],
        f"{_library_path(desired, 'movies')}|{arr_info['radarr']['root']}",
    )
    return {
        "JellyseerrEnabled": je["seerr_integration"],
        "JellyseerrUrls": services.seerr.root_url,
        "JellyseerrApiKey": seerr_key,
        "JellyseerrUrlMappings": f"{watch}|{env.requests_url.rstrip('/')}",
        "JellyseerrShowSearchResults": je["show_search_results"],
        "JellyseerrAutoImportUsers": je["auto_import_users"],
        "JellyseerrShowAdvanced": seerr_desired["show_advanced_requests"],
        "JellyseerrEnable4KRequests": seerr_desired["allow_4k"],
        "JellyseerrEnable4KTvRequests": seerr_desired["allow_4k"],
        "DownloadsPageEnabled": je["requests_page"],
        "DownloadsUseNativeTab": True,
        "ShowDownloadsInRequests": je["downloads_in_requests"],
        "TriggerSeerrScanOnItemAdded": True,
        "ArrLinksEnabled": True,
        "SonarrUrl": sonarr["Url"],
        "RadarrUrl": radarr["Url"],
        "BazarrUrl": services.bazarr.root_url,
        "SonarrUrlMappings": mappings["Sonarr"],
        "RadarrUrlMappings": mappings["Radarr"],
        "BazarrUrlMappings": mappings["Bazarr"],
        "SonarrApiKey": sonarr["ApiKey"],
        "RadarrApiKey": radarr["ApiKey"],
        "SonarrInstances": json.dumps([sonarr]),
        "RadarrInstances": json.dumps([radarr]),
        "ElsewhereEnabled": je["elsewhere_enabled"],
        "AutoPauseEnabled": je["auto_pause_enabled"],
        "RandomButtonEnabled": je["random_button_enabled"],
        "PauseScreenEnabled": je["pause_screen_enabled"],
        "BookmarksEnabled": je["bookmarks_enabled"],
    }


def apply(desired: dict, env: Env, jellyfin_info: dict, arr_info: dict, seerr_key: str) -> None:
    if not desired["jellyfin_enhanced"]["enabled"]:
        return
    url = f"{jellyfin_info['base']}/Plugins/{JE_GUID}/Configuration"
    current = requests.get(url, headers=jellyfin_info["headers"], timeout=15).json()
    config = expected_config(desired, env, arr_info, seerr_key)
    if any(current.get(key) != value for key, value in config.items()):
        current.update(config)
        requests.post(
            url, headers=jellyfin_info["headers"], json=current, timeout=15
        ).raise_for_status()


def verify(desired: dict, env: Env) -> list[str]:
    je = desired["jellyfin_enhanced"]
    if not je["enabled"]:
        return []
    failures = []
    headers = jellyfin.authenticate(env)
    current = requests.get(
        f"{env.services.jellyfin.root_url}/Plugins/{JE_GUID}/Configuration",
        headers=headers,
        timeout=15,
    ).json()
    arr_info = {
        "radarr": {"key": read_api_key("radarr"), "root": desired["radarr"]["root_folder"]},
        "sonarr": {"key": read_api_key("sonarr"), "root": desired["sonarr"]["root_folder"]},
    }
    expected = expected_config(desired, env, arr_info, seerr.api_key())
    for key, value in expected.items():
        if current.get(key) != value:
            failures.append(f"jellyfin: Jellyfin Enhanced {key} differs from desired state")
    if je["seerr_integration"]:
        status = requests.get(
            f"{env.services.jellyfin.root_url}/JellyfinEnhanced/jellyseerr/status",
            headers=headers,
            timeout=15,
        ).json()
        if not status.get("active"):
            failures.append("jellyfin: Jellyfin Enhanced cannot reach Seerr")
    return failures
