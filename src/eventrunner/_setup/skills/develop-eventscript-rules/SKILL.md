---
name: develop-eventscript-rules
description: Use when writing, fixing, or explaining EventScript (.es) rule files or an eventrunner.toml config for a user. Covers the language surface, %% directives, and how to run and debug rules.
---

# Develop EventScript rules

Guidance for writing **rule files** (`.es` + `eventrunner.toml`) for
EventRunner. You are writing rules, not changing the engine — if the engine
itself needs a change, open an issue upstream (in this repository, see the
`develop-eventrunner-cli` skill instead).

## Read first

- **[docs/es-tutorial.md](docs/es-tutorial.md)** — step-by-step, start here.
- **[docs/es-reference.md](docs/es-reference.md)** — the complete language and
  `:property` / verb reference. Treat it as the source of truth.
- **Examples** — `examples/` in this repository; a scaffolded project starts
  from `rules.es` + `eventrunner.toml`.

In a project scaffolded by `eventrunner-cli setup`, these docs are local copies;
refresh stale ones with `eventrunner-cli guidance status` / `guidance diff` /
`guidance update` (never overwrites your edits).

## Rules to follow

- Only use features that **actually exist**. Do not invent syntax or properties.
  For a machine-readable, version-matched list run `eventrunner-cli capabilities`
  (JSON: functions, operators, directives, properties/verbs, CLI commands).
- These keywords are **reserved, not implemented** — never use them:
  `since`, `debounce`, `cooldown`, `every`, `first_in`.
  (`single` **is** implemented: prefix a rule with `single` to run one instance
  at a time.)
- A bare function call like `wday('fri-sat')` is a **guard, not a trigger** —
  it must be joined to a real trigger: `motion:breached & wday('fri-sat') => …`.
- A rule is `condition => action`. Multi-line actions indent continuation lines.
- `%%` directives (`%%clock`, `%%speed`, `%%exit`, `%%include`, `%%group`,
  `%%start`, `%%disabled`, `%%catchup`, `%%verbose`/`%%silent`/`%%normal`,
  `%%name`, `%%syscolor`, `%%color`, `%%python`) take `%%name value` or
  `%%name:value`; several may share a line, comma-separated. `%%%name` sets a
  file-scoped default.
- Device/entity references are **strings**, never bare identifiers:
  `'light.kitchen':isOn`, `'device_id=…':on`.

## Verify

```sh
eventrunner-cli compile rules.es                # inspect the generated Python
eventrunner-cli run eventrunner.toml --offline  # offline smoke test
eventrunner-cli test eventrunner.toml --clock ... --advance ... --assert ...
eventrunner-cli scenario scenario.toml          # declarative offline test
```

From a checkout with no installed CLI, use `python -m eventrunner` in place of
`eventrunner-cli`.

## Stateful guards

- `trueFor(dur, expr)` — true once `expr` has been continuously true for `dur`.
- `once(expr)` / `once(expr, dur)` — true on the false→true edge; put it
  **last** in an `&` chain.
- `again(n)` — inside a `trueFor` action: re-arm the gate, return count 1..n.
- `eval(str)` — evaluate an ES string; a `cond => action` string registers a rule.
- `%%python` — the FFI for calling Python (`%%python floor=math.floor`).

## If something is missing or wrong

Do **not** edit the installed `eventrunner-cli` package source. Open an issue
upstream instead: <https://github.com/jangabrielsson/HASS-EventRunner/issues>.
