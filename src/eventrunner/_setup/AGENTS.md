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

These are local copies shipped by `eventrunner-cli setup`; if they look stale,
fetch the current ones from
<https://github.com/jangabrielsson/HASS-EventRunner>.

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

## Verify your work

```sh
eventrunner-cli check .                   # validate config/rules/token paths (read-only)
eventrunner-cli doctor                    # show version, interpreter, import path
eventrunner-cli compile rules.es          # inspect the generated Python
eventrunner-cli run eventrunner.toml --offline   # offline smoke test
```

`.vscode/launch.json` has debug configurations for offline, a test container,
and production. The `--url` and `--token-file` values there are **examples**:
`ws://homeassistant.local:8123/api/websocket` and `.prod_hass_token` must match
your HASS address and token file before the production launch works. `check`
confirms the config and paths without printing tokens or touching devices.

## Issues and improvements

If information is lacking, or you find a bug in `eventrunner-cli`, **open an
issue upstream** — do not patch the installed package:

<https://github.com/jangabrielsson/HASS-EventRunner/issues>

Include a minimal `.es` snippet (and config) that reproduces the problem, the
command you ran, and the expected vs actual output.
