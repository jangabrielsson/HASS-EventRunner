# EventRunner

EventScript-style home-automation rules for Home Assistant — a Python port, "in
the spirit of" the Fibaro HC3 framework EventRunner7 (ER7).

EventRunner compiles ER7-style rules to **Python** (using `asyncio`), instead of
reimplementing ER7's continuation-passing CSP VM. The design rationale and the
EventScript → Python mapping live in [`ER-spec.md`](docs/ER-spec.md).

> **Status:** early MVP. The rule compiler, runtime, and both HASS backends
> (in-process emulated + live WebSocket) work end-to-end against a test HASS
> instance. API and semantics are still settling.

## What it does

Write rules like this:

```text
-- rules.es
motion = 'binary_sensor.hallway_motion'   -- bind a device
light  = 'light.hallway'                  -- bind an entity

motion:breached =>
    light:on;
    wait(2min);
    light:off

#my_button_pressed{button_id='$b'} => log('button %s pressed', b)
```

Rules trigger on:

- entity properties (`motion:breached`, `light:value`) — mapped to HASS
  `state_changed`, diffed per property so they fire **only on change**;
- HASS bus events (`#my_event{...}`, with `$var` pattern binding);
- sourceTriggers posted from rules (`post(#device{...})`), which is also the
  bridge for ER7 compatibility;
- time (`@HH:MM`, `@@interval`, `T1..T2`) and a persistent `$var` file store.

## Documentation

- **[es-tutorial.md](docs/es-tutorial.md)** — a step-by-step introduction, no
  ER7 background assumed.
- **[es-reference.md](docs/es-reference.md)** — the EventScript language and
  property reference.
- **[ER-spec.md](docs/ER-spec.md)** — the design spec and EventScript → Python
  mapping (for maintainers).

## Quick start

```sh
# create a venv and install in editable mode (with dev deps)
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'

# run the tests
.venv/bin/python -m pytest
```

## Run an example

```sh
# offline — no HASS needed (in-process FakeHass)
.venv/bin/python -m eventrunner run examples/app/eventrunner.toml --offline

# live — needs a long-lived token at .hass_token (see examples/app/README.md)
.venv/bin/python -m eventrunner run examples/app/eventrunner.toml
```

Offline mode seeds a small **demo house** — two lights, two motion sensors, and
a thermostat across a kitchen and a living room — so the device table isn't
empty. `hometable()` gives room-scoped names, so `kitchen.light:isOn` and list
props like `{kitchen.light, livingRoom.light}:isOn` work out of the box.

Add `--plan` to either mode to dry-run: rules evaluate against the real (or
seeded) state, but every intended `service` call and state write is printed as
`plan:` lines and **nothing is sent** to HASS.

Or inspect the generated Python for a rule file:

```sh
.venv/bin/python -m eventrunner compile examples/app/rules.es
```

## HASS test environment

`hass_server/` is a disposable Home Assistant container (Apple `container` CLI,
no Docker) with virtual devices to develop against. See
[`hass_server/README.md`](hass_server/README.md).

## Project layout

```
src/eventrunner/          the package (compiler, runtime, HASS backends, CLI)
tests/               pytest suite (ported in spirit from ER7's tests)
examples/app/        a runnable service config + rules
hass_server/         HASS container test environment
docs/ER-spec.md       the design spec and EventScript → Python mapping
docs/decisions/       architectural decision records (ADRs)
```

## CLI

```
eventrunner-cli --version                   print the running version
eventrunner-cli doctor [--json]             show version, executable, interpreter, import path
eventrunner-cli setup [DIR]                 scaffold AGENTS.md, .vscode, examples + syntax highlighting
eventrunner-cli run CONFIG.toml [--offline] [--rules FILE] [--url URL]
                                [--token TOKEN | --token-file PATH]
                                [--clock TIME] [--speed N] [--plan]
eventrunner-cli compile FILE.es           print compiled Python for each rule
eventrunner-cli discover devices [--json]  list devices grouped by area (read-only)
eventrunner-cli discover entities [--device ID] [--json]
eventrunner-cli discover entity ENTITY_ID [--json]
eventrunner-cli discover hometable        print the hometable literal
eventrunner-cli discover seed [--out FILE]  generate a sanitized fake-house seed.toml
eventrunner-cli eval EXPR                  evaluate one expression and print its value
eventrunner-cli solar [--offset "sunset - 1h"]  show solar timezone, location and sun times
eventrunner-cli check [DIR] [--target NAME] [--json]  validate config, targets, and rules
eventrunner-cli serve [--offline] [--port 8765]   serve a local hometable editor page
eventrunner-cli test CONFIG.toml [--clock TIME] [--advance D]
                                [--assert EXPR] [--quiet]   offline rule test
eventrunner-cli scenario FILE.toml         run a declarative offline test scenario
eventrunner-cli capabilities              machine-readable capability description (JSON)
eventrunner-cli guidance status [DIR]      classify scaffolded guidance files
eventrunner-cli guidance diff|update|init|check [DIR]
```

