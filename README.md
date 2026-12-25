<p align="center" justify="center">
    <img src="./assets/netflix-at-home.png">
</p>

# netflix-at-home

A preconfigured home movie/TV stack built on [Jellyfin](https://jellyfin.org/) +
[Jellyfin Enhanced](https://github.com/n00bcodr/Jellyfin-Enhanced),
[Seerr](https://github.com/seerr-team/seerr), the [*arr stack](https://wiki.servarr.com/)
(Radarr, Sonarr, Prowlarr), [qBittorrent](https://www.qbittorrent.org/) and
[Bazarr](https://www.bazarr.media/). Request a movie or show and it downloads,
organizes, and appears in Jellyfin.

## Prerequisites

- Linux, or Windows with [Docker Desktop and WSL 2](https://docs.docker.com/desktop/features/wsl/).
  On Windows, enable host networking under Settings -> Resources -> Network, and run
  the commands below from your WSL terminal (clone inside WSL, not `/mnt/c`).
- [Docker Engine + Compose v2](https://docs.docker.com/engine/install/) or rootful
  [Podman](https://podman.io/docs/installation) with a compose provider. `./setup`
  checks for these and tells you what is missing.
- To watch from a TV/phone, know this computer's LAN IP (Linux: `hostname -I`;
  Windows: `ipconfig`, IPv4 Address).
- qBittorrent uses host networking and its WebUI listens on all network interfaces.
  Setup generates a strong password for it; don't forward its port on your router.

## Installation

1. Clone this repository and enter the folder:

   ```bash
   git clone https://github.com/memagu/netflix-at-home.git
   cd netflix-at-home
   ```

2. Run the setup script:

   ```bash
   ./setup
   ```

   It asks whether phones/TVs on your local network should connect, lets you enter an
   admin password (or generates one), writes `.env`, starts the stack and waits for
   first-time provisioning. First boot takes a few minutes.

3. Open the Jellyfin URL printed by setup and log in with the admin credentials it
   printed (also saved in `.env`).

4. Install a [Jellyfin client](https://jellyfin.org/downloads/) on your phone, TV or
   computer and connect it to the same Jellyfin URL.

5. Request movies and shows from Seerr (URL printed by setup) or from Jellyfin search
   via Jellyfin Enhanced. Requests are auto-approved, download, and appear in Jellyfin.

6. Create one Jellyfin user per household member in Jellyfin -> Dashboard -> Users.
   They sign in to Seerr with the same account.

### Everyday use

- **Web endpoints:** Jellyfin is `NAH_WATCH_URL`, Seerr is `NAH_REQUESTS_URL`; admin apps
  (Radarr, Sonarr, Prowlarr, Bazarr) are on this computer only at the ports in `.env`.
  qBittorrent's WebUI uses `NAH_QBIT_WEBUI_PORT` on all interfaces.
- **Credentials:** `NAH_ADMIN_USER` / `NAH_ADMIN_PASSWORD` in `.env` work for Jellyfin,
  Radarr, Sonarr, Prowlarr, Bazarr and qBittorrent; Seerr uses the Jellyfin login.
  Run `cat .env` to see them again.
- **Commands:** stop with `docker compose down`, start with `docker compose up -d`,
  re-apply settings with `docker compose run --rm provisioner apply`.
- **Timezone:** change `TZ` in `.env` if needed, then run `docker compose up -d`.
- Using Podman? Use `podman compose` for the same commands.

## Optional setup

- **Subtitles:** create an account at [OpenSubtitles.com](https://www.opensubtitles.com/),
  then add it in Bazarr -> Settings -> Providers.
- **Hardware acceleration:** if clients cannot direct-play, configure it in Jellyfin ->
  Dashboard -> Playback -> Transcoding:
  - [Linux AMD GPU](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/amd#linux-setups)
  - [Linux Nvidia GPU](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/nvidia#linux-setups)
  - [Windows AMD GPU](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/amd#windows-setups)
  - [Windows Nvidia GPU](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/nvidia#windows-setups)
  - [Other platforms and general guide](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/)
- **Private trackers, LAN admin access, reverse proxy, customization:** see
  [docs/advanced.md](docs/advanced.md).

## Troubleshooting

- **`./setup` reports Docker/Podman or Compose missing:** install the linked tool,
  start Docker Desktop/Engine if prompted, then rerun `./setup`.
- **Can't connect from a TV/phone:** run `./setup` again and choose LAN access; use the
  URL with your computer's LAN IP, not `localhost`, and allow the ports in your firewall.
- **First setup failed:** check `docker compose logs provisioner`, fix the issue, then
  rerun `./setup` (it reuses `.env`) or `docker compose run --rm provisioner apply`.
- **Port already in use:** change the matching `NAH_*_PORT` in `.env`; if it is Jellyfin
  or Seerr, also update `NAH_WATCH_URL` / `NAH_REQUESTS_URL`, then re-apply.
- **Subtitles missing:** add your OpenSubtitles.com account in Bazarr.
- **Tracker/indexer warnings:** usually host DNS or network blocking trackers; see
  [docs/advanced.md](docs/advanced.md).

## Advanced and development

Reverse proxy, admin LAN access, `stack.toml` reference, indexers/DNS, backups, updates
and tests: [docs/advanced.md](docs/advanced.md).
