<p align="center" justify="center">
    <img src="./assets/netflix-at-home.png">
</p>

# netflix-at-home

A preconfigured Docker-based [Jellyfin](https://jellyfin.org/) +
[Jellyfin Enhanced](https://github.com/n00bcodr/Jellyfin-Enhanced),
[Seerr](https://github.com/seerr-team/seerr), [*arr stack](https://wiki.servarr.com/)
(Radarr, Sonarr, Prowlarr), [qBittorrent](https://www.qbittorrent.org/) and
[Bazarr](https://www.bazarr.media/) setup for movies and TV.

## Prerequisites

- Linux, or Windows with [Docker Desktop and WSL 2](https://docs.docker.com/desktop/features/wsl/)
  (enable host networking under Settings -> Resources -> Network; clone inside WSL, not `/mnt/c`).
- [Docker Engine + Compose v2](https://docs.docker.com/engine/install/) or rootful
  [Podman](https://podman.io/docs/installation) with a compose provider.
- qBittorrent's WebUI listens on all network interfaces; set a strong password in
  `.env` and don't forward its port on your router.

## Installation

1. Clone and enter the repo:

   ```bash
   git clone https://github.com/memagu/netflix-at-home.git
   cd netflix-at-home
   ```

2. Copy the example config and open `.env` in an editor:

   ```bash
   cp .env.example .env
   ```

   - Set `NAH_ADMIN_PASSWORD` (strong password recommended, 12+ characters; `openssl rand -hex 16` prints one).
   - TV/phone: replace `localhost` in `NAH_WATCH_URL` and `NAH_REQUESTS_URL` with your
     computer's LAN IP (`hostname -I` on Linux, `ipconfig` on Windows).
     Local-only: keep `localhost` URLs and set `NAH_PUBLIC_BIND_ADDR=127.0.0.1`.
   - Optional: `TZ`, and `PUID`/`PGID` (Linux: `id -u`, `id -g`).

3. Start the stack and wait for first setup:

   ```bash
   docker compose up -d --build
   docker compose logs -f provisioner
   docker compose wait provisioner
   ```

   First setup takes a few minutes; logs show progress and `wait` exits 0 when ready.
   Don't open the Jellyfin setup wizard while it runs.

4. Open Jellyfin at `NAH_WATCH_URL` and log in with `NAH_ADMIN_USER` /
   `NAH_ADMIN_PASSWORD` from `.env`.

5. Install a [Jellyfin client](https://jellyfin.org/downloads/) and connect it to the
   same URL.

6. Request movies and shows in Jellyfin search (via Jellyfin Enhanced) or Seerr; requests
   auto-approve, download and appear in Jellyfin. Create one Jellyfin user per household
   member; the same login works in Seerr.

## Usage

- Stop/start: `docker compose down` / `docker compose up -d` (Podman: `podman compose`).
- Changes: `.env` -> `docker compose up -d --build`; `stack.toml` ->
  `docker compose run --rm provisioner apply`.
- URLs and credentials are saved in `.env` (`cat .env`).
- First setup failed: `docker compose logs provisioner`, fix the issue, then
  `docker compose run --rm provisioner apply`.
- Can't connect from a TV/phone? Use the LAN IP URL from `.env`, not `localhost`, and
  allow its ports in your firewall.

## Configuration

- **Subtitles:** add your [OpenSubtitles.com](https://www.opensubtitles.com/) account in
  Bazarr -> Settings -> Providers.
- **Hardware acceleration:** configure in Jellyfin -> Dashboard -> Playback -> Transcoding:
  [Linux AMD](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/amd#linux-setups) /
  [Nvidia](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/nvidia#linux-setups),
  [Windows AMD](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/amd#windows-setups) /
  [Nvidia](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/nvidia#windows-setups),
  [Other](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/).
- LAN admin access, reverse proxy, private trackers, DNS, backups, updates, timezone and
  development: [docs/advanced.md](docs/advanced.md).
