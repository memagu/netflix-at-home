"""Read-only checks for seeded and wired state."""

from __future__ import annotations

import json

import requests
import yaml

from . import je_plugin, qbit_config
from .arr import ARR_SERVICES, download_client_config, field_values
from .bazarr import API_BASE as BAZARR_BASE
from .bazarr import login_works as bazarr_login_works
from .config import (
    CONFIG_DIR,
    DOWNLOADS_DIR,
    MEDIA_DIR,
    Env,
    read_api_key,
    runtime_dirs,
)
from .je_plugin import JE_GUID
from .jellyfin_enhanced import link_mappings
from .prowlarr import API_BASE as PROWLARR_BASE
from .prowlarr import ROOT_URL as PROWLARR_URL
from .qbittorrent import login as qbit_login
from .qbittorrent import preference_diff
from .seerr import desired_permissions
from .servarr import api_headers, expected_web_auth, login_works


def verify_static(
    desired: dict,
    env: Env,
    config_dir=CONFIG_DIR,
    downloads_dir=DOWNLOADS_DIR,
    media_dir=MEDIA_DIR,
) -> list[str]:
    failures = [
        f"missing runtime directory: {path}"
        for path in runtime_dirs(config_dir, downloads_dir, media_dir)
        if not path.is_dir()
    ]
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
    except Exception as exc:  # noqa: BLE001 - report each service failure
        failures.append(f"{label}: {exc}")


def _check_arr(failures: list[str], desired: dict, env: Env, app: str) -> None:
    root_url, api_base = ARR_SERVICES[app]
    headers = api_headers(app)
    desired_app = desired[app]
    roots = requests.get(f"{api_base}/rootfolder", headers=headers, timeout=15).json()
    if not any(r["path"].rstrip("/") == desired_app["root_folder"].rstrip("/") for r in roots):
        failures.append(f"{app}: root folder missing")
    schemas = requests.get(f"{api_base}/downloadclient/schema", headers=headers, timeout=15).json()
    wanted = download_client_config(
        desired_app,
        env,
        app,
        next(s for s in schemas if s["implementation"] == "QBittorrent"),
    )
    clients = requests.get(f"{api_base}/downloadclient", headers=headers, timeout=15).json()
    client = next((c for c in clients if c["name"] == "qBittorrent"), None)
    if client is None:
        failures.append(f"{app}: qBittorrent download client missing")
    else:
        if (
            field_values(client) != field_values(wanted)
            or client["removeCompletedDownloads"] != wanted["removeCompletedDownloads"]
            or client["removeFailedDownloads"] != wanted["removeFailedDownloads"]
        ):
            failures.append(f"{app}: qBittorrent download client settings differ")
    profiles = requests.get(f"{api_base}/qualityprofile", headers=headers, timeout=15).json()
    profile = next((p for p in profiles if p["name"] == desired_app["quality_profile"]), None)
    if profile is None:
        failures.append(f"{app}: quality profile {desired_app['quality_profile']} missing")
    elif not profile.get("upgradeAllowed"):
        failures.append(
            f"{app}: quality profile {desired_app['quality_profile']} does not allow upgrades"
        )
    host = requests.get(f"{api_base}/config/host", headers=headers, timeout=15).json()
    expected = expected_web_auth(env, app)
    if any(host.get(key) != value for key, value in expected.items()):
        failures.append(f"{app}: Web UI authentication config differs from desired state")
    if not login_works(root_url, env.admin_user, env.admin_password):
        failures.append(f"{app}: Web UI login with NAH_ADMIN credentials failed")


