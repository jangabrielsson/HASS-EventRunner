# Publishing EventRunner

## The model: a container app, not a HASS integration

EventRunner runs user-authored EventScript — arbitrary loops, recursion,
`eval(...)`, and the Python FFI (`%%python name=module.attr`). Running that
inside Home Assistant **core** would let a buggy rule hang or crash Home
Assistant itself.

So EventRunner ships as a **separate container** that talks to HASS only over
the WebSocket API, using a long-lived access token:

```
┌──────────────┐   ws://…/api/websocket    ┌─────────────────────┐
│ HASS core    │ ◄──────────────────────── │ EventRunner container│
│ (port 8123)  │         access token      │  eventrunner-cli     │
└──────────────┘                          │  run eventrunner.toml│
                                          └─────────────────────┘
```

An infinite loop (`while true do end`) then hangs only the EventRunner
container — HASS core keeps running — and EventRunner can be restarted on its
own. HASS core is untouched: no custom component, no integration.

## Distribution targets

1. **HASS add-on** (HAOS / Supervised) — a Supervisor-managed container with a
   config page in the HASS UI. *Recommended.*
2. **Standalone container** (docker-compose) — for HASS Container / Core
   installs that don't have the Supervisor.

## Current state

- `eventrunner-cli` is on PyPI (`pip install eventrunner-cli`).
- `eventrunner-cli run CONFIG.toml` connects to HASS over WebSocket and runs
  until interrupted.
- Config lives in `eventrunner.toml`:
  - `[hass]` — `url`, `token` / `token_file`
  - `[runner]` — `rules_file`, `vars_file`, `props_file`, `clock`, `speed`
  - `[location]` — `latitude` / `longitude` (for sunrise/sunset)

## Readiness checklist

- [ ] **Dockerfile** — `python:3.11-slim`, `pip install eventrunner-cli`.
- [ ] **HASS add-on manifest** — `config.yaml` + `run.sh` + `Dockerfile`.
- [ ] **docker-compose example** — the standalone route.
- [ ] **Config/rules template** — a ready `eventrunner.toml` + `rules.es` skeleton.
- [ ] **Token via env var** — read the token from `SUPERVISOR_TOKEN` (what the
      add-on provides) or a plain env var, not only `token_file`.
- [ ] **SIGTERM handling** — flush `vars_file` and disconnect cleanly on
      SIGTERM. `app.run` currently catches only `KeyboardInterrupt`/SIGINT; a
      container stop (SIGTERM) skips that cleanup.
- [ ] *(future)* **runaway-rule watchdog** — a per-rule time budget so an
      infinite loop wedges neither HASS *nor* the EventRunner container.

## Steps

### 1. Publish to PyPI

Already done — `eventrunner-cli` is on PyPI. The container installs from it, so
a release is just `pip install eventrunner-cli==<version>`.

### 2. Dockerfile (shared by both routes)

```dockerfile
FROM python:3.11-slim
RUN pip install --no-cache-dir eventrunner-cli
WORKDIR /config
ENTRYPOINT ["eventrunner-cli"]
```

### 3. HASS add-on / app

A separate repo (`hassio-addon-eventrunner`), standard Supervisor app layout.
Note HASS is migrating terminology from "add-ons" to "apps" (the App Store /
App Repository), but the underlying mechanism is the same: a Supervisor-managed
container with a `config.yaml` + a pre-built ghcr.io image.

```yaml
# config.yaml
name: EventRunner
version: "0.1.x"
slug: eventrunner
description: EventScript rules for Home Assistant
arch: [aarch64, amd64, armv7]
startup: application
boot: auto
init: false

# Inject SUPERVISOR_TOKEN so the app can talk to HA's WebSocket/REST API.
homeassistant_api: true

# Mount HA's /config at /homeassistant inside the container.
map:
  - homeassistant_config:rw

# Pre-built image (omit the version tag).
image: ghcr.io/jangabrielsson/hass-eventrunner
```

```yaml
# build.yaml — which base image per CPU arch (HA's Alpine Python base).
build_from:
  aarch64: ghcr.io/home-assistant/aarch64-base-python:3.12-alpine3.20
  amd64: ghcr.io/home-assistant/amd64-base-python:3.12-alpine3.20
  armv7: ghcr.io/home-assistant/armv7-base-python:3.12-alpine3.20
```

```bash
# run.sh — with-contenv bashio reads options; SUPERVISOR_TOKEN is injected.
#!/usr/bin/with-contenv bashio
set -e
bashio::log.info "Starting EventRunner"
cd /homeassistant/eventrunner || exit 1
exec eventrunner-cli run eventrunner.toml --token "${SUPERVISOR_TOKEN}"
```

The rules + `eventrunner.toml` live under `/config/eventrunner/` (mounted at
`/homeassistant/eventrunner/`), and HA is reached at the Supervisor proxy
`ws://supervisor/core/websocket` — not the external host:8123.

### 4. Standalone container (docker-compose)

```yaml
services:
  eventrunner:
    image: ghcr.io/jangabrielsson/hass-eventrunner:latest
    restart: unless-stopped
    volumes:
      - ./eventrunner:/config
    environment:
      - HASS_URL=ws://homeassistant:8123/api/websocket
      - HASS_TOKEN_FILE=/config/.token
```

### 5. Config template

```toml
[hass]
# add-on/app: the Supervisor proxy to core's WebSocket.
url = "ws://supervisor/core/websocket"
# standalone: the HASS host. url = "ws://homeassistant:8123/api/websocket"

[runner]
rules_file = "rules.es"
vars_file = ".eventrunner-vars.json"

[location]
latitude = 59.3293
longitude = 18.0686
```

### 6. Token

HASS → your profile → **Security → Long-lived access tokens**. In a HASS add-on
the Supervisor already exports `SUPERVISOR_TOKEN`; the standalone route mounts a
token file or sets an env var. Never commit a token (the repo already ignores
`.prod_hass_token` / `.local_hass_token`).

### 7. Multi-arch build workflow

`.github/workflows/builder.yml` in the app repo builds each arch and pushes a
multi-arch manifest to ghcr.io using the official HASS actions:

```yaml
name: Build App
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v4
      - name: Login to GHCR
        if: github.event_name != 'pull_request'
        uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - name: Prepare matrix
        id: matrix
        uses: home-assistant/actions/apps/prepare-multi-arch-matrix@master
        with:
          path: ./eventrunner
      - name: Build
        uses: home-assistant/actions/apps/build-image@master
        with:
          path: ./eventrunner
          arch: ${{ matrix.arch }}
          push: ${{ github.event_name != 'pull_request' }}
      - name: Publish manifest
        if: github.event_name != 'pull_request'
        uses: home-assistant/actions/apps/publish-multi-arch-manifest@master
        with:
          path: ./eventrunner
```

### 8. Release checklist

1. Push the app files to a public GitHub repo.
2. After the first build, set the ghcr.io package to **Public** (GitHub →
   Packages → `eventrunner` → Package settings → visibility) — it's private by
   default, which blocks installs.
3. Test locally: HASS → Settings → Apps → App Store → ⋮ → Repositories, paste
   the repo URL, install.
4. To release an update, bump `version` in `config.yaml` and push; HASS notifies
   users once the new image is built.

## Safety notes

- EventRunner is **process-isolated** from HASS core by the container boundary.
- The WebSocket client reconnects and restores subscriptions (see
  `docs/ARCHITECTURE.md`).
- A runaway rule currently hangs the EventRunner container's event loop; a
  per-rule watchdog is the planned mitigation (see the checklist).
