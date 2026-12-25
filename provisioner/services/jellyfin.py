"""Jellyfin wizard, server settings and libraries."""

from __future__ import annotations

import copy

import requests

from ..config import Env

AUTH_HEADER = (
    'MediaBrowser Client="netflix-at-home-provisioner", '
    'Device="provisioner", DeviceId="provisioner", Version="1.0"'
)


def expected_server(desired: dict) -> dict:
    locale = desired["locale"]
    return {
        "ServerName": desired["jellyfin"]["server_name"],
        "UICulture": locale["ui_language"],
        "MetadataCountryCode": locale["metadata_country"],
        "PreferredMetadataLanguage": locale["metadata_language"],
    }


def expected_network(desired: dict) -> dict:
    return {
        "EnableRemoteAccess": desired["jellyfin"]["remote_access"],
        "EnableUPnP": desired["jellyfin"]["auto_port_mapping"],
    }


def authenticate(env: Env) -> dict[str, str]:
    response = requests.post(
        f"{env.services.jellyfin.root_url}/Users/AuthenticateByName",
        headers={"Authorization": AUTH_HEADER},
        json={"Username": env.admin_user, "Pw": env.admin_password},
        timeout=15,
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"Jellyfin admin login failed (HTTP {response.status_code}); "
            "check NAH_ADMIN_USER/NAH_ADMIN_PASSWORD (Jellyfin password is first-boot only)"
        )
    return {"Authorization": f'MediaBrowser Token="{response.json()["AccessToken"]}"'}


def _setup_wizard(session: requests.Session, desired: dict, env: Env) -> None:
    jellyfin = desired["jellyfin"]
    session.post(
        f"{env.services.jellyfin.root_url}/Startup/Configuration",
        json=expected_server(desired),
        timeout=15,
    ).raise_for_status()

    existing_admin = session.post(
        f"{env.services.jellyfin.root_url}/Users/AuthenticateByName",
        headers={"Authorization": AUTH_HEADER},
        json={"Username": env.admin_user, "Pw": env.admin_password},
        timeout=15,
    )
    if existing_admin.status_code != 200:
        session.get(f"{env.services.jellyfin.root_url}/Startup/User", timeout=15)
        user = session.post(
            f"{env.services.jellyfin.root_url}/Startup/User",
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
        f"{env.services.jellyfin.root_url}/Startup/RemoteAccess",
        json={
            "EnableRemoteAccess": jellyfin["remote_access"],
            "EnableAutomaticPortMapping": jellyfin["auto_port_mapping"],
        },
        timeout=15,
    ).raise_for_status()
    session.post(
        f"{env.services.jellyfin.root_url}/Startup/Complete", timeout=15
    ).raise_for_status()


def _reconcile_server_settings(
    session: requests.Session, desired: dict, env: Env, headers: dict
) -> None:
    config = session.get(
        f"{env.services.jellyfin.root_url}/System/Configuration", headers=headers, timeout=15
    ).json()
    wanted = expected_server(desired)
    if any(config.get(key) != value for key, value in wanted.items()):
        config.update(wanted)
        session.post(
            f"{env.services.jellyfin.root_url}/System/Configuration",
            headers=headers,
            json=config,
            timeout=15,
        ).raise_for_status()

    network = session.get(
        f"{env.services.jellyfin.root_url}/System/Configuration/network",
        headers=headers,
        timeout=15,
    ).json()
    wanted_network = expected_network(desired)
    if any(network.get(key) != value for key, value in wanted_network.items()):
        network.update(wanted_network)
        session.post(
            f"{env.services.jellyfin.root_url}/System/Configuration/network",
            headers=headers,
            json=network,
            timeout=15,
        ).raise_for_status()


def _library_options(library: dict, desired: dict, existing: dict | None = None) -> dict:
    locale = desired["locale"]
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


def _configure_libraries(session: requests.Session, desired: dict, env: Env, headers: dict) -> None:
    libraries = session.get(
        f"{env.services.jellyfin.root_url}/Library/VirtualFolders", headers=headers, timeout=15
    ).json()
    by_name = {library["Name"]: library for library in libraries}
    changed = False
    for wanted in desired["jellyfin"]["libraries"]:
        existing = by_name.get(wanted["name"])
        if existing is None:
            session.post(
                f"{env.services.jellyfin.root_url}/Library/VirtualFolders",
                params={
                    "name": wanted["name"],
                    "collectionType": wanted["collection_type"],
                    "refreshLibrary": "false",
                },
                headers=headers,
                json={"LibraryOptions": _library_options(wanted, desired)},
                timeout=15,
            ).raise_for_status()
            changed = True
            continue

        before = existing["LibraryOptions"]
        options = _library_options(wanted, desired, before)
        if options != before:
            session.post(
                f"{env.services.jellyfin.root_url}/Library/VirtualFolders/LibraryOptions",
                headers=headers,
                json={"Id": existing["ItemId"], "LibraryOptions": options},
                timeout=15,
            ).raise_for_status()
            changed = True
    if changed:
        session.post(
            f"{env.services.jellyfin.root_url}/Library/Refresh", headers=headers, timeout=15
        ).raise_for_status()


def apply(desired: dict, env: Env) -> dict:
    session = requests.Session()
    public = session.get(f"{env.services.jellyfin.root_url}/System/Info/Public", timeout=15).json()
    if not public["StartupWizardCompleted"]:
        _setup_wizard(session, desired, env)
    headers = authenticate(env)
    _reconcile_server_settings(session, desired, env, headers)
    _configure_libraries(session, desired, env, headers)
    return {"base": env.services.jellyfin.root_url, "headers": headers}


def verify(desired: dict, env: Env) -> list[str]:
    failures: list[str] = []
    headers = authenticate(env)
    libraries = requests.get(
        f"{env.services.jellyfin.root_url}/Library/VirtualFolders", headers=headers, timeout=15
    ).json()
    by_name = {library["Name"]: library for library in libraries}
    for wanted in desired["jellyfin"]["libraries"]:
        current = by_name.get(wanted["name"])
        if current is None or wanted["path"] not in current.get("Locations", []):
            failures.append(f"jellyfin: library {wanted['name']} missing at {wanted['path']}")
            continue
        options = current.get("LibraryOptions", {})
        expected = _library_options(wanted, desired)
        for key in (
            "EnableRealtimeMonitor",
            "EnableInternetProviders",
            "PreferredMetadataLanguage",
            "MetadataCountryCode",
        ):
            if options.get(key) != expected[key]:
                failures.append(f"jellyfin: library {wanted['name']} {key} differs")

    server_config = requests.get(
        f"{env.services.jellyfin.root_url}/System/Configuration", headers=headers, timeout=15
    ).json()
    if any(server_config.get(key) != value for key, value in expected_server(desired).items()):
        failures.append("jellyfin: server name/locale differs from desired state")
    network = requests.get(
        f"{env.services.jellyfin.root_url}/System/Configuration/network",
        headers=headers,
        timeout=15,
    ).json()
    if any(network.get(key) != value for key, value in expected_network(desired).items()):
        failures.append("jellyfin: network settings differ from desired state")
    return failures
