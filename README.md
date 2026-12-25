<p align="center" justify="center">
    <img src="./netflix-at-home.png">
</p>

# netflix-at-home

A preconfigured, config-as-code movie/TV stack for a Linux homelab:

- **Jellyfin** + **Jellyfin Enhanced** — streaming and in-Jellyfin requests
- **Seerr** (formerly Jellyseerr) — request portal for family accounts
- **Radarr / Sonarr / Prowlarr / qBittorrent** — automatic search, download, import
- **Bazarr** — subtitles (English + Swedish profile)

All images and the Jellyfin Enhanced plugin are pinned. The provisioner wires the
stack together on first boot; runtime databases and configs live in gitignored
`config/`, so nothing app-managed is committed.

## Requirements

- Linux host with Docker Engine + Compose v2, or **rootful** Podman with the
  compose provider.
- Ports 8080 (qBittorrent WebUI; host network), 8096 (Jellyfin), 5055 (Seerr), and
  the localhost-only admin ports must be free.
- A media disk mounted at `./media` (or leave the defaults).

Known caveats:
- **Windows/macOS** are not supported (qBittorrent uses host networking; Seerr's
  SQLite config must not sit on an SMB mount).
- **Rootless Podman** works, but the seed step's `chown` maps to subordinate UIDs
  on the host; use rootful Podman or adjust PUID/PGID and file ownership yourself.
- VPN/gluetun and automatic LRU eviction are not implemented yet.

## Quick start

```bash
cp .env.example .env
# edit .env: PUID/PGID, passwords, and your reverse-proxy URLs (see below)
docker compose up -d --build
docker compose wait provision
docker compose ps -a provision   # should say exited 0
```

`provision` starts right after `seed`, configures Jellyfin first, then the rest
of the stack, and runs verification at the end (`apply: ok`; exit 0). Don't open
the Jellyfin setup wizard while it is running — wait for `provision` to exit 0.
If you already created a wizard admin manually, either reset `config/jellyfin`
or set `NAH_ADMIN_USER`/`NAH_ADMIN_PASSWORD` to that account.

The `seed` and `provision` containers are one-shots: `seed` prepares runtime
directories, qBittorrent credentials, and the pinned Jellyfin Enhanced plugin;
`provision` polls the apps and applies the API wiring. First boot takes a couple
of minutes (image pulls, JE download, Prowlarr Cloudflare solves). Re-run
`docker compose up -d --build` or `docker compose run --rm provision apply` after
changing config; `docker compose run --rm provision verify` is an optional
read-only check.

## Endpoints

Public browser URLs (use the `.env` values / reverse proxy below):

| Service | URL |
| --- | --- |
| Jellyfin | `NAH_WATCH_URL` (default `http://localhost:8096`) |
| Seerr requests | `NAH_REQUESTS_URL` (default `http://localhost:5055`) |

Admin UIs bind to `NAH_ADMIN_BIND_ADDR` (default `127.0.0.1`):

| Service | Port |
| --- | --- |
| qBittorrent | `NAH_QBIT_WEBUI_PORT` (default 8080, host network) |
| Radarr | 7878 |
| Sonarr | 8989 |
| Prowlarr | 9696 |
| Bazarr | 6767 |

First-boot credentials come from `.env`: Jellyfin admin, Radarr, Sonarr,
Prowlarr and qBittorrent all use the single `NAH_ADMIN_USER` /
`NAH_ADMIN_PASSWORD` pair. Seerr uses the Jellyfin account login. Bazarr has no
UI login by default — keep it on localhost. Change the defaults before exposing
anything.

Admin links in Jellyfin Enhanced use `NAH_ADMIN_URL_BASE` plus the configured
admin ports (defaults to `http://localhost`, e.g. `http://localhost:8989` for
Sonarr). Change it to the LAN/VPN address you use to reach admin UIs from your
browser; server-to-server calls always stay on the Docker service names.

By default the *arr apps require Forms login from every address. If admin UIs
stay on loopback/VPN only (`NAH_ADMIN_BIND_ADDR=127.0.0.1`, not proxied), you can
set `NAH_ADMIN_LOCAL_BYPASS=true` to skip their login from local addresses. Note
Servarr counts the whole LAN and Docker networks as local, and requires Allowed
Hosts (set automatically to `<app>,localhost,127.0.0.1`). Never combine this with
LAN binding or a proxy in front of the admin apps, because requests via a
same-host proxy also look local.

## Remote access (existing reverse proxy)

Only Jellyfin and Seerr are meant to be public; keep admin services off the
public proxy. The stack does not include its own proxy. Add two routes pointing
at the host:

