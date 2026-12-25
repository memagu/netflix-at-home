"""Radarr/Sonarr API wiring."""

from __future__ import annotations

import copy

import requests

from ..config import Env, Service
from .qbittorrent import QBT_HOST
from .servarr import api_headers, ensure_web_auth, field_values, web_auth_problems


def _is_hd_or_uhd(name: str) -> bool:
    return "1080p" in name or "2160p" in name


def _apply_quality_selection(profile: dict) -> int:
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
    return max(quality_ids)


def _quality_selection(profile: dict) -> tuple[set[str], int]:
    allowed = set()
    quality_ids = []
    for item in profile["items"]:
        qualities = [item] if "quality" in item else item["items"]
        for sub in qualities:
            if sub.get("allowed"):
                allowed.add(sub["quality"]["name"])
                quality_ids.append(sub["quality"]["id"])
    return allowed, max(quality_ids) if quality_ids else 0


def _ensure_quality_profile(api_base: str, headers: dict, profiles: list[dict], name: str) -> dict:
    ultra = next(p for p in profiles if p["name"] == "Ultra-HD")
    expected_profile = copy.deepcopy(ultra)
    expected_profile.pop("id", None)
    expected_profile["name"] = name
    expected_profile["upgradeAllowed"] = True
    expected_profile["cutoff"] = _apply_quality_selection(expected_profile)
    expected_allowed, expected_cutoff = _quality_selection(expected_profile)

    existing = next((p for p in profiles if p["name"] == name), None)
    if existing:
        allowed, cutoff = _quality_selection(existing)
        if (
            allowed == expected_allowed
            and cutoff == expected_cutoff
            and existing.get("cutoff") == expected_cutoff
            and existing.get("upgradeAllowed") is True
        ):
            return existing
        updated = copy.deepcopy(existing)
        _apply_quality_selection(updated)
        updated["cutoff"] = expected_cutoff
        updated["upgradeAllowed"] = True
        response = requests.put(
            f"{api_base}/qualityprofile/{existing['id']}", headers=headers, json=updated, timeout=15
        )
        response.raise_for_status()
        return response.json()

    response = requests.post(
        f"{api_base}/qualityprofile", headers=headers, json=expected_profile, timeout=15
    )
    response.raise_for_status()
    return response.json()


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
        "host": QBT_HOST,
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


def download_client_matches(current: dict, wanted: dict) -> bool:
    return (
        current.get("enable") == wanted.get("enable")
        and current.get("priority") == wanted.get("priority")
        and current.get("removeCompletedDownloads") == wanted.get("removeCompletedDownloads")
        and current.get("removeFailedDownloads") == wanted.get("removeFailedDownloads")
        and field_values(current) == field_values(wanted)
    )


def _schema(api_base: str, headers: dict) -> dict:
    schemas = requests.get(f"{api_base}/downloadclient/schema", headers=headers, timeout=15).json()
    return next(s for s in schemas if s["implementation"] == "QBittorrent")


def _ensure_download_client(api_base: str, headers: dict, client: dict) -> None:
    existing = requests.get(f"{api_base}/downloadclient", headers=headers, timeout=15).json()
    current = next((c for c in existing if c["name"] == "qBittorrent"), None)
    if current is None:
        requests.post(
            f"{api_base}/downloadclient", headers=headers, json=client, timeout=15
        ).raise_for_status()
        return
    # API responses mask the password; update on every apply so rotations stick.
    client["id"] = current["id"]
    requests.put(
        f"{api_base}/downloadclient/{current['id']}", headers=headers, json=client, timeout=15
    ).raise_for_status()


def _apply_arr(desired: dict, env: Env, service: Service) -> dict:
    api_base = service.api_url
    headers = api_headers(service.name)
    ensure_web_auth(api_base, service.root_url, service.name, env)
    section = desired[service.name]
    root = section["root_folder"]

    roots = requests.get(f"{api_base}/rootfolder", headers=headers, timeout=15).json()
    if not any(r["path"].rstrip("/") == root.rstrip("/") for r in roots):
        requests.post(
            f"{api_base}/rootfolder", headers=headers, json={"path": root}, timeout=15
        ).raise_for_status()

    client = download_client_config(section, env, service.name, _schema(api_base, headers))
    _ensure_download_client(api_base, headers, client)

    profiles = requests.get(f"{api_base}/qualityprofile", headers=headers, timeout=15).json()
    profile = _ensure_quality_profile(api_base, headers, profiles, section["quality_profile"])
    return {
        "key": headers["X-Api-Key"],
        "profile_id": profile["id"],
        "profile_name": profile["name"],
        "root": root,
    }


def apply(desired: dict, env: Env) -> dict:
    return {service.name: _apply_arr(desired, env, service) for service in env.services.arr}


def _verify_arr(desired: dict, env: Env, service: Service) -> list[str]:
    failures = []
    api_base = service.api_url
    headers = api_headers(service.name)
    section = desired[service.name]
    roots = requests.get(f"{api_base}/rootfolder", headers=headers, timeout=15).json()
    if not any(r["path"].rstrip("/") == section["root_folder"].rstrip("/") for r in roots):
        failures.append(f"{service.name}: root folder missing")

    wanted = download_client_config(section, env, service.name, _schema(api_base, headers))
    clients = requests.get(f"{api_base}/downloadclient", headers=headers, timeout=15).json()
    client = next((c for c in clients if c["name"] == "qBittorrent"), None)
    if client is None:
        failures.append(f"{service.name}: qBittorrent download client missing")
    else:
        if not download_client_matches(client, wanted):
            failures.append(f"{service.name}: qBittorrent download client settings differ")
        try:
            test = requests.post(
                f"{api_base}/downloadclient/test", headers=headers, json=client, timeout=15
            )
            if test.status_code >= 400:
                failures.append(f"{service.name}: qBittorrent connection test failed")
        except requests.RequestException as exc:
            failures.append(f"{service.name}: qBittorrent connection test failed: {exc}")

    profiles = requests.get(f"{api_base}/qualityprofile", headers=headers, timeout=15).json()
    ultra = next((p for p in profiles if p["name"] == "Ultra-HD"), None)
    expected = copy.deepcopy(ultra) if ultra else None
    if expected is not None:
        _apply_quality_selection(expected)
        expected_allowed, expected_cutoff = _quality_selection(expected)
    profile = next((p for p in profiles if p["name"] == section["quality_profile"]), None)
    if profile is None:
        failures.append(f"{service.name}: quality profile {section['quality_profile']} missing")
    elif expected is not None:
        allowed, cutoff = _quality_selection(profile)
        if (
            allowed != expected_allowed
            or cutoff != expected_cutoff
            or profile.get("cutoff") != expected_cutoff
            or profile.get("upgradeAllowed") is not True
        ):
            failures.append(f"{service.name}: quality profile {section['quality_profile']} differs")

    failures.extend(web_auth_problems(api_base, service.root_url, service.name, env))
    return failures


def verify(desired: dict, env: Env) -> list[str]:
    failures = []
    for service in env.services.arr:
        failures.extend(_verify_arr(desired, env, service))
    return failures
