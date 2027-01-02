# Home Assistant test container (optional)

A disposable Home Assistant container for testing rules against a *real* HASS.

- macOS: `./hass.sh` (Apple's `container` CLI, no Docker).
- Docker: `docker compose up -d`.

Open <http://localhost:8123> to onboard, create a long-lived access token, and
point an EventRunner `[targets.test]` entry at it.

## Limitations

- Needs the `container` CLI (macOS) or Docker.
- The image is ~1.3 GB on the first pull.
- Integrations that need LAN discovery (Sonos, Matter, mDNS) or cloud accounts
  generally **cannot** run inside the container. For those, test against the
  real HASS, or use `eventrunner-cli run --offline --seed seed.toml` with fake
  devices instead.
- Virtual devices are not pre-installed; add them with an integration such as
  "Virtual", or create a few simple entities during onboarding.

For a fully pre-provisioned virtual-device setup, see `hass_server/` in the
HASS-EventRunner repository.
