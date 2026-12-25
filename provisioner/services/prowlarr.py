"""Prowlarr API wiring: solver proxy, app links, indexers."""

from __future__ import annotations

import copy
import time

import requests

from ..config import Env, Service, read_api_key
from .servarr import api_headers, ensure_web_auth, field_values, web_auth_problems

INDEXER_TIMEOUT = 60


def match_indexer_schema(schemas: list[dict], entry: dict) -> dict | None:
    def matches(schema: dict) -> bool:
        if entry.get("id"):
            return schema.get("definitionName", "").lower() == entry["id"].lower()
        return schema.get("name", "").lower() == entry.get("name", "").lower()

    return next((s for s in schemas if matches(s)), None)


def _solver_tag_id(env: Env, headers: dict, label: str) -> int | None:
    api_url = env.services.prowlarr.api_url
    tags = requests.get(f"{api_url}/tag", headers=headers, timeout=15).json()
    tag = next((t for t in tags if t["label"] == label), None)
    return tag["id"] if tag else None


def _ensure_solver_tag(env: Env, headers: dict, label: str) -> int:
    api_url = env.services.prowlarr.api_url
    tag_id = _solver_tag_id(env, headers, label)
    if tag_id is not None:
        return tag_id
    return requests.post(
        f"{api_url}/tag", headers=headers, json={"label": label}, timeout=15
    ).json()["id"]


def _proxy_payload(env: Env, schema: dict, tag_id: int, request_timeout: int) -> dict:
    proxy = copy.deepcopy(schema)
    proxy.update({"name": "FlareSolverr", "tags": [tag_id]})
    for field in proxy["fields"]:
        if field["name"] == "host":
            field["value"] = f"{env.services.flaresolverr.root_url}/"
        elif field["name"] == "requestTimeout":
            field["value"] = request_timeout
    return proxy


def _ensure_proxy(desired: dict, env: Env, headers: dict) -> int | None:
    solver = desired["solver"]
    if not solver["enabled"]:
        return None
    api_url = env.services.prowlarr.api_url
    tag_id = _ensure_solver_tag(env, headers, solver["tag"])

    schemas = requests.get(f"{api_url}/indexerproxy/schema", headers=headers, timeout=15).json()
    proxy = _proxy_payload(
        env,
        next(s for s in schemas if s["implementation"] == "FlareSolverr"),
        tag_id,
        solver["request_timeout"],
    )
    existing = requests.get(f"{api_url}/indexerproxy", headers=headers, timeout=15).json()
    current = next((p for p in existing if p["implementation"] == "FlareSolverr"), None)
    if current is None:
        requests.post(
            f"{api_url}/indexerproxy", headers=headers, json=proxy, timeout=15
        ).raise_for_status()
    elif field_values(current) != field_values(proxy) or current.get("tags") != proxy["tags"]:
        proxy["id"] = current["id"]
        requests.put(
            f"{api_url}/indexerproxy/{current['id']}",
            headers=headers,
            json=proxy,
            timeout=15,
        ).raise_for_status()
    return tag_id


def _application_payload(
    env: Env, service: Service, schema: dict, arr_info: dict, sync_level: str
) -> dict:
    name = service.name.capitalize()
    app = copy.deepcopy(schema)
    app.update({"name": name, "implementation": name, "syncLevel": sync_level, "enable": True})
    values = {
        "prowlarrUrl": env.services.prowlarr.root_url,
        "baseUrl": service.root_url,
        "apiKey": arr_info[service.name]["key"],
    }
    for field in app["fields"]:
        if field["name"] in values:
            field["value"] = values[field["name"]]
    return app


def _ensure_applications(desired: dict, env: Env, headers: dict, arr_info: dict) -> None:
    api_url = env.services.prowlarr.api_url
    schemas = requests.get(f"{api_url}/applications/schema", headers=headers, timeout=15).json()
    existing = requests.get(f"{api_url}/applications", headers=headers, timeout=15).json()
    sync_level = desired["prowlarr"]["sync_level"]
    for service in env.services.arr:
        name = service.name.capitalize()
        schema = next(s for s in schemas if s["implementation"] == name)
        app = _application_payload(env, service, schema, arr_info, sync_level)
        current = next((a for a in existing if a["name"] == name), None)
        if current is None:
            requests.post(
                f"{api_url}/applications", headers=headers, json=app, timeout=15
            ).raise_for_status()
        else:
            # API keys are masked in GET responses; always update so key changes sync.
            app["id"] = current["id"]
            requests.put(
                f"{api_url}/applications/{current['id']}",
                headers=headers,
                json=app,
                timeout=15,
            ).raise_for_status()


def _update_indexer(env: Env, current: dict, tags: list[int], headers: dict) -> None:
    if current.get("tags") == tags and current.get("enable"):
        return
    api_url = env.services.prowlarr.api_url
    current.update({"tags": tags, "enable": True})
    try:
        requests.put(
            f"{api_url}/indexer/{current['id']}",
            headers=headers,
            json=current,
            timeout=INDEXER_TIMEOUT,
        ).raise_for_status()
    except requests.RequestException as exc:
        print(f"warning: indexer {current['name']} not updated: {exc}")


def _created_indexer_names(env: Env, headers: dict) -> set[str]:
    try:
        return {
            item["name"]
            for item in requests.get(
                f"{env.services.prowlarr.api_url}/indexer", headers=headers, timeout=15
            ).json()
        }
    except requests.RequestException:
        return set()


