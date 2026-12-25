"""Idempotent API wiring for the running stack."""

from __future__ import annotations

import time

import requests

from .arr import apply_arr
from .bazarr import apply_bazarr
from .config import Env
from .jellyfin import apply_jellyfin
from .jellyfin_enhanced import apply_jellyfin_enhanced
from .prowlarr import apply_prowlarr
from .qbittorrent import apply_qbittorrent
from .seerr import apply_seerr


def wait_for(url: str, ready=(200,), timeout: float = 150) -> None:
    deadline = time.monotonic() + timeout
    last = "no response"
    while time.monotonic() < deadline:
        try:
            response = requests.get(url, timeout=5)
            if response.status_code in ready:
                return
            last = f"HTTP {response.status_code}"
        except requests.RequestException as exc:
            last = str(exc)
        time.sleep(1)
    raise RuntimeError(f"timed out waiting for {url}: {last}")


def apply(desired: dict, env: Env) -> None:
    # Jellyfin setup runs first so nobody races the web setup wizard.
    wait_for("http://jellyfin:8096/System/Info", ready=(200, 401))
    jellyfin_info = apply_jellyfin(desired, env)
    print("applied Jellyfin")

    wait_for(f"http://host.docker.internal:{env.qbit_webui_port}/")
    apply_qbittorrent(desired, env)
    print("applied qBittorrent")

    wait_for("http://radarr:7878/ping")
    wait_for("http://sonarr:8989/ping")
    arr_info = apply_arr(desired, env)
    print("applied Radarr/Sonarr")

    wait_for("http://seerr:5055/api/v1/settings/public")
    seerr_key = apply_seerr(desired, env, arr_info)
    print("applied Seerr")

    apply_jellyfin_enhanced(desired, env, jellyfin_info, arr_info, seerr_key)
    print("applied Jellyfin Enhanced")

    wait_for("http://bazarr:6767/api/system/ping")
    apply_bazarr(desired, env, arr_info)
    print("applied Bazarr")

    wait_for("http://prowlarr:9696/ping")
    apply_prowlarr(desired, env, arr_info)
    print("applied Prowlarr")
