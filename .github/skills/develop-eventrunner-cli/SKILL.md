---
name: develop-eventrunner-cli
description: Use when working on the HASS-EventRunner codebase — the EventScript compiler, runtime, engine, HASS backends, props tables, solar/cron/clock, or tests. Covers how the pipeline works and how to verify changes.
---

# Develop eventrunner-cli

Guidance for changing the **engine** (the Python package `eventrunner-cli`),
not for writing `.es` rules — see `develop-eventscript-rules` for that.

## Where things live

| Area | File(s) |
|---|---|
| Runtime (rules, triggers, dispatch, device/property resolution) | `src/eventrunner/runtime.py` |
| Compiler (ES → Python) | `src/eventrunner/compiler/{tokenizer,parser,ast,codegen}.py` |
| Evaluator + builtin injection | `src/eventrunner/engine.py` |
| Built-in functions | `src/eventrunner/builtins.py` |
| Property/action/facet vocabulary (**data**) | `src/eventrunner/props.py` |
| Device model + device table | `src/eventrunner/device.py` |
| Solar / cron / clocks | `src/eventrunner/{solar,cron,clock}.py` |
| HASS backends (seam + fake + WebSocket) | `src/eventrunner/hass/{backend,fake,ws}.py` |
| Service wiring + `%%` directive parsing | `src/eventrunner/app.py` |
| CLI | `src/eventrunner/cli.py` |
| Tests | `tests/` |

Read **`docs/ARCHITECTURE.md`** (end-to-end pipeline) and **`docs/ER-spec.md`**
(design spec + ES→Python mapping) before touching the compiler or runtime.
Check **`docs/decisions/`** for an existing ADR before an architectural change.

## Hard constraints

- **Zero runtime dependencies.** `pyproject.toml` has `dependencies = []`.
  Do not add a dependency (cron, astronomy, …) without discussing it — the
  project ports small algorithms instead (`solar.py`, `cron.py`).
- The property/action/facet vocabulary is **data in `props.py`** (overridable
  via `props_file`). Prefer extending those tables over hardcoding mappings.
- Preserve **ER7 parity** where it exists; document deviations in `ER-spec.md`.
- A semantic change must be reflected in `es-reference.md` **and** the tests.
- Keep changes small and focused; add a test for new behavior.

## Verify

```sh
.venv/bin/python -m pytest                               # full suite
.venv/bin/python -m eventrunner compile examples/app/rules.es   # inspect generated Python
.venv/bin/python -m eventrunner run examples/app/eventrunner.toml --offline  # offline smoke test
```

After editing any `docs/*.md`, regenerate the committed HTML (a test fails
otherwise):

```sh
.venv/bin/python scripts/render-docs-html.py
```

## Gotchas

- Rule heads are compiled against a **side-effect whitelist**
  (`_SIDE_EFFECT_FUNCS` in `runtime.py`): pure functions may be guards;
  `post`/`log`/`syslog`/`wait`/`service`/`defvar`/`eval`/`again` are not.
- `trueFor`/`once`/`again` are **stateful head/action guards** keyed by
  `(rule.id, call-site)` via `contextvars.ContextVar` — see `runtime.py`.
- `once(...)` must sit **last** in an `&` chain (short-circuit order matters).
- Offline mode uses a `VirtualClock` that starts at the current local time
  unless a `%%clock` value pins it.
