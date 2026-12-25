"""Shared Servarr (Radarr/Sonarr/Prowlarr) auth helpers."""

from __future__ import annotations

import requests

from ..config import Env, read_api_key


def api_headers(app: str) -> dict[str, str]:
    return {"X-Api-Key": read_api_key(app)}


def field_values(resource: dict) -> dict:
    return {
        field["name"]: field.get("value")
        for field in resource.get("fields", [])
        if field.get("privacy") not in ("password", "apiKey")
    }


def login_works(root_url: str, username: str, password: str) -> bool:
    session = requests.Session()
    session.post(
        f"{root_url}/login",
        data={"username": username, "password": password, "rememberMe": "false"},
        allow_redirects=False,
        timeout=15,
    )
    return session.get(f"{root_url}/", allow_redirects=False, timeout=15).status_code == 200


def expected_web_auth(env: Env, app: str) -> dict:
    return {
        "authenticationMethod": "forms",
        "authenticationRequired": (
            "disabledForLocalAddresses" if env.admin_local_bypass else "enabled"
        ),
        "allowedHosts": f"{app},localhost,127.0.0.1" if env.admin_local_bypass else "",
    }


def web_auth_problems(api_base: str, root_url: str, app: str, env: Env) -> list[str]:
    headers = api_headers(app)
    host = requests.get(f"{api_base}/config/host", headers=headers, timeout=15).json()
    problems = []
    expected = expected_web_auth(env, app)
    if any(host.get(key) != value for key, value in expected.items()):
        problems.append(f"{app}: Web UI authentication config differs from desired state")
    if not login_works(root_url, env.admin_user, env.admin_password):
        problems.append(f"{app}: Web UI login with NAH_ADMIN credentials failed")
    return problems


def ensure_web_auth(api_base: str, root_url: str, app: str, env: Env) -> None:
    headers = api_headers(app)
    host = requests.get(f"{api_base}/config/host", headers=headers, timeout=15).json()
    changed = False

    if host.get("authenticationMethod") == "none" or not login_works(
        root_url, env.admin_user, env.admin_password
    ):
        host.update(
            {
                "username": env.admin_user,
                "password": env.admin_password,
                "passwordConfirmation": env.admin_password,
            }
        )
        changed = True

    for key, value in expected_web_auth(env, app).items():
        if host.get(key) != value:
            host[key] = value
            changed = True

    if changed:
        requests.put(
            f"{api_base}/config/host", headers=headers, json=host, timeout=15
        ).raise_for_status()
