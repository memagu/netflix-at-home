"""Idempotent API wiring for the running stack."""

from __future__ import annotations

import time

import requests

from .config import Env
from .services import arr, bazarr, jellyfin, jellyfin_enhanced, prowlarr, qbittorrent, seerr


def wait_for(url: str, ready=(200,), timeout: float = 150, validate=None) -> None:
    deadline = time.monotonic() + timeout
    last = "no response"
    while time.monotonic() < deadline:
        try:
            response = requests.get(url, timeout=5)
            if response.status_code in ready:
                if validate is not None:
                    validate(response)
                return
            last = f"HTTP {response.status_code}"
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            last = str(exc)
        time.sleep(1)
    raise RuntimeError(f"timed out waiting for {url}: {last}")


def apply(desired: dict, env: Env) -> None:
    services = env.services
    # Jellyfin setup runs first so nobody races the web setup wizard.
    wait_for(
        f"{services.jellyfin.root_url}/System/Info/Public",
        validate=lambda response: response.json()["StartupWizardCompleted"],
    )
    jellyfin_info = jellyfin.apply(desired, env)
    print("applied Jellyfin")

    wait_for(f"{qbittorrent.base_url(env)}/")
    qbittorrent.apply(desired, env)
    print("applied qBittorrent")

    for service in services.arr:
        wait_for(f"{service.root_url}/ping")
    arr_info = arr.apply(desired, env)
    print("applied Radarr/Sonarr")

    wait_for(f"{services.seerr.api_url}/settings/public")
    seerr_key = seerr.apply(desired, env, arr_info)
    print("applied Seerr")

    jellyfin_enhanced.apply(desired, env, jellyfin_info, arr_info, seerr_key)
    print("applied Jellyfin Enhanced")

    wait_for(f"{services.bazarr.api_url}/system/ping")
    bazarr.apply(desired, env, arr_info)
    print("applied Bazarr")

    wait_for(f"{services.prowlarr.root_url}/ping")
    prowlarr.apply(desired, env, arr_info)
    print("applied Prowlarr")
