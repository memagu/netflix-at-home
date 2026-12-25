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
- qBittorrent's WebUI listens on all network interfaces; setup generates a strong
  password, so don't forward its port on your router.

## Installation

1. Clone and enter the repo:

   ```bash
   git clone https://github.com/memagu/netflix-at-home.git
   cd netflix-at-home
   ```

2. Run `./setup`. It asks about LAN access, lets you choose or generate an admin
   password, writes `.env`, and asks whether to start the stack. If yes, it shows setup
   progress while waiting (first boot takes a few minutes).

3. Open the Jellyfin URL printed by setup and log in with the printed credentials.

4. Install a [Jellyfin client](https://jellyfin.org/downloads/) and connect it to the
   same URL.

5. Request movies and shows in Jellyfin search (via Jellyfin Enhanced) or Seerr; requests
   auto-approve, download and appear in Jellyfin. Create one Jellyfin user per household
   member; the same login works in Seerr.

## Usage

- Stop/start: `docker compose down` / `docker compose up -d` (Podman: `podman compose`).
- Re-apply after editing `.env` or `stack.toml`:
  `docker compose run --rm provisioner apply`.
- URLs and credentials are saved in `.env` (`cat .env`).
- If setup fails: `docker compose logs provisioner`, fix the issue, rerun `./setup`.
- Can't connect from a TV/phone? Use the LAN URL printed by setup (not `localhost`) and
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
