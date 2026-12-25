"""Prowlarr API wiring: solver proxy, app links, indexers."""

from __future__ import annotations

import copy

import requests

from .config import Env
from .servarr import api_headers, ensure_web_auth

API_BASE = "http://prowlarr:9696/api/v1"
ROOT_URL = "http://prowlarr:9696"
APP_URLS = {"Radarr": "http://radarr:7878", "Sonarr": "http://sonarr:8989"}


def _field_values(resource: dict) -> dict:
    return {
        field["name"]: field.get("value")
        for field in resource.get("fields", [])
        if field.get("privacy") not in ("password", "apiKey")
    }


def match_indexer_schema(schemas: list[dict], entry: dict) -> dict | None:
    def matches(schema: dict) -> bool:
        if entry.get("id"):
            return schema.get("definitionName", "").lower() == entry["id"].lower()
        return schema.get("name", "").lower() == entry.get("name", "").lower()

    return next((s for s in schemas if matches(s)), None)


def _ensure_proxy(desired: dict, headers: dict, env: Env) -> int | None:
    solver = desired["solver"]
    if not solver["enabled"]:
        return None
    tags = requests.get(f"{API_BASE}/tag", headers=headers, timeout=15).json()
    tag = next((t for t in tags if t["label"] == solver["tag"]), None)
    if tag is None:
        tag = requests.post(
            f"{API_BASE}/tag", headers=headers, json={"label": solver["tag"]}, timeout=15
        ).json()
    tag_id = tag["id"]

    schemas = requests.get(f"{API_BASE}/indexerproxy/schema", headers=headers, timeout=15).json()
    proxy = copy.deepcopy(next(s for s in schemas if s["implementation"] == "FlareSolverr"))
    proxy.update({"name": "FlareSolverr", "tags": [tag_id]})
    for field in proxy["fields"]:
        if field["name"] == "host":
            field["value"] = "http://flaresolverr:8191/"
        elif field["name"] == "requestTimeout":
            field["value"] = solver["request_timeout"]

    existing = requests.get(f"{API_BASE}/indexerproxy", headers=headers, timeout=15).json()
    current = next((p for p in existing if p["implementation"] == "FlareSolverr"), None)
    if current is None:
        requests.post(
            f"{API_BASE}/indexerproxy", headers=headers, json=proxy, timeout=15
        ).raise_for_status()
    else:
        if _field_values(current) != _field_values(proxy) or current.get("tags") != proxy["tags"]:
            proxy["id"] = current["id"]
            requests.put(
                f"{API_BASE}/indexerproxy/{current['id']}", headers=headers, json=proxy, timeout=15
            ).raise_for_status()
    return tag_id


def _ensure_applications(desired: dict, headers: dict, arr_info: dict) -> None:
    schemas = requests.get(f"{API_BASE}/applications/schema", headers=headers, timeout=15).json()
    existing = requests.get(f"{API_BASE}/applications", headers=headers, timeout=15).json()
    sync_level = desired["prowlarr"]["sync_level"]
    for name, url in APP_URLS.items():
        app = copy.deepcopy(next(s for s in schemas if s["implementation"] == name))
        app.update({"name": name, "implementation": name, "syncLevel": sync_level, "enable": True})
        values = {
            "prowlarrUrl": "http://prowlarr:9696",
            "baseUrl": url,
            "apiKey": arr_info[name.lower()]["key"],
        }
        for field in app["fields"]:
            if field["name"] in values:
                field["value"] = values[field["name"]]
        current = next((a for a in existing if a["name"] == name), None)
        if current is None:
            requests.post(
                f"{API_BASE}/applications", headers=headers, json=app, timeout=15
            ).raise_for_status()
            continue
        if (
            current.get("syncLevel") != sync_level
            or not current.get("enable", True)
            or _field_values(current) != _field_values(app)
        ):
            app["id"] = current["id"]
            requests.put(
                f"{API_BASE}/applications/{current['id']}", headers=headers, json=app, timeout=15
            ).raise_for_status()


def _ensure_indexers(desired: dict, headers: dict, solver_tag: int | None) -> None:
    profiles = requests.get(f"{API_BASE}/appprofile", headers=headers, timeout=15).json()
    profile_id = profiles[0]["id"]
    schemas = requests.get(f"{API_BASE}/indexer/schema", headers=headers, timeout=15).json()
    existing = {
        i["name"]: i
        for i in requests.get(f"{API_BASE}/indexer", headers=headers, timeout=15).json()
    }
    entries = sorted(desired["prowlarr"]["indexers"], key=lambda e: bool(e.get("solver")))
    for entry in entries:
        schema = match_indexer_schema(schemas, entry)
        if schema is None:
            print(f"warning: indexer schema not found for {entry}")
            continue
        tags = [solver_tag] if entry.get("solver") and solver_tag else []
        current = existing.get(schema["name"])
        if current is not None:
            if current.get("tags") != tags or not current.get("enable"):
                current.update({"tags": tags, "enable": True})
                try:
                    requests.put(
                        f"{API_BASE}/indexer/{current['id']}",
                        headers=headers,
                        json=current,
                        timeout=180,
                    ).raise_for_status()
                except requests.RequestException as exc:
                    print(f"warning: indexer {schema['name']} not updated: {exc}")
            continue
        indexer = copy.deepcopy(schema)
        indexer.update(
            {
                "enable": True,
                "appProfileId": profile_id,
                "priority": schema.get("priority", 25),
                "tags": tags,
            }
        )
        try:
            requests.post(
                f"{API_BASE}/indexer", headers=headers, json=indexer, timeout=180
            ).raise_for_status()
            existing[indexer["name"]] = indexer
        except requests.RequestException as exc:
            try:
                created = {
                    i["name"]
                    for i in requests.get(f"{API_BASE}/indexer", headers=headers, timeout=15).json()
                }
            except requests.RequestException:
                created = set()
            if indexer["name"] in created:
                existing[indexer["name"]] = indexer
            else:
                print(f"warning: indexer {schema['name']} not added: {exc}")


def apply_prowlarr(desired: dict, env: Env, arr_info: dict) -> None:
    headers = api_headers("prowlarr")
    ensure_web_auth(API_BASE, ROOT_URL, "prowlarr", env)
    solver_tag = _ensure_proxy(desired, headers, env)
    _ensure_applications(desired, headers, arr_info)
    _ensure_indexers(desired, headers, solver_tag)
    requests.post(
        f"{API_BASE}/command",
        headers=headers,
        json={"name": "ApplicationIndexerSync"},
        timeout=15,
    ).raise_for_status()
