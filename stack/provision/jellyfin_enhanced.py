"""Jellyfin Enhanced plugin configuration."""

from __future__ import annotations

import json

import requests

from .config import Env
from .je_plugin import JE_GUID


def link_mappings(desired: dict, env: Env) -> dict:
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


def _instance(name: str, url: str, api_key: str, mapping: str, path_mapping: str) -> dict:
    return {
        "Name": name,
        "Url": url,
        "ApiKey": api_key,
        "UrlMappings": mapping,
        "PathMappings": path_mapping,
        "Enabled": True,
    }


def apply_jellyfin_enhanced(
    desired: dict,
    env: Env,
    jellyfin_info: dict,
    arr_info: dict,
    seerr_key: str,
) -> None:
    je = desired["jellyfin_enhanced"]
    if not je["enabled"]:
        return
    url = f"{jellyfin_info['base']}/Plugins/{JE_GUID}/Configuration"
    current = requests.get(url, headers=jellyfin_info["headers"], timeout=15).json()
    seerr = desired["seerr"]
    mappings = link_mappings(desired, env)
    watch = env.watch_url.rstrip("/")
    sonarr = _instance(
        "Sonarr",
        "http://sonarr:8989",
        arr_info["sonarr"]["key"],
        mappings["Sonarr"],
        f"/media/shows|{arr_info['sonarr']['root']}",
    )
    radarr = _instance(
        "Radarr",
        "http://radarr:7878",
        arr_info["radarr"]["key"],
        mappings["Radarr"],
        f"/media/movies|{arr_info['radarr']['root']}",
    )
    config = {
        "JellyseerrEnabled": je["seerr_integration"],
        "JellyseerrUrls": "http://seerr:5055",
        "JellyseerrApiKey": seerr_key,
        "JellyseerrUrlMappings": f"{watch}|{env.requests_url.rstrip('/')}",
        "JellyseerrShowSearchResults": je["show_search_results"],
        "JellyseerrAutoImportUsers": je["auto_import_users"],
        "JellyseerrShowAdvanced": seerr["show_advanced_requests"],
        "JellyseerrEnable4KRequests": seerr["allow_4k"],
        "JellyseerrEnable4KTvRequests": seerr["allow_4k"],
        "DownloadsPageEnabled": je["requests_page"],
        "DownloadsUseNativeTab": True,
        "ShowDownloadsInRequests": je["downloads_in_requests"],
        "TriggerSeerrScanOnItemAdded": True,
        "ArrLinksEnabled": True,
        "SonarrUrl": sonarr["Url"],
        "RadarrUrl": radarr["Url"],
        "BazarrUrl": "http://bazarr:6767",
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
    if any(current.get(key) != value for key, value in config.items()):
        current.update(config)
        requests.post(
            url, headers=jellyfin_info["headers"], json=current, timeout=15
        ).raise_for_status()
