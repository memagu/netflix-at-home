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
- Free ports: 6881, 6767, 7878, 8080, 8096, 8989, 9696, 5055.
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
- Install a [Jellyfin client](https://jellyfin.org/downloads/) and connect to `http://localhost:8096`.

### Endpoints

| Service | Default URL | Notes |
| --- | --- | --- |
| Jellyfin | `http://localhost:8096` | Media server; `NAH_WATCH_URL` sets public URL |
| Seerr | `http://localhost:5055` | Requests; `NAH_REQUESTS_URL` sets public URL |
| Radarr / Sonarr | `:7878` / `:8989` | Movies / TV |
| Prowlarr / Bazarr | `:9696` / `:6767` | Indexers / subtitles |
| qBittorrent | `http://localhost:8080` | Host network; WebUI on all interfaces, peers 6881 |

Jellyfin/Seerr bind `NAH_PUBLIC_BIND_ADDR`; arr apps `NAH_ADMIN_BIND_ADDR` (default `127.0.0.1`).
Firewall or restrict qBittorrent's WebUI.

### Credentials

- Shared admin: `NAH_ADMIN_USER` / `NAH_ADMIN_PASSWORD` (default `admin` / `change-this-password`)
  for Jellyfin, Radarr, Sonarr, Prowlarr, Bazarr and qBittorrent.
- Seerr uses the Jellyfin login; create one Jellyfin user per household member.
- JE admin links use `NAH_ADMIN_URL_BASE` + ports.
- `NAH_ADMIN_LOCAL_BYPASS=true` only with loopback bind, no proxy, `NAH_PUBLIC_MODE=false`;
  Servarr treats LAN and Docker networks as local.

## Configuration

| File | Purpose |
| --- | --- |
| `.env` | Deployment: PUID/PGID, TZ, ports, URLs, credentials (see `.env.example`). |
| `stack.toml` | Behaviour: locale/subtitles, JE pin/toggles, qBittorrent seed ratio `1.2` -> stop, Radarr/Sonarr roots + `HD+` (1080p+2160p upgrades), Prowlarr indexers, Seerr auto-approve. |

- **Indexers:** 12 public indexers seeded (incl. Nyaa.si; no adult). FlareSolverr handles
  Cloudflare; missing/failed indexers warn without failing apply. Add private trackers
  manually; re-apply never removes them.
- **DNS:** Prowlarr, FlareSolverr and qBittorrent use host DNS; fix blocked tracker
  domains on host/router or use a VPN (issue #4).
- **Subtitles:** Bazarr has EN/SV profiles; add OpenSubtitles.com under Bazarr -> Settings -> Providers.
- **Transcoding:** not provisioned; configure in Jellyfin -> Dashboard -> Playback -> Transcoding.
- **Family:** requests auto-approve and appear in Jellyfin; JE adds search, requests and download progress.
- **Reverse proxy:** only Jellyfin and Seerr are public. Route `watch.<domain>` -> `http://127.0.0.1:8096`
  (websockets + `X-Forwarded-*`) and `requests.<domain>` -> `http://127.0.0.1:5055`; set `NAH_WATCH_URL`,
  `NAH_REQUESTS_URL`, `NAH_PUBLIC_MODE=true` (strong non-default password required). Keep admin ports
  off the proxy; add the proxy IP to Jellyfin Known Proxies. For LAN access set
  `NAH_PUBLIC_BIND_ADDR` / `NAH_ADMIN_BIND_ADDR` to `0.0.0.0` or a LAN IP.

## Maintenance

- Update image tags in `compose.yaml` and the JE pin in `stack.toml`; run
  `docker compose pull && docker compose up -d --build` and confirm `provisioner` exits 0.
- Back up `data/config/`, `data/media/`, `.env`, `stack.toml` (`data/downloads/` is transient).
- Tests: `cd provisioner && uv run pytest && uv run ruff check .`.
