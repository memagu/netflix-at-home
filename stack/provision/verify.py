"""Read-only checks for seeded and wired state."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
import yaml

from . import je_plugin, qbit_config
from .config import Env
from .seed import APPS

CONFIG = Path("/config")
JE_GUID = "f69e946a-4b3c-4e9a-8f0a-8d7c1b2c4d9b"


def _api_key(app: str) -> str:
    return ET.parse(CONFIG / app / "config.xml").findtext("ApiKey")


def verify_static(
    desired: dict,
    env: Env,
    config_dir: Path = Path("/config"),
    downloads_dir: Path = Path("/downloads"),
    media_dir: Path = Path("/media"),
) -> list[str]:
    failures = []
    required = [config_dir, *(config_dir / name for name in APPS)]
    required += [downloads_dir, downloads_dir / "incomplete"]
    required += [media_dir, media_dir / "movies", media_dir / "shows"]
    failures += [f"missing runtime directory: {p}" for p in required if not p.is_dir()]

    qbit_conf = config_dir / "qbittorrent" / "qBittorrent" / "qBittorrent.conf"
    if not qbit_config.credentials_match(qbit_conf, env.admin_user, env.admin_password):
        failures.append("qBittorrent WebUI credentials missing or do not match environment")

    je = desired["jellyfin_enhanced"]
    if je["enabled"] and not je_plugin.installed(config_dir / "jellyfin", je):
        failures.append(f"Jellyfin Enhanced {je['version']} is not installed")
    return failures


def _check(failures: list[str], label: str, fn) -> None:
    try:
        fn()
    except Exception as exc:
        failures.append(f"{label}: {exc}")


def verify(desired: dict, env: Env) -> list[str]:
    failures = verify_static(desired, env)

    def qbittorrent():
        base = f"http://host.docker.internal:{env.qbit_webui_port}"
        session = requests.Session()
        session.headers.update({"Referer": f"{base}/", "Origin": base})
        session.post(
            f"{base}/api/v2/auth/login",
            data={"username": env.admin_user, "password": env.admin_password},
            timeout=15,
        ).raise_for_status()
        prefs = session.get(f"{base}/api/v2/app/preferences", timeout=15).json()
        qbit = desired["qbittorrent"]
        if not prefs["max_ratio_enabled"] or prefs["max_ratio"] != qbit["seed_ratio"]:
            failures.append("qBittorrent: seed ratio does not match desired state")
        categories = session.get(f"{base}/api/v2/torrents/categories", timeout=15).json()
        missing = [name for name in qbit["categories"] if name not in categories]
        if missing:
            failures.append(f"qBittorrent: missing categories {missing}")

    _check(failures, "qBittorrent", qbittorrent)

    for app, base in (("radarr", "http://radarr:7878/api/v3"), ("sonarr", "http://sonarr:8989/api/v3")):
        def arr(app=app, base=base):
            headers = {"X-Api-Key": _api_key(app)}
            desired_app = desired[app]
            roots = requests.get(f"{base}/rootfolder", headers=headers, timeout=15).json()
            if not any(r["path"].rstrip("/") == desired_app["root_folder"].rstrip("/") for r in roots):
                failures.append(f"{app}: root folder missing")
            clients = requests.get(f"{base}/downloadclient", headers=headers, timeout=15).json()
            if not any(c["name"] == "qBittorrent" for c in clients):
                failures.append(f"{app}: qBittorrent download client missing")
            host = requests.get(f"{base}/config/host", headers=headers, timeout=15).json()
            required = "disabledForLocalAddresses" if env.admin_local_bypass else "enabled"
            if (
                host.get("authenticationMethod") != "forms"
                or host.get("authenticationRequired") != required
            ):
                failures.append(f"{app}: Web UI authentication config differs from desired state")
            profiles = requests.get(f"{base}/qualityprofile", headers=headers, timeout=15).json()
            profile = next((p for p in profiles if p["name"] == desired_app["quality_profile"]), None)
            if profile is None:
                failures.append(f"{app}: quality profile {desired_app['quality_profile']} missing")
            elif not profile.get("upgradeAllowed"):
                failures.append(f"{app}: quality profile {desired_app['quality_profile']} does not allow upgrades")

        _check(failures, app, arr)

    def prowlarr():
        headers = {"X-Api-Key": _api_key("prowlarr")}
        base = "http://prowlarr:9696/api/v1"
        apps = {a["name"] for a in requests.get(f"{base}/applications", headers=headers, timeout=15).json()}
        if not {"Radarr", "Sonarr"} <= apps:
            failures.append("prowlarr: Radarr/Sonarr application links missing")
        host = requests.get(f"{base}/config/host", headers=headers, timeout=15).json()
        required = "disabledForLocalAddresses" if env.admin_local_bypass else "enabled"
        if (
            host.get("authenticationMethod") != "forms"
            or host.get("authenticationRequired") != required
        ):
            failures.append("prowlarr: Web UI authentication config differs from desired state")
        if desired["solver"]["enabled"]:
            proxies = requests.get(f"{base}/indexerproxy", headers=headers, timeout=15).json()
            if not any(p["implementation"] == "FlareSolverr" for p in proxies):
                failures.append("prowlarr: FlareSolverr indexer proxy missing")

    _check(failures, "prowlarr", prowlarr)

    def jellyfin():
        base = "http://jellyfin:8096"
        auth = requests.post(
            f"{base}/Users/AuthenticateByName",
            headers={
                "Authorization": 'MediaBrowser Client="verify", Device="verify", DeviceId="verify", Version="1.0"'
            },
            json={"Username": env.admin_user, "Pw": env.admin_password},
            timeout=15,
        )
        auth.raise_for_status()
        headers = {"Authorization": f'MediaBrowser Token="{auth.json()["AccessToken"]}"'}
        libraries = requests.get(f"{base}/Library/VirtualFolders", headers=headers, timeout=15).json()
        paths = {library["Name"]: library["Locations"] for library in libraries}
        for library in desired["jellyfin"]["libraries"]:
            if library["path"] not in paths.get(library["name"], []):
                failures.append(f"jellyfin: library {library['name']} missing at {library['path']}")
        if desired["jellyfin_enhanced"]["enabled"]:
            config = requests.get(
                f"{base}/Plugins/{JE_GUID}/Configuration", headers=headers, timeout=15
            ).json()
            if not config.get("JellyseerrEnabled") or not config.get("DownloadsPageEnabled"):
                failures.append("jellyfin: Jellyfin Enhanced Seerr/Requests settings missing")
            status = requests.get(
                f"{base}/JellyfinEnhanced/jellyseerr/status", headers=headers, timeout=15
            ).json()
            if not status.get("active"):
                failures.append("jellyfin: Jellyfin Enhanced cannot reach Seerr")

    _check(failures, "jellyfin", jellyfin)

    def seerr():
        key = json.loads((CONFIG / "seerr" / "settings.json").read_text())["main"]["apiKey"]
        headers = {"X-Api-Key": key}
        base = "http://seerr:5055/api/v1"
        public = requests.get(f"{base}/settings/public", timeout=15).json()
        if not public["initialized"]:
            failures.append("seerr: not initialized")
        main_settings = requests.get(f"{base}/settings/main", headers=headers, timeout=15).json()
        if main_settings.get("applicationUrl") != env.requests_url:
            failures.append("seerr: applicationUrl does not match NAH_REQUESTS_URL")
        if not main_settings.get("defaultPermissions", 0) & 128:
            failures.append("seerr: default users are not auto-approved")
        libraries = requests.get(f"{base}/settings/jellyfin/library", headers=headers, timeout=15).json()
        if not libraries or not all(library["enabled"] for library in libraries):
            failures.append("seerr: Jellyfin libraries not enabled")
        radarr = requests.get(f"{base}/settings/radarr", headers=headers, timeout=15).json()
        sonarr = requests.get(f"{base}/settings/sonarr", headers=headers, timeout=15).json()
        if not radarr or not sonarr:
            failures.append("seerr: Radarr/Sonarr servers missing")
        else:
            if not (radarr[0].get("syncEnabled") and sonarr[0].get("syncEnabled")):
                failures.append("seerr: Radarr/Sonarr queue sync disabled")
            for app, servers in (("radarr", radarr), ("sonarr", sonarr)):
                profile = desired[app]["quality_profile"]
                if servers[0].get("activeProfileName") != profile:
                    failures.append(f"seerr: {app} quality profile is not {profile}")

    _check(failures, "seerr", seerr)

    def bazarr():
        config = yaml.safe_load((CONFIG / "bazarr" / "config" / "config.yaml").read_text())
        headers = {"X-API-Key": config["auth"]["apikey"]}
        base = "http://bazarr:6767/api"
        settings = requests.get(f"{base}/system/settings", headers=headers, timeout=15).json()
        if not (settings["general"]["use_sonarr"] and settings["general"]["use_radarr"]):
            failures.append("bazarr: Sonarr/Radarr integrations disabled")
        languages = desired["locale"]["subtitle_languages"]
        enabled = {
            item["code2"]
            for item in requests.get(f"{base}/system/languages", headers=headers, timeout=15).json()
            if item["enabled"]
        }
        if set(languages) != enabled:
            failures.append("bazarr: enabled subtitle languages differ from desired state")

    _check(failures, "bazarr", bazarr)
    return failures
