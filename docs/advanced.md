# Advanced guide

## Configuration files

- **`.env`** — required deployment config (copy `.env.example` to `.env`): `PUID`/`PGID`,
  `TZ`, host ports, bind addresses, browser URLs, admin credentials, `NAH_PUBLIC_MODE`,
  `NAH_ADMIN_LOCAL_BYPASS`. `.env.example` documents the defaults.
- **`stack.toml`** — behaviour applied by the provisioner: locale/subtitle languages,
  Jellyfin Enhanced pin and toggles, qBittorrent seed ratio (`1.2` -> stop) and paths,
  Radarr/Sonarr roots and `HD+` quality profile (1080p + 2160p, upgrades enabled),
  Prowlarr sync and indexers, Seerr auto-approve.

Change the timezone in `.env` (`TZ`) and apply with `docker compose up -d`.

After editing either file, run:

```bash
docker compose run --rm provisioner apply
```

`apply` verifies automatically; `docker compose run --rm provisioner verify` is
read-only. If credentials changed in `.env`, Radarr/Sonarr/Prowlarr/Bazarr/qBittorrent
are reconciled on apply; Jellyfin's admin password is first-boot-only (reset
`data/config/jellyfin` or change it in Jellyfin).

## Reverse proxy

Only Jellyfin and Seerr belong behind an existing reverse proxy. On the same host, set
`NAH_PUBLIC_BIND_ADDR=127.0.0.1` and route:

- `watch.<domain>` -> `http://<NAH_PUBLIC_BIND_ADDR>:<NAH_JELLYFIN_PORT>`
  (websockets + `X-Forwarded-*`)
- `requests.<domain>` -> `http://<NAH_PUBLIC_BIND_ADDR>:<NAH_SEERR_PORT>`

Set `NAH_WATCH_URL` and `NAH_REQUESTS_URL` to those exact public URLs and
`NAH_PUBLIC_MODE=true` (requires a non-default password of at least 12 characters).
Keep admin ports off the proxy. If clients appear as the proxy IP, add the proxy IP to
Jellyfin's Known Proxies. For direct LAN access, set `NAH_PUBLIC_BIND_ADDR` and
`NAH_ADMIN_BIND_ADDR` to `0.0.0.0` or a LAN IP.

## Admin apps on LAN or VPN

Radarr, Sonarr, Prowlarr and Bazarr bind `NAH_ADMIN_BIND_ADDR` (default `127.0.0.1`)
so they are reachable only on the server by default. To open them from another device:

- set `NAH_ADMIN_BIND_ADDR=0.0.0.0` (or a LAN/VPN IP) in `.env`;
- set `NAH_ADMIN_URL_BASE=http://<server-ip>` so Jellyfin Enhanced admin links work;
- rerun `docker compose up -d` (or `provisioner apply`).

`NAH_ADMIN_LOCAL_BYPASS=true` disables *arr login for local addresses. Enable it only
when admin UIs stay on loopback/VPN, are never proxied, `NAH_ADMIN_BIND_ADDR` is
loopback, and `NAH_PUBLIC_MODE=false`: Servarr treats the whole LAN and Docker networks
as local.

## Indexers and DNS

- Public indexers included in `stack.toml` are seeded on first apply (incl. Nyaa.si;
  no adult indexers). FlareSolverr handles Cloudflare-protected sites.
- Missing or failed indexers are retried briefly, then logged as warnings without
  failing apply/verify. Add private trackers manually in Prowlarr; re-apply never
  removes them.
- Prowlarr, FlareSolverr and qBittorrent use the host's DNS. If your resolver blocks
  tracker domains, fix DNS on the host/router or use a VPN (issue #4).

## Subtitles and playback

- Bazarr has EN and SV subtitle profiles wired. Add your OpenSubtitles.com account
  under Bazarr -> Settings -> Providers.
- Hardware transcoding is not provisioned; follow the Jellyfin links in the main
  README.

## Updates and backups

- Update pinned image tags in `compose.yaml` and the JE pin in `stack.toml`, then run
  `docker compose pull && docker compose up -d --build`; confirm `provisioner` exits 0.
- Back up `data/config/`, `data/media/`, `.env`, and `stack.toml` (`data/downloads/` is
  transient). `data/` is gitignored runtime state.
- Reset everything (destructive): `docker compose down` and remove `data/`.

## Troubleshooting

- **Docker/Podman or Compose missing:** check `docker compose version` (or
  `podman compose version`); install the linked tool and start Docker Desktop/Engine.
- **Can't connect from a TV/phone:** set `NAH_PUBLIC_BIND_ADDR=0.0.0.0` and replace
  `localhost` in `NAH_WATCH_URL` / `NAH_REQUESTS_URL` with the server's LAN IP, then run
  `docker compose up -d --build`. Allow the ports in your firewall.
- **Port already in use:** change the matching `NAH_*_PORT` in `.env`; if it is Jellyfin
  or Seerr, also update `NAH_WATCH_URL` / `NAH_REQUESTS_URL`, then run
  `docker compose up -d --build`.
- **Subtitles missing:** add your OpenSubtitles.com account in Bazarr.
- **Tracker/indexer warnings:** usually host DNS or network blocking trackers; see the
  DNS section above.

## Development

Provisioner source lives in `provisioner/` (flat package, tests in
`provisioner/tests/`). Run checks with:

```bash
cd provisioner && uv run pytest && uv run ruff check .
```
