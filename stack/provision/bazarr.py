"""Bazarr connections, auth, languages and profile defaults."""

from __future__ import annotations

import json

import requests
import yaml

from .config import CONFIG_DIR, Env

API_BASE = "http://bazarr:6767/api"
ARR_PORTS = {"sonarr": 8989, "radarr": 7878}


def login_works(username: str, password: str) -> bool:
    response = requests.post(
        f"{API_BASE}/system/account",
        data={"action": "login", "username": username, "password": password},
        timeout=15,
    )
    return response.status_code == 204


def _profile(languages: list[str], profile_id: int) -> dict:
    return {
        "profileId": profile_id,
        "name": " and ".join(code.upper() for code in languages),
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


def apply_bazarr(desired: dict, env: Env, arr_info: dict) -> None:
    config = yaml.safe_load((CONFIG_DIR / "bazarr" / "config" / "config.yaml").read_text())
    headers = {"X-API-Key": config["auth"]["apikey"]}
    settings = requests.get(f"{API_BASE}/system/settings", headers=headers, timeout=15).json()
    form: dict = {}

    for app, port in ARR_PORTS.items():
        section = settings[app]
        if (
            not settings["general"][f"use_{app}"]
            or section.get("ip") != app
            or section.get("port") != port
            or section.get("apikey") != arr_info[app]["key"]
        ):
            form.update(
                {
                    f"settings-general-use_{app}": "true",
                    f"settings-{app}-ip": app,
                    f"settings-{app}-port": str(port),
                    f"settings-{app}-ssl": "false",
                    f"settings-{app}-base_url": "",
                    f"settings-{app}-apikey": arr_info[app]["key"],
                }
            )

    if not login_works(env.admin_user, env.admin_password):
        form.update(
            {
                "settings-auth-type": "form",
                "settings-auth-username": env.admin_user,
                "settings-auth-password": env.admin_password,
            }
        )

    languages = desired["locale"]["subtitle_languages"]
    enabled = {
        item["code2"]
        for item in requests.get(f"{API_BASE}/system/languages", headers=headers, timeout=15).json()
        if item["enabled"]
    }
    if enabled != set(languages):
        form["languages-enabled"] = languages

    profiles = requests.get(
        f"{API_BASE}/system/languages/profiles", headers=headers, timeout=15
    ).json()
    profile_name = " and ".join(code.upper() for code in languages)
    profile = next((p for p in profiles if p["name"] == profile_name), None)
    if profile is None:
        profile = _profile(languages, max([p["profileId"] for p in profiles] + [0]) + 1)
        form["languages-profiles"] = json.dumps([*profiles, profile])

    general = settings["general"]
    defaults_ok = (
        general.get("serie_default_profile") == profile["profileId"]
        and general.get("movie_default_profile") == profile["profileId"]
        and general.get("serie_default_enabled") is True
        and general.get("movie_default_enabled") is True
    )
    if not defaults_ok:
        form.update(
            {
                "settings-general-serie_default_profile": str(profile["profileId"]),
                "settings-general-movie_default_profile": str(profile["profileId"]),
                "settings-general-serie_default_enabled": "true",
                "settings-general-movie_default_enabled": "true",
            }
        )

    if form:
        requests.post(
            f"{API_BASE}/system/settings", headers=headers, data=form, timeout=15
        ).raise_for_status()