Installed by `pip install eventrunner-cli`; before packaging, `python -m
eventrunner …` does the same thing from a checkout.

`eventrunner-cli setup` writes a starter `AGENTS.md`, `eventrunner.toml`,
`rules.es`, and `.vscode/` task/association files into a directory. Its
`.vscode/extensions.json` recommends `GsonSoft-development.eventrunner`, the VS
Code extension that colors `.es` files (published to the Marketplace by the
release workflow).

`eventrunner-cli guidance` refreshes the scaffolded agent guidance (`AGENTS.md`,
`docs/`, `.github/skills/`, `hass_server/`) after a CLI upgrade, **without**
overwriting your edits: `guidance status` classifies each file, `diff` shows the
changes, `update` applies only files that are missing or still pristine, and
`check` is the CI form (nonzero when guidance is stale/missing/unmanaged).
Projects scaffolded before this feature run `guidance init` once to opt in.
See [`docs/guidance.md`](docs/guidance.md).

`--rules`, `--url`, `--token`, `--token-file`, `--clock`, and `--speed` override
the corresponding `eventrunner.toml` values. `clock`/`speed` can also be set per
rules file with a `%%clock` / `%%speed` header line.

`eventrunner-cli doctor` helps diagnose setup problems: it reports the running
version, the `eventrunner-cli` executable, the Python interpreter and import
path, and the interpreter VS Code should select. Add `--json` for a
machine-readable version. A rule or expression that fails to load now makes
`eventrunner-cli run` exit nonzero, so scripted checks can't mistake an error
for success.

`eventrunner-cli discover` and `eventrunner-cli eval` are read-only/one-shot
inspection commands. They default to a live connection (`[hass]` in
`eventrunner.toml`) and accept `--offline` for the seeded fake house, plus the
same `--url` / `--token` / `--token-file` / `--clock` / `--target` / `--seed`
overrides as `run`. `--seed FILE` supplies a custom fake house (your device
names with fake entities) for offline work. `discover` prints device IDs as
`device_id=…`, distinct from `domain.entity` IDs, and `--json` emits
machine-readable output. `discover seed` writes a sanitized, credential-free
`seed.toml` matching the discovered device names (synthetic ids, placeholder
states). `eval` runs one expression, prints its value, and exits nonzero on any
error.

`eventrunner-cli solar` reports the active solar timezone and location source
(`[location]` config, the live `zone.home` fallback, or unset), today's
sunrise/sunset/dawn/dusk, and — with `--offset "sunset - 1h"` — the next trigger
time. Offline it needs `[location]` in the config; live it falls back to
`zone.home`.

`eventrunner-cli check [DIR]` validates a rules project read-only: that
`eventrunner.toml` parses, the rules file parses/compiles (without running
anything), and every `[hass]`/`[targets.*]` connection's URL/token-file paths
are present — without printing token values or invoking device actions. Pass
`--target NAME` to check one target only, or `--json` for machine-readable
results.

`eventrunner-cli serve` starts a local web page that lists the devices on the
target HASS, lets you select which ones to include in a hometable, rename their
identifiers, and generate/copy/download the `.es` code. It is read-only and
binds to localhost.

`eventrunner-cli test CONFIG.toml` runs the rules offline at a pinned
`--clock`, advances virtual time (`--advance 2h`) to fire time triggers, and
evaluates `--assert EXPR` — a truthy result passes, otherwise the exit status
is nonzero. Recorded service calls are readable as
`serviceCalls(domain, service)`; `--quiet` suppresses INFO logs so only the
pass/fail result prints. `--seed FILE` adds fake areas/devices/entities to the
in-process house before the rules run (see the format below):

```toml
# seed.toml (all sections optional)
[[area]]
id = "garden"
name = "Garden"

[[device]]
id = "dev_porch"
name = "Porch"
area = "garden"

[[entity]]
id = "light.porch"
device = "dev_porch"
state = "off"
attributes = { brightness = 120 }
```

`eventrunner-cli scenario FILE.toml` runs a declarative, multi-step offline
scenario (initial clock, optional seed, ordered advance/eval/post steps, and
`expect`/`expect_not` assertions) and exits nonzero on any failed expectation
with expected-vs-actual. `[meta]` also accepts `timezone` plus
`latitude`/`longitude` so solar triggers (`@sunset`) and DST-aware weekday/solar
boundaries run deterministically. See
[`docs/scenario.md`](docs/scenario.md) for the full format and examples.

## License

[MIT](LICENSE).
