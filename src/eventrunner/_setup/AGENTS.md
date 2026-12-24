# AGENTS.md

Guidance for coding agents helping a user write **EventRunner rules** for
Home Assistant. Rules are written in **EventScript** (a small, Lua-like
language) in `.es` files, and run by the `eventrunner-cli` service.

## Read these first

- **`docs/es-tutorial.md`** (repo) — step-by-step tutorial, start here.
- **`docs/es-reference.md`** (repo) — the complete EventScript language and
  `:property` / verb reference.
- **`examples/`** (repo) — working rule files (`rules.es`, `schedule.es`,
  `test-hue.es`) and `examples/app/eventrunner.toml`.

If you are working from the installed `eventrunner-cli` package (no repo),
`eventrunner-cli setup` has already placed starter files in this folder;
fetch the reference docs from the repo when you need the full language spec:
<https://github.com/jangabrielsson/HASS-EventRunner>.

## Rules for writing rules

- Only use features that actually exist. The reference is the source of
  truth; do **not** invent syntax or properties.
- These keywords are reserved but **not implemented** yet — do not use them:
  `since`, `debounce`, `cooldown`, `every`, `first_in`, `case`.
  (`single` **is** implemented: prefix a rule with `single` to run one instance
  at a time.)
- A bare function call like `wday('fri-sat')` is a **guard**, not a trigger —
  it must be joined to a real trigger (`motion:breached & wday('fri-sat')`).
- `%%` header directives (`%%clock`, `%%speed`, `%%exit`, `%%include`,
  `%%group`, `%%start`, `%%disabled`, `%%catchup`) take either `%%name value` or `%%name:value`;
  `%%%name` sets a file-scoped default for a rule directive.
- A rule is `condition => action`. Multi-line actions indent the continuation
  lines.
- Raw entity ids must be quoted: `'light.kitchen':isOn`; an unquoted
  `light.kitchen` is read as dotted key/value notation.

## Verify your work

```sh
eventrunner-cli compile rules.es          # inspect the generated Python
eventrunner-cli run eventrunner.toml --offline   # offline smoke test
```

## Issues and improvements

If you find a bug or want to propose an improvement, open an **issue** or a
**pull request** at <https://github.com/jangabrielsson/HASS-EventRunner>.
Include a minimal `.es` snippet (and config) that reproduces it.
