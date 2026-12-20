# EventRunner test app

A minimal EventRunner service config + rules you can run against your live Home
Assistant (or offline with the in-process FakeHass).

## Run it

```sh
# live HASS (needs a long-lived token at the repo root, .hass_token)
.venv/bin/python -m eventrunner run examples/app/eventrunner.toml

# offline, no HASS needed
.venv/bin/python -m eventrunner run examples/app/eventrunner.toml --offline
```

Then toggle `light.virtual_device_2` or trigger `binary_sensor.virtual_device_1`
in the HASS UI and watch the rules fire in the console.

## Files

- `eventrunner.toml` — HASS connection + bindings + runner settings.
- `rules.es` — EventScript rules (one per line, `--` comments).

## Config reference (TOML)

```toml
[hass]
url = "ws://localhost:8123/api/websocket"
token = "..."          # or token_file = "path/to/token"

[runner]
rules_file = "rules.es"
vars_file = ".eventrunner-vars.json"   # persisted $$var store

[bindings]              # defvars: name -> entity_id
motion = "binary_sensor.virtual_device_1"

[globals]               # $name -> input helper entity_id
vacationMode = "input_boolean.vacation_mode"
```