def _create_indexer(
    env: Env, schema: dict, profile_id: int, tags: list[int], headers: dict
) -> bool:
    api_url = env.services.prowlarr.api_url
    indexer = copy.deepcopy(schema)
    indexer.update(
        {
            "enable": True,
            "appProfileId": profile_id,
            "priority": schema.get("priority", 25),
            "tags": tags,
        }
    )
    last_error = None
    for attempt in range(2):
        try:
            requests.post(
                f"{api_url}/indexer",
                headers=headers,
                json=indexer,
                timeout=INDEXER_TIMEOUT,
            ).raise_for_status()
            return True
        except requests.RequestException as exc:
            last_error = exc
            if indexer["name"] in _created_indexer_names(env, headers):
                return True
            if attempt == 0:
                time.sleep(1)
    print(f"warning: indexer {schema['name']} not added: {last_error}")
    return False


def _ensure_indexers(desired: dict, env: Env, headers: dict, solver_tag: int | None) -> None:
    api_url = env.services.prowlarr.api_url
    profiles = requests.get(f"{api_url}/appprofile", headers=headers, timeout=15).json()
    profile_id = profiles[0]["id"]
    schemas = requests.get(f"{api_url}/indexer/schema", headers=headers, timeout=15).json()
    existing = {
        item["name"]: item
        for item in requests.get(f"{api_url}/indexer", headers=headers, timeout=15).json()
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
            _update_indexer(env, current, tags, headers)
        elif _create_indexer(env, schema, profile_id, tags, headers):
            existing[schema["name"]] = schema


def apply(desired: dict, env: Env, arr_info: dict) -> None:
    api_url = env.services.prowlarr.api_url
    headers = api_headers("prowlarr")
    ensure_web_auth(api_url, env.services.prowlarr.root_url, "prowlarr", env)
    solver_tag = _ensure_proxy(desired, env, headers)
    _ensure_applications(desired, env, headers, arr_info)
    _ensure_indexers(desired, env, headers, solver_tag)
    requests.post(
        f"{api_url}/command",
        headers=headers,
        json={"name": "ApplicationIndexerSync"},
        timeout=15,
    ).raise_for_status()


def verify(desired: dict, env: Env) -> list[str]:
    api_url = env.services.prowlarr.api_url
    headers = api_headers("prowlarr")
    failures = web_auth_problems(api_url, env.services.prowlarr.root_url, "prowlarr", env)
    arr_info = {service.name: {"key": read_api_key(service.name)} for service in env.services.arr}
    schemas = requests.get(f"{api_url}/applications/schema", headers=headers, timeout=15).json()
    apps = {
        app["name"]: app
        for app in requests.get(f"{api_url}/applications", headers=headers, timeout=15).json()
    }
    for service in env.services.arr:
        name = service.name.capitalize()
        current = apps.get(name)
        if current is None:
            failures.append(f"prowlarr: {name} application link missing")
            continue
        expected = _application_payload(
            env,
            service,
            next(s for s in schemas if s["implementation"] == name),
            arr_info,
            desired["prowlarr"]["sync_level"],
        )
        if (
            current.get("syncLevel") != expected["syncLevel"]
            or not current.get("enable", True)
            or field_values(current) != field_values(expected)
        ):
            failures.append(f"prowlarr: {name} application link differs from desired state")

    solver_tag = None
    if desired["solver"]["enabled"]:
        solver = desired["solver"]
        solver_tag = _solver_tag_id(env, headers, solver["tag"])
        if solver_tag is None:
            failures.append(f"prowlarr: solver tag {solver['tag']!r} missing")
        proxies = requests.get(f"{api_url}/indexerproxy", headers=headers, timeout=15).json()
        proxy = next((p for p in proxies if p["implementation"] == "FlareSolverr"), None)
        if proxy is None:
            failures.append("prowlarr: FlareSolverr indexer proxy missing")
        else:
            schema = next(
                s
                for s in requests.get(
                    f"{api_url}/indexerproxy/schema", headers=headers, timeout=15
                ).json()
                if s["implementation"] == "FlareSolverr"
            )
            expected_proxy = _proxy_payload(env, schema, solver_tag or 0, solver["request_timeout"])
            if field_values(proxy) != field_values(expected_proxy) or (
                solver_tag is not None and proxy.get("tags") != [solver_tag]
            ):
                failures.append("prowlarr: FlareSolverr proxy differs from desired state")

    return failures


def indexer_warnings(desired: dict, env: Env) -> list[str]:
    api_url = env.services.prowlarr.api_url
    headers = api_headers("prowlarr")
    warnings = []
    schemas = requests.get(f"{api_url}/indexer/schema", headers=headers, timeout=15).json()
    indexers = {
        item["name"]: item
        for item in requests.get(f"{api_url}/indexer", headers=headers, timeout=15).json()
    }
    solver_tag = (
        _solver_tag_id(env, headers, desired["solver"]["tag"])
        if desired["solver"]["enabled"]
        else None
    )
    for entry in desired["prowlarr"]["indexers"]:
        schema = match_indexer_schema(schemas, entry)
        if schema is None:
            warnings.append(f"prowlarr: indexer schema missing for {entry}")
            continue
        current = indexers.get(schema["name"])
        expected_tags = [solver_tag] if entry.get("solver") and solver_tag else []
        if current is None:
            warnings.append(f"prowlarr: indexer {schema['name']} missing")
        elif not current.get("enable") or current.get("tags") != expected_tags:
            warnings.append(f"prowlarr: indexer {schema['name']} differs from desired state")
    return warnings
