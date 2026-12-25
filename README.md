<p align="center" justify="center">
    <img src="./assets/netflix-at-home.png">
</p>

# netflix-at-home

Preconfigured, config-as-code movie/TV stack: Jellyfin + Jellyfin Enhanced,
Seerr, Radarr, Sonarr, Prowlarr, qBittorrent, Bazarr. Pinned images/plugin;
runtime state lives in gitignored `data/`.

## Prerequisites

- Linux, Docker Engine + Compose v2 (rootful Podman works). Windows: Docker Desktop
  WSL 2 backend, host networking enabled (Settings -> Resources -> Network), repo in WSL 2.
- Host ports and bind addresses: configure in `.env` (defaults in `.env.example`).
- qBittorrent uses host networking; its WebUI listens on all interfaces.

## Usage

```bash
cp .env.example .env            # set PUID/PGID, TZ, NAH_ADMIN_PASSWORD
docker compose up -d --build
docker compose wait provisioner # exit 0 = apply + verify passed
```

- First boot takes a few minutes (pulls, JE download, Cloudflare solves); don't open
  the Jellyfin setup wizard while it runs.
- Re-apply: `docker compose run --rm provisioner apply` (`verify` is read-only).
- Set credentials first: arr/qBittorrent/Bazarr reconcile on apply; Jellyfin's password
  is first-boot-only (reset `data/config/jellyfin` or change it in Jellyfin).
- Install a [Jellyfin client](https://jellyfin.org/downloads/) and connect to `NAH_WATCH_URL`.

### Endpoints

| Service | Address | Notes |
| --- | --- | --- |
| Jellyfin | `NAH_PUBLIC_BIND_ADDR`:`NAH_JELLYFIN_PORT` | Media server; public URL `NAH_WATCH_URL` |
| Seerr | `NAH_PUBLIC_BIND_ADDR`:`NAH_SEERR_PORT` | Requests; public URL `NAH_REQUESTS_URL` |
| Radarr | `NAH_ADMIN_BIND_ADDR`:`NAH_RADARR_PORT` | Movies |
| Sonarr | `NAH_ADMIN_BIND_ADDR`:`NAH_SONARR_PORT` | TV shows |
| Prowlarr | `NAH_ADMIN_BIND_ADDR`:`NAH_PROWLARR_PORT` | Indexers |
| Bazarr | `NAH_ADMIN_BIND_ADDR`:`NAH_BAZARR_PORT` | Subtitles |
| qBittorrent | all interfaces:`NAH_QBIT_WEBUI_PORT` | Host network; peers `NAH_QBIT_TORRENT_PORT` |

Firewall or restrict qBittorrent's WebUI.

### Credentials

- Shared admin: `NAH_ADMIN_USER` / `NAH_ADMIN_PASSWORD` (defaults in `.env.example`)
  for Jellyfin, Radarr, Sonarr, Prowlarr, Bazarr and qBittorrent.
- Seerr uses the Jellyfin login; create one Jellyfin user per household member.
- JE admin links use `NAH_ADMIN_URL_BASE` + ports.
- `NAH_ADMIN_LOCAL_BYPASS=true` only with loopback bind, no proxy, `NAH_PUBLIC_MODE=false`;
  Servarr treats LAN and Docker networks as local.

## Configuration

| File | Purpose |
| --- | --- |
| `.env` | Required deployment config: PUID/PGID, TZ, ports, bind addresses, URLs, credentials. Copy `.env.example` and adjust. |
| `stack.toml` | Behaviour: locale/subtitles, JE pin/toggles, qBittorrent seeding and paths, Radarr/Sonarr roots and quality profile, Prowlarr indexers, Seerr auto-approve. |

- **Indexers:** Public indexers seeded (incl. Nyaa.si; no adult). FlareSolverr handles
  Cloudflare; missing/failed indexers warn without failing apply. Add private trackers
  manually; re-apply never removes them.
- **DNS:** Prowlarr, FlareSolverr and qBittorrent use host DNS; fix blocked tracker
  domains on host/router or use a VPN (issue #4).
- **Subtitles:** Bazarr has EN/SV profiles; add OpenSubtitles.com under Bazarr -> Settings -> Providers.
- **Transcoding:** not provisioned; configure in Jellyfin -> Dashboard -> Playback -> Transcoding.
- **Family:** requests auto-approve and appear in Jellyfin; JE adds search, requests and download progress.
- **Reverse proxy:** only Jellyfin and Seerr are public. Route `watch.<domain>` ->
  `http://<NAH_PUBLIC_BIND_ADDR>:<NAH_JELLYFIN_PORT>` (websockets + `X-Forwarded-*`) and
  `requests.<domain>` -> `http://<NAH_PUBLIC_BIND_ADDR>:<NAH_SEERR_PORT>`; set
  `NAH_WATCH_URL`, `NAH_REQUESTS_URL`, `NAH_PUBLIC_MODE=true` (strong non-default password
  required). Keep admin ports off the proxy; add the proxy IP to Jellyfin Known Proxies.
  For LAN access set `NAH_PUBLIC_BIND_ADDR` / `NAH_ADMIN_BIND_ADDR` to `0.0.0.0` or a LAN IP.

## Maintenance

- Update image tags in `compose.yaml` and the JE pin in `stack.toml`; run
  `docker compose pull && docker compose up -d --build` and confirm `provisioner` exits 0.
- Back up `data/config/`, `data/media/`, `.env`, `stack.toml` (`data/downloads/` is transient).
- Tests: `cd provisioner && uv run pytest && uv run ruff check .`.
