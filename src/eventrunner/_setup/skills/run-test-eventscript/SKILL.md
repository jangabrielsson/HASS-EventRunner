---
name: run-test-eventscript
description: Use when running, testing, or debugging EventScript rules — offline, against a test HASS container, or against production. Covers the CLI, the VS Code launch configurations, and the offline clock.
---

# Run and test EventScript rules

Run the installed `eventrunner-cli` service against a rules file + config.

## Commands

```sh
eventrunner-cli compile rules.es                    # print the generated Python
eventrunner-cli run eventrunner.toml --offline      # in-process FakeHass (no HASS needed)
eventrunner-cli run eventrunner.toml                # live HASS via WebSocket
```

- `--offline` runs a seeded `FakeHass` with a **virtual clock** starting at the
  current local time. Pin it with `%%clock` in the rules file (or `--clock`),
  fast-forward with `%%speed instant`, and stop early with `%%exit 10min`.
- `--rules FILE` runs a specific rules file (overrides `[runner] rules_file`).
- `--url` / `--token` / `--token-file` point at a HASS WebSocket endpoint and a
  long-lived access token.

## VS Code launch configurations

`eventrunner-cli setup` installed `.vscode/launch.json` with three debug
configurations:

- **offline FakeHass** — `--offline`, no HASS required.
- **HASS test container** — `ws://localhost:8123/api/websocket`, token
  `.local_hass_token`.
- **HASS production** — `ws://homeassistant.local:8123/api/websocket`, token
  `.prod_hass_token`.

Edit the URL/token path to match your HASS. The configs use
`"module": "eventrunner"` (the installed package) and work on macOS and Windows.

## Debugging

- The runner logs each rule firing: `rule N fired by <event>`; `%%verbose`
  adds the source and each `wait(sec)`.
- `%%silent` suppresses a rule's internal chatter; your own `log(...)` still
  prints.
- A rule's `return` value is visible with `eventrunner-cli compile`.

## If something is missing or wrong

Do **not** edit the installed `eventrunner-cli` source. Open an issue upstream:
<https://github.com/jangabrielsson/HASS-EventRunner/issues>.