- `watch.<domain>` → `http://127.0.0.1:8096` (Jellyfin; websocket upgrade and
  `X-Forwarded-For/Proto` headers required)
- `requests.<domain>` → `http://127.0.0.1:5055` (Seerr)

Set `NAH_WATCH_URL=https://watch.<domain>` and `NAH_REQUESTS_URL=https://requests.<domain>`
in `.env`, and set `NAH_PUBLIC_MODE=true`. Provisioning refuses default passwords in
public mode. `NAH_PUBLIC_BIND_ADDR` defaults to `0.0.0.0`; set it to `127.0.0.1` if
your proxy runs on the same host.

## Family onboarding

1. After the first apply, open Jellyfin and create one account per household
   member (Dashboard → Users). They sign in to Seerr with the same Jellyfin
   credentials.
2. In Jellyfin, requests are also available from search/detail pages and the
   **Requests** tab (Jellyfin Enhanced, auto-enabled by provisioning). Seerr
   remains available as fallback.
3. Seerr auto-approves requests by default (`auto_approve = true` in
   `stack/desired.toml`); Radarr/Sonarr pick the best available release and
   Jellyfin shows the item when imported. Request/download progress appears in
   Seerr and in the JE Requests tab.

## Configuration

- **`.env`** — deployment only: standard `PUID`/`PGID`/`TZ`, bind addresses,
  host ports, public URLs, `NAH_ADMIN_USER`/`NAH_ADMIN_PASSWORD`,
  `NAH_ADMIN_LOCAL_BYPASS`, optional fixed `NAH_SEERR_API_KEY`,
  `NAH_PUBLIC_MODE`, and `NAH_DNS_PRIMARY`/`NAH_DNS_SECONDARY` for Prowlarr/FlareSolverr
  (defaults `1.1.1.1`/`9.9.9.9`; many ISP resolvers block torrent sites — note
  qBittorrent uses host networking and therefore the host's DNS).
- **`stack/desired.toml`** — non-secret behaviour:
  - locale/metadata country and subtitle languages
  - Jellyfin server/library settings and Jellyfin Enhanced pin + toggles
  - qBittorrent save/temp paths, seed ratio/action (`1.2` + stop, matching old
    config, or `-1` for no limit, `0` to stop immediately), `*.lnk` block,
    categories
  - Radarr/Sonarr root folders, download-client remove-completed/failed flags,
    and quality profile name
  - Prowlarr app sync and indexers (YAML `id` or native schema `name`; `solver =
    true` tags Cloudflare-protected indexers for FlareSolverr)
  - Seerr title, auto-approve, 4K/advanced-request toggles

Quality: provisioning creates a custom **`HD+`** profile (all 1080p + 2160p
qualities, upgrades enabled) ported from the old setup and selects it in Seerr.
Stock `Ultra-HD`/`HD-1080p` profiles are single-tier.

Jellyfin hardware acceleration is `none` by default: let clients direct-play 4K
(a GTX 1070 lacks 10-bit HEVC NVENC; client decode is preferable). Enable
NVENC/VAAPI later if you need transcoding for non-4K-capable clients.

## Subtitles

Bazarr is wired to Radarr/Sonarr with an **EN and SV** profile, but subtitle
providers need your own account. Add e.g. `OpenSubtitles.com` in Bazarr →
Settings → Providers and enable it.

## Indexers

Provisioning seeds the indexers in `stack/desired.toml` (The Pirate Bay, 1337x,
EZTV, KickassTorrents, LimeTorrents, TorrentDownloads, TorrentDownload,
TorrentsCSV, ExtraTorrent.st, Uindex, Nyaa.si for anime, Knaben) and configures a
FlareSolverr indexer proxy with tag `solver` for Cloudflare-protected ones.
Seeding is **best effort**: failed/slow indexer tests log a warning and never
abort the stack. Cloudflare-protected ones can take 15–60 s each (the provisioner
waits up to 180 s and treats server-created indexers as success after a timeout).
Internet Archive is omitted because archive.org currently drops Prowlarr's User
Agent (upstream Prowlarr/Indexers#1178); RuTracker is omitted because automated
login hits an image captcha. Indexers you add manually in Prowlarr are left
untouched on re-apply.

## Updates and backups

- Edit the pinned image tags in `compose.yaml` / JE pin in `stack/desired.toml`.
- Run `docker compose pull && docker compose up -d --build`, then
  `docker compose run --rm provision verify`.
- Back up `config/` and `stack/desired.toml`; runtime databases are app-managed
  and not in git.

## Development

Provisioner code is Python 3.13 managed with `uv` (in `stack/provision`):

```bash
cd stack/provision
uv run pytest
```

Compose validation: `docker compose config -q` (and `podman compose config -q`).
