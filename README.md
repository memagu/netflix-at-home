<p align="center" justify="center">
    <img src="./assets/netflix-at-home.png">
</p>

# netflix-at-home

A preconfigured, config-as-code movie/TV stack: Jellyfin + Jellyfin Enhanced,
Seerr, Radarr/Sonarr/Prowlarr/qBittorrent, Bazarr. Images and the JE plugin are
pinned; runtime state lives in gitignored `data/`.

## Requirements

- Linux with Docker Engine + Compose v2 (rootful Podman works too). On Windows,
  use Docker Desktop with the WSL 2 backend, enable host networking under
  Settings → Resources → Network, and clone the repo inside WSL 2 (avoid SQLite
  config on Windows mounts).
- Free ports: 8080 (qBittorrent WebUI), 6881 (qBittorrent peers), 8096/5055
  (Jellyfin/Seerr), 7878, 8989, 9696, 6767 (admin apps).
- qBittorrent uses host networking for torrent performance, so its WebUI listens
  on all host interfaces — firewall it or change its bind address in qBittorrent.

## Quick start

```bash
install -m 600 .env.example .env
# edit .env: PUID/PGID, TZ, NAH_ADMIN_PASSWORD (reverse proxy/public mode optional)
docker compose up -d --build
docker compose wait provisioner  # exit 0 means apply + verify passed
```

Provisioning takes a couple of minutes on first boot (pulls, JE download,
Cloudflare solves). Don't open the Jellyfin setup wizard while it runs; wait for
`provisioner` to exit 0 (logs: `docker compose logs provisioner`). `seed` and
`provisioner` are one-shots. After config changes run
`docker compose run --rm provisioner apply` (it verifies automatically; `verify` is
also available read-only). Set credentials before first boot: arr/qBittorrent/
Bazarr credentials reconcile on apply; the Jellyfin admin password is
first-boot-only (reset `data/config/jellyfin` or change it in Jellyfin).

## Endpoints and credentials

| Service | Address |
| --- | --- |
| Jellyfin | `NAH_WATCH_URL` (default `http://localhost:8096`) |
| Seerr | `NAH_REQUESTS_URL` (default `http://localhost:5055`) |
| Radarr / Sonarr / Prowlarr / Bazarr | `NAH_ADMIN_BIND_ADDR` + ports 7878 / 8989 / 9696 / 6767 |
| qBittorrent | `NAH_QBIT_WEBUI_PORT` on all host interfaces (host network) |

Jellyfin admin, Radarr, Sonarr, Prowlarr, Bazarr and qBittorrent use
`NAH_ADMIN_USER` / `NAH_ADMIN_PASSWORD`. Seerr uses the Jellyfin account login.
Admin links inside Jellyfin Enhanced use `NAH_ADMIN_URL_BASE` + ports (default
`http://localhost`; set the LAN/VPN base you browse from). Set
`NAH_ADMIN_LOCAL_BYPASS=true` only if admin UIs stay on loopback/VPN and are
never proxied or bound to LAN — Servarr treats the whole LAN and Docker networks
as local.

## Configuration

- **`.env`** — deployment values; see `.env.example`. Prowlarr, FlareSolverr and
  qBittorrent all use the host's DNS; if your resolver blocks tracker domains,
  fix DNS on the host/router (or use a VPN, see issue #4).
  `NAH_PUBLIC_MODE=true` requires a strong non-default password.
- **`stack.toml`** — behaviour: locale/subtitle languages, JE pin and
  toggles, qBittorrent seed ratio (`1.2` then stop) and paths, Radarr/Sonarr
  roots and `HD+` quality profile (1080p+2160p, upgrades on), Prowlarr sync and
  indexers, Seerr auto-approve.
- Re-apply with `docker compose up -d --build` (or `docker compose run --rm provisioner apply`);
  verification runs automatically and `verify` is available read-only.

## Indexers, subtitles, playback

- 12 public indexers are seeded (incl. Nyaa.si for anime; no adult indexers).
  FlareSolverr handles Cloudflare-protected sites. Missing/failed indexers are
  retried briefly, then logged as warnings without failing apply. Add private
  trackers (e.g. Swedish/Nordic ones) manually in Prowlarr; re-apply never
  removes them.
- Bazarr has an EN and SV profile wired; add your OpenSubtitles.com account under
  Bazarr → Settings → Providers.
- Hardware transcoding is not provisioned; configure it in Jellyfin → Dashboard →
  Playback → Transcoding if clients cannot direct-play.

## Remote access and family

Only Jellyfin and Seerr belong behind your existing reverse proxy. Route
`watch.<domain>` → `http://127.0.0.1:8096` (websockets + `X-Forwarded-*`) and
`requests.<domain>` → `http://127.0.0.1:5055`; set `NAH_WATCH_URL`,
`NAH_REQUESTS_URL` to those exact URLs and `NAH_PUBLIC_MODE=true`. Keep admin
ports off the proxy and add the proxy IP to Jellyfin's Known Proxies if clients
appear as the proxy IP. `NAH_ADMIN_BIND_ADDR` defaults to `127.0.0.1`; use
`0.0.0.0` or a LAN IP for direct LAN access.

Create one Jellyfin account per household member; they sign in to Seerr with the
same credentials. Requests auto-approve, download, and show up in Jellyfin; JE
adds requests/search and download progress inside Jellyfin. Install Jellyfin
clients from [jellyfin.org/downloads](https://jellyfin.org/downloads/).

## Updates and development

Pull/update pinned image tags in `compose.yaml` and the JE pin in
`stack.toml`, then `docker compose pull && docker compose up -d --build`
and confirm `provisioner` exits 0. Back up `data/config/`, `data/media/`, `.env`,
and `stack.toml` (`data/downloads/` is transient). Provisioner tests: `cd
provisioner && uv run pytest && uv run ruff check .`.
