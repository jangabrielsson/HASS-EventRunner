# AGENTS.md

Guidance for coding agents helping a user write **EventRunner rules** for
Home Assistant. Rules are written in **EventScript** (a small, Lua-like
language) in `.es` files, and run by the installed `eventrunner-cli` service.

## What you're doing (and not doing)

- You **write and debug rules** (`.es` files + `eventrunner.toml`).
- You do **not** modify the `eventrunner-cli` engine/package source. If a rule
  can't be expressed, a property/verb is missing, or the CLI misbehaves, that's
  an upstream issue — see below.

## Skills

Focused, skill-shaped instructions live in **`.github/skills/`**:

- **`develop-eventscript-rules`** — authoring `.es` rules and `%%` directives.
- **`run-test-eventscript`** — running/testing rules offline, against a test
  container, or against production.

Load the relevant one before starting.

## Read these first

- **`docs/es-tutorial.md`** — step-by-step tutorial, start here.
- **`docs/es-reference.md`** — the complete EventScript language and
  `:property`/verb reference. Treat it as the source of truth.
- **`docs/recipes.md`** — standard automations to copy and adapt.
- **`docs/seed.md`** — how to build a fake offline house with the user's device
  names (`--seed`).

These are local copies shipped by `eventrunner-cli setup`. After the CLI is
upgraded, refresh them (without overwriting any local edits) with:

```sh
eventrunner-cli guidance status .    # classify each guidance file
eventrunner-cli guidance diff .      # review the changes
eventrunner-cli guidance update .    # refresh missing/stale files only
eventrunner-cli guidance check .     # exit nonzero when guidance is stale
```

Current copies also live at <https://github.com/jangabrielsson/HASS-EventRunner>.

## Rules for writing rules

- Only use features that actually exist. Do **not** invent syntax or properties.
- Reserved, **not implemented** — never use: `since`, `debounce`, `cooldown`,
  `every`, `first_in`. (`single` **is** implemented.)
- A bare function call like `wday('fri-sat')` is a **guard, not a trigger** —
  join it to a real trigger: `motion:breached & wday('fri-sat') => …`.
- `%%` directives (`%%clock`, `%%speed`, `%%exit`, `%%include`, `%%group`,
  `%%start`, `%%disabled`, `%%catchup`, `%%verbose`/`%%silent`/`%%normal`,
  `%%name`, `%%syscolor`, `%%color`, `%%python`) take `%%name value` or
  `%%name:value`; several may share a line, comma-separated. `%%%name` sets a
  file-scoped default.
- A rule is `condition => action`. Multi-line actions indent continuation lines.
- Device/entity references are **strings**: `'light.kitchen':isOn`, not a bare
  `light.kitchen`.

## Verify your work (offline / read-only)

```sh
eventrunner-cli check .                   # validate config/rules/token paths (read-only)
eventrunner-cli doctor                    # show version, interpreter, import path
eventrunner-cli compile rules.es          # inspect the generated Python
eventrunner-cli run eventrunner.toml --offline   # offline smoke test
eventrunner-cli test eventrunner.toml --clock ... --advance ... --assert ...
```

Default to offline or the isolated test target for experiments. Discovery and
diagnostics are read-only and never print tokens.

## Live runs (require explicit user approval)

A live run can operate **real devices**. Do not run rules against a live target
until the user has explicitly approved it:

```sh
eventrunner-cli run eventrunner.toml --target prod --rules rules.es
```

### Named HASS targets

Define each server once under `[targets.NAME]` in `eventrunner.toml`:

```toml
[targets.test]
url = "ws://localhost:8123/api/websocket"
token_file = ".local_hass_token"

[targets.prod]
url = "ws://homeassistant.local:8123/api/websocket"
token_file = ".prod_hass_token"

[targets.fake]
offline = true
```

Then select one with `--target NAME` — useful for running the same rules file
against test and production without editing the config.

If you use VS Code, set up `.vscode/launch.json` with one configuration per
target (each passing the matching `--target`), so you can pick a server from the
Run and Debug dropdown. The URLs/token files shipped in the scaffold are
**examples** and must match your installation; `check` validates config and
paths without printing tokens or touching devices.

## Test environments

- **Offline (recommended for logic)** — `eventrunner-cli run --offline` seeds a
  fake house; use `--seed seed.toml` (see `docs/seed.md`) to build one with the
  user's device names and fake entities/states. No HASS, no network.
- **Local container** — the scaffolded `hass_server/` directory runs a real
  Home Assistant via `./hass.sh` (macOS `container` CLI) or
  `docker compose up`. Integrations that need LAN discovery (Sonos, Matter,
  mDNS) or cloud accounts generally **cannot** run inside the container.
- **Production** — the real HASS; use read-only discovery commands and never
  print tokens.

## Issues and improvements

If information is lacking, or you find a bug in `eventrunner-cli`, **open an
issue upstream** — do not patch the installed package:

<https://github.com/jangabrielsson/HASS-EventRunner/issues>

Include a minimal `.es` snippet (and config) that reproduces the problem, the
command you ran, and the expected vs actual output.
