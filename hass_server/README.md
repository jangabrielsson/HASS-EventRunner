# EventRunner — Home Assistant test environment

This directory (`test/`) holds the disposable Home Assistant test
environment. The parent project is a Python project; everything Home
Assistant-related lives here.

Run [Home Assistant](https://www.home-assistant.io/) as a disposable test
environment on macOS using Apple's `container` CLI (no Docker needed).
All paths below are relative to this directory.

## Prerequisites

- macOS with Apple's container tool installed (`container` on your `PATH`).
  Verify with `container system version`.
- Internet access on first run (the Home Assistant image is ~1.3 GB).

## Quick start

```sh
./hass.sh
```

This pulls the official image
(`ghcr.io/home-assistant/home-assistant:stable`), creates a container named
`hass`, bind-mounts the `./config` directory, and waits until Home Assistant is
reachable. Open <http://localhost:8123> to complete onboarding.

## Commands

| Command                  | Effect                                          |
| ------------------------ | ----------------------------------------------- |
| `./hass.sh` / `up`       | Create/start the container and wait until ready |
| `./hass.sh down`         | Stop the container (keeps config)               |
| `./hass.sh restart`      | Stop then start                                 |
| `./hass.sh logs` / `-f`  | Show recent logs, or follow them                |
| `./hass.sh shell`        | Open a shell inside the container               |
| `./hass.sh status`       | Show state, config dir and web URL              |
| `./hass.sh reset`        | Stop and remove the container (keeps config)    |
| `./hass.sh reset --wipe` | Also delete `./config` (asks for confirmation)  |

## Docker (Linux / Docker Desktop)

Prefer Docker? A `docker-compose.yml` is provided (uses the same
`./config` directory):

```sh
docker compose up -d        # start
docker compose logs -f      # follow logs
docker compose down         # stop (config is kept)
```

Same overrides via environment or a `.env` file: `HASS_IMAGE`, `HASS_NAME`,
`HASS_PORT`, `HASS_TZ`, `HASS_CONFIG_DIR`.

**LAN device discovery** (Sonos, Matter, …): on **Linux**, uncomment
`network_mode: host` (and comment out the `ports:` block) so SSDP/mDNS reaches
your LAN. On **macOS** Docker Desktop, host networking is unavailable, so LAN
discovery won't work there — use the Apple `container` setup above, or a
bridged VM, or your real LAN Home Assistant.

## Configuration

All settings are environment variables with sensible defaults:

| Variable          | Default                                      |
| ----------------- | -------------------------------------------- |
| `HASS_IMAGE`      | `ghcr.io/home-assistant/home-assistant:stable` |
| `HASS_NAME`       | `hass`                                       |
| `HASS_PORT`       | `8123`                                       |
| `HASS_MEMORY`     | `2G`                                         |
| `HASS_CONFIG_DIR` | `./config` (next to the script)              |
| `TZ`              | host timezone                                |
| `HASS_WAIT_TIMEOUT` | `180` (seconds)                            |

Example:

```sh
HASS_PORT=9123 HASS_CONFIG_DIR="$HOME/hass-test-config" ./hass.sh up
```

## Matter Server (Matter devices)

Home Assistant Core (this container) has no Supervisor, so the **Matter
Server** add-on is not available — run it as a second container:

```sh
./hass.sh matter up        # start python-matter-server (persists to ./matter-data)
./hass.sh matter status    # print its container IP
./hass.sh matter logs      # follow: ./hass.sh matter logs -f
./hass.sh matter down      # stop it (data is kept)
```

`matter up` prints the URL to use when adding the Matter integration. Because
Apple's `container` CLI puts each container in its own micro-VM on an isolated
`192.168.64.0/24` network, **do not use `localhost`** inside Home Assistant —
use the Matter container's IP (e.g. `ws://192.168.64.3:5580/ws`). `localhost`
inside the HASS container is the HASS container itself.

> **LAN discovery doesn't work from the container.** Apple's `container` CLI
> puts each container in its own micro-VM on an isolated NAT'd `192.168.64.0/24`
> network, so mDNS and local IPv6 never reach your home LAN. The containerized
> Matter Server therefore **cannot discover a LAN bridge like an IKEA Dirigera**
> (verified: the Mac sees `_matter._tcp` on the LAN, the vmnet can't).
>
> For real device discovery/commissioning, run the Matter Server **on the Mac
> host** (on the home LAN) and point Home Assistant at it:
>
> ```sh
> python3 -m venv ~/.matter-venv
> ~/.matter-venv/bin/pip install python-matter-server
> ~/.matter-venv/bin/matter-server --storage-path ~/matter-data --port 5580
> ```
>
> then use `ws://192.168.50.221:5580/ws` in Home Assistant (your Mac's LAN IP,
> from `ipconfig getifaddr en0`). The robust alternative for full Matter/Thread
> is running Home Assistant OS in a VM (UTM / VMware Fusion) with bridged
> networking so it gets a real IP on your home LAN.

## Notes

- The config directory is bind-mounted, so you can edit `configuration.yaml`
  and other files directly from the Mac. Home Assistant watches these files and
  reloads most changes automatically.
- A fresh instance is created if `HASS_CONFIG_DIR` is empty; the onboarding
  flow runs on first visit.
- To make it a fully disposable test: `./hass.sh reset --wipe` removes both the
  container and its config so the next `up` starts from scratch.
