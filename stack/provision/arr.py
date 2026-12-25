"""Radarr/Sonarr API wiring."""

from __future__ import annotations

import copy

import requests

from .config import Env
from .servarr import api_headers, ensure_web_auth

ARR_SERVICES = {
    "radarr": ("http://radarr:7878", "http://radarr:7878/api/v3"),
    "sonarr": ("http://sonarr:8989", "http://sonarr:8989/api/v3"),
}


def _ensure_quality_profile(api_base: str, headers: dict, profiles: list[dict], name: str) -> dict:
    existing = next((p for p in profiles if p["name"] == name), None)
    if existing:
        if existing.get("upgradeAllowed") is True:
            return existing
        existing["upgradeAllowed"] = True
        response = requests.put(
            f"{api_base}/qualityprofile/{existing['id']}",
            headers=headers,
            json=existing,
            timeout=15,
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
    response = requests.post(
        f"{api_base}/qualityprofile", headers=headers, json=profile, timeout=15
    )
    response.raise_for_status()
    return response.json()


def _is_hd_or_uhd(name: str) -> bool:
    return "1080p" in name or "2160p" in name


def field_values(resource: dict) -> dict:
    return {
        field["name"]: field.get("value")
        for field in resource["fields"]
        if field.get("privacy") not in ("password", "apiKey")
    }


def download_client_config(desired_app: dict, env: Env, app: str, schema: dict) -> dict:
    client = copy.deepcopy(schema)
    client.update(
        {
            "enable": True,
            "name": "qBittorrent",
            "priority": 1,
            "removeCompletedDownloads": desired_app["download_client"]["remove_completed"],
            "removeFailedDownloads": desired_app["download_client"]["remove_failed"],
        }
    )
    category_field = "movieCategory" if app == "radarr" else "tvCategory"
    values = {
        "host": "host.docker.internal",
        "port": env.qbit_webui_port,
        "useSsl": False,
        "username": env.admin_user,
        "password": env.admin_password,
        category_field: desired_app["download_client"]["category"],
    }
    for field in client["fields"]:
        if field["name"] in values:
            field["value"] = values[field["name"]]
    return client


def _apply_arr(desired: dict, env: Env, app: str) -> dict:
    root_url, api_base = ARR_SERVICES[app]
    headers = api_headers(app)
    ensure_web_auth(api_base, root_url, app, env)
    section = desired[app]
    root = section["root_folder"]

    roots = requests.get(f"{api_base}/rootfolder", headers=headers, timeout=15).json()
    if not any(r["path"].rstrip("/") == root.rstrip("/") for r in roots):
        requests.post(
            f"{api_base}/rootfolder", headers=headers, json={"path": root}, timeout=15
        ).raise_for_status()

    schemas = requests.get(f"{api_base}/downloadclient/schema", headers=headers, timeout=15).json()
    client = download_client_config(
        section, env, app, next(s for s in schemas if s["implementation"] == "QBittorrent")
    )
    existing = requests.get(f"{api_base}/downloadclient", headers=headers, timeout=15).json()
    current = next((c for c in existing if c["name"] == "qBittorrent"), None)
    if current is None:
        requests.post(
            f"{api_base}/downloadclient", headers=headers, json=client, timeout=15
        ).raise_for_status()
    else:
        if (
            field_values(current) != field_values(client)
            or current["removeCompletedDownloads"] != client["removeCompletedDownloads"]
            or current["removeFailedDownloads"] != client["removeFailedDownloads"]
        ):
            client["id"] = current["id"]
            requests.put(
                f"{api_base}/downloadclient/{current['id']}",
                headers=headers,
                json=client,
                timeout=15,
            ).raise_for_status()

    profiles = requests.get(f"{api_base}/qualityprofile", headers=headers, timeout=15).json()
    profile = _ensure_quality_profile(api_base, headers, profiles, section["quality_profile"])
    return {
        "key": headers["X-Api-Key"],
        "profile_id": profile["id"],
        "profile_name": profile["name"],
        "root": root,
    }


def apply_arr(desired: dict, env: Env) -> dict:
    return {app: _apply_arr(desired, env, app) for app in ("radarr", "sonarr")}
