"""Read-only checks for seeded and wired state."""

from __future__ import annotations

from . import je_plugin
from .config import CONFIG_DIR, DOWNLOADS_DIR, MEDIA_DIR, Env, runtime_dirs
from .services import arr, bazarr, jellyfin, jellyfin_enhanced, prowlarr, qbittorrent, seerr


def verify_static(
    desired: dict,
    env: Env,
    config_dir=CONFIG_DIR,
    downloads_dir=DOWNLOADS_DIR,
    media_dir=MEDIA_DIR,
) -> list[str]:
    from . import qbit_config

    failures = [
        f"missing runtime directory: {path}"
        for path in runtime_dirs(config_dir, downloads_dir, media_dir)
        if not path.is_dir()
    ]
    qbit_conf = qbit_config.config_path(config_dir)
    if not qbit_config.credentials_match(qbit_conf, env.admin_user, env.admin_password):
        failures.append("qBittorrent WebUI credentials missing or do not match environment")
    je = desired["jellyfin_enhanced"]
    if je["enabled"] and not je_plugin.installed(config_dir / "jellyfin", je):
        failures.append(f"Jellyfin Enhanced {je['version']} is not installed")
    return failures


def verify(desired: dict, env: Env) -> tuple[list[str], list[str]]:
    failures = verify_static(desired, env)
    warnings: list[str] = []
    checks = (
        ("qBittorrent", qbittorrent.verify),
        ("Radarr/Sonarr", arr.verify),
        ("prowlarr", prowlarr.verify),
        ("jellyfin", jellyfin.verify),
        ("jellyfin_enhanced", jellyfin_enhanced.verify),
        ("seerr", seerr.verify),
        ("bazarr", bazarr.verify),
    )
    for label, check in checks:
        try:
            failures.extend(check(desired, env))
        except Exception as exc:  # noqa: BLE001 - report each service failure
            failures.append(f"{label}: {exc}")
    try:
        warnings.extend(prowlarr.indexer_warnings(desired, env))
    except Exception as exc:  # noqa: BLE001 - indexers are best-effort
        warnings.append(f"prowlarr indexer check: {exc}")
    return failures, warnings
