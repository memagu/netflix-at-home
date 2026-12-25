"""qBittorrent API wiring."""

from __future__ import annotations

import json

import requests

from .config import Env

COLLECTION_ACTIONS = {"stop": 0, "remove": 1, "remove_with_content": 3}


def desired_preferences(qbit: dict) -> dict:
    return {
        "save_path": qbit["save_path"],
        "temp_path": qbit["temp_path"],
        "temp_path_enabled": qbit["temp_path_enabled"],
        "max_ratio_enabled": qbit["seed_ratio"] >= 0,
        "max_ratio": max(qbit["seed_ratio"], 0),
        "max_ratio_act": COLLECTION_ACTIONS[qbit["share_limit_action"]],
        "max_seeding_time_enabled": False,
        "max_inactive_seeding_time_enabled": False,
        "excluded_file_names_enabled": bool(qbit["excluded_file_names"]),
        "excluded_file_names": "\n".join(qbit["excluded_file_names"]),
        "queueing_enabled": qbit["queueing_enabled"],
        "upnp": qbit["upnp"],
        "locale": qbit["locale"],
    }


def _normalize(key: str, value):
    if key in ("save_path", "temp_path") and isinstance(value, str):
        return value.rstrip("/")
    return value


def preference_diff(qbit: dict, current: dict) -> dict:
    wanted = desired_preferences(qbit)
    return {
        key: value
        for key, value in wanted.items()
        if _normalize(key, current.get(key)) != _normalize(key, value)
    }


def _session(base: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({"Referer": f"{base}/", "Origin": base})
    return session


def login(env: Env) -> tuple[requests.Session, str]:
    base = f"http://host.docker.internal:{env.qbit_webui_port}"
    session = _session(base)
    response = session.post(
        f"{base}/api/v2/auth/login",
        data={"username": env.admin_user, "password": env.admin_password},
        timeout=15,
    )
    if response.text.strip() == "Fails.":
        raise RuntimeError("qBittorrent login failed")
    response.raise_for_status()
    return session, base


def apply_qbittorrent(desired: dict, env: Env) -> None:
    session, base = login(env)
    qbit = desired["qbittorrent"]
    current = session.get(f"{base}/api/v2/app/preferences", timeout=15).json()
    diff = preference_diff(qbit, current)
    if diff:
        session.post(
            f"{base}/api/v2/app/setPreferences",
            data={"json": json.dumps(diff)},
            timeout=15,
        ).raise_for_status()

    categories = session.get(f"{base}/api/v2/torrents/categories", timeout=15).json()
    for name in qbit["categories"]:
        if name not in categories:
            session.post(
                f"{base}/api/v2/torrents/createCategory",
                data={"category": name, "savePath": ""},
                timeout=15,
            ).raise_for_status()
