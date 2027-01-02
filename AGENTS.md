# AGENTS.md

Guidance for coding agents working in this repository. This is a short map;
the full details live in the documents listed below.

## What this project is

**EventRunner** (repo **HASS-EventRunner**) is a rule engine for Home
Assistant. Users write rules in **EventScript** (a small, Lua-like language)
that compile to async Python. The project is *"in the spirit of"* Fibaro's
EventRunner7 (ER7), but you should **not assume the reader knows ER7**.

Repo: <https://github.com/jangabrielsson/HASS-EventRunner>

## Two audiences

Agents may be asked to do one of two very different jobs:

1. **Write rule files** for a user (`.es` files + `eventrunner.toml`).
2. **Work on the codebase** (change the engine, fix bugs, add features).

Read the right section below before acting. Skill-shaped, focused instructions
live in **[.github/skills/](.github/skills/)** — load `develop-eventscript-rules`
for (1) or `develop-eventrunner-cli` for (2).

---

## If you are writing rules for a user

Read these first:

- **[docs/es-tutorial.md](docs/es-tutorial.md)** — step-by-step, start here.
- **[docs/es-reference.md](docs/es-reference.md)** — the complete EventScript
  language and `:property`/verb reference.
- **`examples/`** — working rule files (`examples/app/rules.es`, `schedule.es`,
  `test-hue.es`) and `examples/app/eventrunner.toml`.

Rules to follow:

- Only use features that actually exist. The reference is the source of truth;
  do **not** invent syntax or properties. For a machine-readable, version-matched
  list run `eventrunner-cli capabilities` (JSON: implemented functions, operators,
  directives, properties/verbs, and CLI commands).
- These keywords are reserved but **not implemented** yet — do not use them:
  `since`, `debounce`, `cooldown`, `every`, `first_in`.
  (`single` **is** implemented: prefix a rule with `single` to run one instance
  at a time.)
- A bare function call like `wday('fri-sat')` is a **guard**, not a trigger —
  it must be joined to a real trigger (`motion:breached & wday('fri-sat')`).
- `%%` header directives (`%%clock`, `%%speed`, `%%exit`, `%%include`,
  `%%group`, `%%start`, `%%disabled`, `%%catchup`, `%%verbose` / `%%silent` /
  `%%normal`, `%%python`) take either `%%name value` or `%%name:value`;
  `%%%name` sets a file-scoped default for a rule directive.

## If you are working on the codebase

### Where things are

| Area | File(s) |
|---|---|
| Runtime (rules, triggers, dispatch, device/property resolution) | `src/eventrunner/runtime.py` |
| Compiler | `src/eventrunner/compiler/{tokenizer,parser,ast,codegen}.py` |
| Evaluator + builtin injection | `src/eventrunner/engine.py` |
| EventScript built-in functions | `src/eventrunner/builtins.py` |
| Property / action / facet vocabulary (data tables) | `src/eventrunner/props.py` |
| Device model + device table | `src/eventrunner/device.py` |
| Solar (sunrise/sunset, NOAA) | `src/eventrunner/solar.py` |
| Cron matcher (date/day/month/wday) | `src/eventrunner/cron.py` |
| Clocks (real/virtual) + `parse_clock`/`parse_duration` | `src/eventrunner/clock.py` |
| HASS backends (seam + fake + WebSocket) | `src/eventrunner/hass/{backend,fake,ws}.py` |
| Service wiring + `read_rules` (`%%` directives) | `src/eventrunner/app.py` |
| CLI | `src/eventrunner/cli.py` |
| Tests | `tests/` |

### Design documents

- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — how it works end to end
  (compile pipeline, dispatch, device/entity resolution, concurrency).
- **[docs/ER-spec.md](docs/ER-spec.md)** — the design spec and
  EventScript → Python mapping. Read before touching the compiler/runtime.
- **[docs/decisions/](docs/decisions/)** — ADRs; check for a relevant decision
  before making an architectural change, and add one for new ones.
- **[docs/es-reference.md](docs/es-reference.md)** — the user-facing language
  surface. Keep it in sync when you change semantics.

### How to run and verify

```sh
.venv/bin/python -m pytest                        # full suite
.venv/bin/python -m eventrunner compile examples/app/rules.es   # inspect generated Python
.venv/bin/python -m eventrunner run examples/app/eventrunner.toml --offline   # offline smoke test
```

After editing a doc under `docs/`, regenerate the committed HTML
(`tests/test_docs_render.py` fails otherwise):

```sh
.venv/bin/python scripts/render-docs-html.py
```

### Guidelines

- **Zero runtime dependencies.** `pyproject.toml` has `dependencies = []`.
  Do not add a dependency (e.g. a cron or astronomy library) without
  discussing it — the project ports small algorithms instead (see
  `solar.py`, `cron.py`).
- Keep changes **small and focused**; add a test for new behavior.
- The property/action/facet vocabulary is **data**, in `props.py` (and
  overridable via `props_file`). Prefer extending those tables over
  hardcoding mappings in `runtime.py`.
- Preserve **ER7 parity** where it exists; when deviating, document it in
  `ER-spec.md`.
- Semantics changes must be reflected in `es-reference.md` and the tests.
- Scaffolded guidance lives in `src/eventrunner/_setup/` (templates) and is
  refreshed by `eventrunner-cli guidance` (ADR 0008); the manifest is computed
  from those templates at runtime, so edit the template and update
  `GUIDANCE_FILES` in `src/eventrunner/guidance.py` together.
- `runtime.py` compiles rule heads against a side-effect whitelist: pure
  functions are allowed as guards, side-effecting ones (`post`, `log`,
  `syslog`, `wait`, …) are not.

## Submitting issues and pull requests

If you find a bug or want to propose an improvement, open an **issue** or a
**pull request** at <https://github.com/jangabrielsson/HASS-EventRunner>.

- **Bug report**: include a minimal `.es` snippet (and config) that reproduces
  it, the command you ran, and the expected vs actual output.
- **Improvement**: describe the use case and, if it's a language feature, how
  it maps onto the existing EventScript model.
