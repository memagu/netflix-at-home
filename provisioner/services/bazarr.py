"""Bazarr connections, auth, languages and profile defaults."""

from __future__ import annotations

import json

import requests
import yaml

from ..config import CONFIG_DIR, Env, read_api_key


def api_headers() -> dict[str, str]:
    config = yaml.safe_load((CONFIG_DIR / "bazarr" / "config" / "config.yaml").read_text())
    return {"X-API-Key": config["auth"]["apikey"]}


def login_works(env: Env, username: str, password: str) -> bool:
    response = requests.post(
        f"{env.services.bazarr.api_url}/system/account",
        data={"action": "login", "username": username, "password": password},
        timeout=15,
    )
    return response.status_code == 204


def profile_name(languages: list[str]) -> str:
    return " and ".join(code.upper() for code in languages)


def _profile(languages: list[str], profile_id: int) -> dict:
    return {
        "profileId": profile_id,
        "name": profile_name(languages),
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


def _profile_matches(profile: dict, languages: list[str]) -> bool:
    expected = _profile(languages, profile["profileId"])
    actual_items = [
        {key: item.get(key) for key in ("id", "language", "audio_exclude", "hi", "forced")}
        for item in profile.get("items", [])
    ]
    return profile.get("name") == expected["name"] and actual_items == expected["items"]


def connection_form(settings: dict, arr_info: dict, env: Env) -> dict:
    form = {}
    for service in env.services.arr:
        section = settings[service.name]
        wanted = {
            "ip": service.host,
            "port": service.port,
            "ssl": False,
            "base_url": "",
            "apikey": arr_info[service.name]["key"],
        }
        if not settings["general"][f"use_{service.name}"] or any(
            section.get(key) != value for key, value in wanted.items()
        ):
            form[f"settings-general-use_{service.name}"] = "true"
            for key, value in wanted.items():
                form[f"settings-{service.name}-{key}"] = (
                    str(value).lower() if isinstance(value, bool) else str(value)
                )
    return form


def apply(desired: dict, env: Env, arr_info: dict) -> None:
    headers = api_headers()
    settings = requests.get(
        f"{env.services.bazarr.api_url}/system/settings", headers=headers, timeout=15
    ).json()
    form = connection_form(settings, arr_info, env)

    if not login_works(env, env.admin_user, env.admin_password):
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
        for item in requests.get(
            f"{env.services.bazarr.api_url}/system/languages", headers=headers, timeout=15
        ).json()
        if item["enabled"]
    }
    if enabled != set(languages):
        form["languages-enabled"] = languages

    profiles = requests.get(
        f"{env.services.bazarr.api_url}/system/languages/profiles", headers=headers, timeout=15
    ).json()
    profile = next((p for p in profiles if p["name"] == profile_name(languages)), None)
    if profile is None:
        profile = _profile(languages, max([p["profileId"] for p in profiles] + [0]) + 1)
        form["languages-profiles"] = json.dumps([*profiles, profile])
    elif not _profile_matches(profile, languages):
        profile = _profile(languages, profile["profileId"])
        form["languages-profiles"] = json.dumps(
            [*(p for p in profiles if p["profileId"] != profile["profileId"]), profile]
        )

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
            f"{env.services.bazarr.api_url}/system/settings", headers=headers, data=form, timeout=15
        ).raise_for_status()


def verify(desired: dict, env: Env) -> list[str]:
    failures = []
    headers = api_headers()
    settings = requests.get(
        f"{env.services.bazarr.api_url}/system/settings", headers=headers, timeout=15
    ).json()
    arr_info = {service.name: {"key": read_api_key(service.name)} for service in env.services.arr}
    if connection_form(settings, arr_info, env):
        failures.append("bazarr: Sonarr/Radarr connection settings differ from desired state")
    if settings["auth"].get("type") != "form" or settings["auth"].get("username") != env.admin_user:
        failures.append("bazarr: UI auth is not configured with the shared admin account")
    elif not login_works(env, env.admin_user, env.admin_password):
        failures.append("bazarr: UI login with NAH_ADMIN credentials failed")

    languages = desired["locale"]["subtitle_languages"]
    enabled = {
        item["code2"]
        for item in requests.get(
            f"{env.services.bazarr.api_url}/system/languages", headers=headers, timeout=15
        ).json()
        if item["enabled"]
    }
    if set(languages) != enabled:
        failures.append("bazarr: enabled subtitle languages differ from desired state")
    profiles = requests.get(
        f"{env.services.bazarr.api_url}/system/languages/profiles", headers=headers, timeout=15
    ).json()
    profile = next((p for p in profiles if p["name"] == profile_name(languages)), None)
    general = settings["general"]
    if profile is None:
        failures.append(f"bazarr: subtitle profile {profile_name(languages)!r} missing")
    else:
        if not _profile_matches(profile, languages):
            failures.append(f"bazarr: subtitle profile {profile_name(languages)!r} differs")
        if (
            general.get("serie_default_profile") != profile["profileId"]
            or general.get("movie_default_profile") != profile["profileId"]
            or not general.get("serie_default_enabled")
            or not general.get("movie_default_enabled")
        ):
            failures.append(
                f"bazarr: {profile_name(languages)} profile is not enabled as the default"
            )
    return failures
