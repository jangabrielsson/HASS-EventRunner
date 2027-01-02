---
name: develop-eventscript-rules
description: Use when writing, fixing, or explaining EventScript (.es) rule files or an eventrunner.toml config for a user. Covers the language surface, %% directives, and the reserved keywords.
---

# Develop EventScript rules

EventScript (`.es`) is a small Lua-like language for Home Assistant rules,
run by the installed `eventrunner-cli` service. You are writing **rules**, not
changing the engine.

## Read first

- **`docs/es-tutorial.md`** — step-by-step, start here.
- **`docs/es-reference.md`** — the complete language + `:property`/verb
  reference. Treat it as the source of truth.
- `eventrunner.toml` / `rules.es` — the starter files in this folder.

These are local copies shipped by `eventrunner-cli setup`. After a CLI upgrade,
refresh them with `eventrunner-cli guidance status` / `guidance diff` /
`guidance update` (never overwrites local edits).

## Rules to follow

- Only use features that actually exist. Do **not** invent syntax or properties.
- Reserved, **not implemented** — never use: `since`, `debounce`, `cooldown`,
  `every`, `first_in`. (`single` **is** implemented.)
- A bare function call like `wday('fri-sat')` is a **guard, not a trigger** —
  join it to a real trigger: `motion:breached & wday('fri-sat') => …`.
- A rule is `condition => action`. Multi-line actions indent continuation lines.
- `%%` directives: `%%clock`, `%%speed`, `%%exit`, `%%include`, `%%group`,
  `%%start`, `%%disabled`, `%%catchup`, `%%verbose`/`%%silent`/`%%normal`,
  `%%name`, `%%syscolor`, `%%color`, `%%python`. Several may share a line,
  comma-separated; `%%%name` sets a file-scoped default.
- Device/entity references are **strings**, never bare identifiers:
  `'light.kitchen':isOn`, `'device_id=…':on`.

## Verify

```sh
eventrunner-cli compile rules.es               # inspect the generated Python
eventrunner-cli run eventrunner.toml --offline # offline smoke test
```

## If something is missing or wrong

Do **not** edit the installed `eventrunner-cli` package source. Open an issue
upstream instead: <https://github.com/jangabrielsson/HASS-EventRunner/issues>.
