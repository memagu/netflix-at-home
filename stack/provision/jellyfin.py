"""Jellyfin wizard, server settings and libraries."""

from __future__ import annotations

import copy

import requests

from .config import Env

API_BASE = "http://jellyfin:8096"
AUTH_HEADER = (
    'MediaBrowser Client="netflix-at-home-provisioner", '
    'Device="provisioner", DeviceId="provisioner", Version="1.0"'
)


def _setup_wizard(session: requests.Session, desired: dict, env: Env) -> None:
    locale = desired["locale"]
    jellyfin = desired["jellyfin"]
    session.post(
        f"{API_BASE}/Startup/Configuration",
        json={
            "ServerName": jellyfin["server_name"],
            "UICulture": locale["ui_language"],
            "MetadataCountryCode": locale["metadata_country"],
            "PreferredMetadataLanguage": locale["metadata_language"],
        },
        timeout=15,
    ).raise_for_status()

    existing_admin = session.post(
        f"{API_BASE}/Users/AuthenticateByName",
        headers={"Authorization": AUTH_HEADER},
        json={"Username": env.admin_user, "Pw": env.admin_password},
        timeout=15,
    )
    if existing_admin.status_code != 200:
        session.get(f"{API_BASE}/Startup/User", timeout=15)
        user = session.post(
            f"{API_BASE}/Startup/User",
            json={"Name": env.admin_user, "Password": env.admin_password},
            timeout=15,
        )
        if user.status_code in (400, 403):
            raise RuntimeError(
                "Jellyfin setup wizard already has a different admin account; "
                "reset config/jellyfin or set NAH_ADMIN_USER/NAH_ADMIN_PASSWORD to that account"
            )
        user.raise_for_status()

    session.post(
        f"{API_BASE}/Startup/RemoteAccess",
        json={
            "EnableRemoteAccess": jellyfin["remote_access"],
            "EnableAutomaticPortMapping": jellyfin["auto_port_mapping"],
        },
        timeout=15,
    ).raise_for_status()
    session.post(f"{API_BASE}/Startup/Complete", timeout=15).raise_for_status()


def _reconcile_server_settings(session: requests.Session, desired: dict, headers: dict) -> None:
    locale = desired["locale"]
    jellyfin = desired["jellyfin"]
    config = session.get(f"{API_BASE}/System/Configuration", headers=headers, timeout=15).json()
    wanted = {
        "ServerName": jellyfin["server_name"],
        "UICulture": locale["ui_language"],
        "MetadataCountryCode": locale["metadata_country"],
        "PreferredMetadataLanguage": locale["metadata_language"],
    }
    if any(config.get(key) != value for key, value in wanted.items()):
        config.update(wanted)
        session.post(
            f"{API_BASE}/System/Configuration", headers=headers, json=config, timeout=15
        ).raise_for_status()

    network = session.get(
        f"{API_BASE}/System/Configuration/network", headers=headers, timeout=15
    ).json()
    wanted_network = {
        "EnableRemoteAccess": jellyfin["remote_access"],
        "EnableUPnP": jellyfin["auto_port_mapping"],
    }
    if any(network.get(key) != value for key, value in wanted_network.items()):
        network.update(wanted_network)
        session.post(
            f"{API_BASE}/System/Configuration/network",
            headers=headers,
            json=network,
            timeout=15,
        ).raise_for_status()


def _library_options(library: dict, locale: dict, existing: dict | None = None) -> dict:
    options = copy.deepcopy(existing or {})
    options.update(
        {
            "EnableRealtimeMonitor": True,
            "EnableInternetProviders": True,
            "PreferredMetadataLanguage": locale["metadata_language"],
            "MetadataCountryCode": locale["metadata_country"],
        }
    )
    paths = options.setdefault("PathInfos", [])
    if not any(item.get("Path") == library["path"] for item in paths):
        paths.append({"Path": library["path"]})
    return options


def _configure_libraries(session: requests.Session, desired: dict, headers: dict) -> None:
    locale = desired["locale"]
    libraries = session.get(
        f"{API_BASE}/Library/VirtualFolders", headers=headers, timeout=15
    ).json()
    by_name = {library["Name"]: library for library in libraries}
    changed = False
    for wanted in desired["jellyfin"]["libraries"]:
        existing = by_name.get(wanted["name"])
        if existing is None:
            options = _library_options(wanted, locale)
            session.post(
                f"{API_BASE}/Library/VirtualFolders",
                params={
                    "name": wanted["name"],
                    "collectionType": wanted["collection_type"],
                    "refreshLibrary": "false",
                },
                headers=headers,
                json={"LibraryOptions": options},
                timeout=15,
            ).raise_for_status()
            changed = True
            continue

        before = existing["LibraryOptions"]
        options = _library_options(wanted, locale, before)
        managed = (
            "EnableRealtimeMonitor",
            "EnableInternetProviders",
            "PreferredMetadataLanguage",
            "MetadataCountryCode",
            "PathInfos",
        )
        if any(before.get(key) != options.get(key) for key in managed):
            session.post(
                f"{API_BASE}/Library/VirtualFolders/LibraryOptions",
                headers=headers,
                json={"Id": existing["ItemId"], "LibraryOptions": options},
                timeout=15,
            ).raise_for_status()
            changed = True
    if changed:
        session.post(f"{API_BASE}/Library/Refresh", headers=headers, timeout=15).raise_for_status()


def apply_jellyfin(desired: dict, env: Env) -> dict:
    session = requests.Session()
    public = session.get(f"{API_BASE}/System/Info/Public", timeout=15).json()
    if not public["StartupWizardCompleted"]:
        _setup_wizard(session, desired, env)

    auth = session.post(
        f"{API_BASE}/Users/AuthenticateByName",
        headers={"Authorization": AUTH_HEADER},
        json={"Username": env.admin_user, "Pw": env.admin_password},
        timeout=15,
    )
    if auth.status_code != 200:
        raise RuntimeError(
            f"Jellyfin admin login failed (HTTP {auth.status_code}); "
            "check NAH_ADMIN_USER/NAH_ADMIN_PASSWORD (Jellyfin password is first-boot only)"
        )
    headers = {"Authorization": f'MediaBrowser Token="{auth.json()["AccessToken"]}"'}
    _reconcile_server_settings(session, desired, headers)
    _configure_libraries(session, desired, headers)
    return {"base": API_BASE, "headers": headers}