def verify(desired: dict, env: Env) -> list[str]:
    failures = verify_static(desired, env)

    def qbittorrent():
        session, base = qbit_login(env)
        prefs = session.get(f"{base}/api/v2/app/preferences", timeout=15).json()
        diff = preference_diff(desired["qbittorrent"], prefs)
        if diff:
            failures.append(f"qBittorrent: preferences differ: {sorted(diff)}")
        categories = session.get(f"{base}/api/v2/torrents/categories", timeout=15).json()
        missing = [name for name in desired["qbittorrent"]["categories"] if name not in categories]
        if missing:
            failures.append(f"qBittorrent: missing categories {missing}")

    _check(failures, "qBittorrent", qbittorrent)

    for app in ("radarr", "sonarr"):
        _check(failures, app, lambda app=app: _check_arr(failures, desired, env, app))

    def prowlarr():
        headers = api_headers("prowlarr")
        host = requests.get(f"{PROWLARR_BASE}/config/host", headers=headers, timeout=15).json()
        expected = expected_web_auth(env, "prowlarr")
        if any(host.get(key) != value for key, value in expected.items()):
            failures.append("prowlarr: Web UI authentication config differs from desired state")
        if not login_works(PROWLARR_URL, env.admin_user, env.admin_password):
            failures.append("prowlarr: Web UI login with NAH_ADMIN credentials failed")
        apps = {
            a["name"]: a
            for a in requests.get(
                f"{PROWLARR_BASE}/applications", headers=headers, timeout=15
            ).json()
        }
        for name in ("Radarr", "Sonarr"):
            if name not in apps or apps[name].get("syncLevel") != desired["prowlarr"]["sync_level"]:
                failures.append(f"prowlarr: {name} application link missing or wrong sync level")
        if desired["solver"]["enabled"]:
            proxies = requests.get(
                f"{PROWLARR_BASE}/indexerproxy", headers=headers, timeout=15
            ).json()
            proxy = next((p for p in proxies if p["implementation"] == "FlareSolverr"), None)
            if proxy is None:
                failures.append("prowlarr: FlareSolverr indexer proxy missing")
            else:
                fields = {f["name"]: f.get("value") for f in proxy.get("fields", [])}
                if fields.get("host") != "http://flaresolverr:8191/":
                    failures.append("prowlarr: FlareSolverr host differs from desired state")
                if fields.get("requestTimeout") != desired["solver"]["request_timeout"]:
                    failures.append("prowlarr: FlareSolverr timeout differs from desired state")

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
        libraries = requests.get(
            f"{base}/Library/VirtualFolders", headers=headers, timeout=15
        ).json()
        by_name = {library["Name"]: library for library in libraries}
        for wanted in desired["jellyfin"]["libraries"]:
            current = by_name.get(wanted["name"])
            if current is None or wanted["path"] not in current.get("Locations", []):
                failures.append(f"jellyfin: library {wanted['name']} missing at {wanted['path']}")
            else:
                options = current.get("LibraryOptions", {})
                if not options.get("EnableRealtimeMonitor"):
                    failures.append(f"jellyfin: library {wanted['name']} realtime monitor disabled")
                if not options.get("EnableInternetProviders"):
                    failures.append(
                        f"jellyfin: library {wanted['name']} internet providers disabled"
                    )
        server_config = requests.get(
            f"{base}/System/Configuration", headers=headers, timeout=15
        ).json()
        expected_server = {
            "ServerName": desired["jellyfin"]["server_name"],
            "UICulture": desired["locale"]["ui_language"],
            "MetadataCountryCode": desired["locale"]["metadata_country"],
            "PreferredMetadataLanguage": desired["locale"]["metadata_language"],
        }
        if any(server_config.get(key) != value for key, value in expected_server.items()):
            failures.append("jellyfin: server name/locale differs from desired state")
        network = requests.get(
            f"{base}/System/Configuration/network", headers=headers, timeout=15
        ).json()
        if network.get("EnableRemoteAccess") != desired["jellyfin"]["remote_access"]:
            failures.append("jellyfin: remote access setting differs from desired state")
        if network.get("EnableUPnP") != desired["jellyfin"]["auto_port_mapping"]:
            failures.append("jellyfin: UPnP setting differs from desired state")

        je = desired["jellyfin_enhanced"]
        if je["enabled"]:
            config = requests.get(
                f"{base}/Plugins/{JE_GUID}/Configuration", headers=headers, timeout=15
            ).json()
            if config.get("JellyseerrEnabled") != je["seerr_integration"]:
                failures.append("jellyfin: Jellyfin Enhanced Seerr setting differs")
            if config.get("DownloadsPageEnabled") != je["requests_page"]:
                failures.append("jellyfin: Jellyfin Enhanced Requests setting differs")
            for key, field in (
                ("ElsewhereEnabled", "elsewhere_enabled"),
                ("AutoPauseEnabled", "auto_pause_enabled"),
                ("RandomButtonEnabled", "random_button_enabled"),
                ("PauseScreenEnabled", "pause_screen_enabled"),
                ("BookmarksEnabled", "bookmarks_enabled"),
            ):
                if config.get(key) != je[field]:
                    failures.append(f"jellyfin: Jellyfin Enhanced {field} differs")
            mappings = link_mappings(desired, env)
            for key in ("SonarrUrlMappings", "RadarrUrlMappings", "BazarrUrlMappings"):
                app = key.replace("UrlMappings", "")
                if config.get(key) != mappings[app]:
                    failures.append(f"jellyfin: Jellyfin Enhanced {app} URL mapping differs")
            if je["seerr_integration"]:
                status = requests.get(
                    f"{base}/JellyfinEnhanced/jellyseerr/status", headers=headers, timeout=15
                ).json()
                if not status.get("active"):
                    failures.append("jellyfin: Jellyfin Enhanced cannot reach Seerr")

    _check(failures, "jellyfin", jellyfin)

    def seerr():
        settings = json.loads((CONFIG_DIR / "seerr" / "settings.json").read_text())
        headers = {"X-Api-Key": settings["main"]["apiKey"]}
        base = "http://seerr:5055/api/v1"
        public = requests.get(f"{base}/settings/public", timeout=15).json()
        if not public["initialized"]:
            failures.append("seerr: not initialized")
        main_settings = requests.get(f"{base}/settings/main", headers=headers, timeout=15).json()
        if main_settings.get("applicationUrl") != env.requests_url:
            failures.append("seerr: applicationUrl does not match NAH_REQUESTS_URL")
        if main_settings.get("defaultPermissions") != desired_permissions(desired):
            failures.append("seerr: defaultPermissions differ from desired state")
        library_names = [library["name"] for library in desired["jellyfin"]["libraries"]]
        libraries = requests.get(
            f"{base}/settings/jellyfin/library", headers=headers, timeout=15
        ).json()
        for name in library_names:
            if not any(library["name"] == name and library["enabled"] for library in libraries):
                failures.append(f"seerr: Jellyfin library {name} not enabled")
        radarr = requests.get(f"{base}/settings/radarr", headers=headers, timeout=15).json()
        sonarr = requests.get(f"{base}/settings/sonarr", headers=headers, timeout=15).json()
        for app, servers in (("radarr", radarr), ("sonarr", sonarr)):
            profile = desired[app]["quality_profile"]
            server = next((s for s in servers if s["name"] == app.capitalize()), None)
            if server is None:
                failures.append(f"seerr: {app.capitalize()} server missing")
            else:
                if not server.get("syncEnabled"):
                    failures.append(f"seerr: {app} queue sync disabled")
                if server.get("activeProfileName") != profile:
                    failures.append(f"seerr: {app} quality profile is not {profile}")

    _check(failures, "seerr", seerr)

    def bazarr():
        config = yaml.safe_load((CONFIG_DIR / "bazarr" / "config" / "config.yaml").read_text())
        headers = {"X-API-Key": config["auth"]["apikey"]}
        settings = requests.get(
            f"{BAZARR_BASE}/system/settings", headers=headers, timeout=15
        ).json()
        for app in ("sonarr", "radarr"):
            if (
                not settings["general"][f"use_{app}"]
                or settings[app].get("ip") != app
                or settings[app].get("apikey") != read_api_key(app)
            ):
                failures.append(f"bazarr: {app} integration differs from desired state")
        if (
            settings["auth"].get("type") != "form"
            or settings["auth"].get("username") != env.admin_user
        ):
            failures.append("bazarr: UI auth is not configured with the shared admin account")
        elif not bazarr_login_works(env.admin_user, env.admin_password):
            failures.append("bazarr: UI login with NAH_ADMIN credentials failed")
        languages = desired["locale"]["subtitle_languages"]
        enabled = {
            item["code2"]
            for item in requests.get(
                f"{BAZARR_BASE}/system/languages", headers=headers, timeout=15
            ).json()
            if item["enabled"]
        }
        if set(languages) != enabled:
            failures.append("bazarr: enabled subtitle languages differ from desired state")
        profiles = requests.get(
            f"{BAZARR_BASE}/system/languages/profiles", headers=headers, timeout=15
        ).json()
        profile_name = " and ".join(code.upper() for code in languages)
        profile = next((p for p in profiles if p["name"] == profile_name), None)
        general = settings["general"]
        if profile is None:
            failures.append(f"bazarr: subtitle profile {profile_name!r} missing")
        elif (
            general.get("serie_default_profile") != profile["profileId"]
            or general.get("movie_default_profile") != profile["profileId"]
            or not general.get("serie_default_enabled")
            or not general.get("movie_default_enabled")
        ):
            failures.append("bazarr: EN/SV profile is not enabled as the default")

    _check(failures, "bazarr", bazarr)
    return failures
