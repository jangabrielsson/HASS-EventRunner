---
name: develop-eventscript-rules
description: Use when writing, fixing, or explaining EventScript (.es) rule files or eventrunner.toml configs for a user. Covers the language surface, %% directives, and how to run and debug rules.
---

# Develop EventScript rules

Guidance for writing **rule files** (`.es` + `eventrunner.toml`), not for
changing the engine — see `develop-eventrunner-cli` for that.

## Read first

- **[docs/es-tutorial.md](docs/es-tutorial.md)** — step by step, start here.
- **[docs/es-reference.md](docs/es-reference.md)** — the complete language and
  `:property` / verb reference. Treat it as the source of truth.
- **`examples/`** — working files (`examples/app/rules.es`, `schedule.es`,
  `trigger.es`) and `examples/app/eventrunner.toml`.

## Rules to follow

- Only use features that **actually exist**. Do not invent syntax or properties.
  For a machine-readable, version-matched list run
  `eventrunner-cli capabilities` (JSON: implemented functions, operators,
  directives, properties/verbs, and CLI commands).
- These keywords are **reserved, not implemented** — never use them:
  `since`, `debounce`, `cooldown`, `every`, `first_in`.
  (`single` **is** implemented: prefix a rule with `single` to run one instance
  at a time.)
- A bare function call like `wday('fri-sat')` is a **guard, not a trigger** —
  it must be joined to a real trigger: `motion:breached & wday('fri-sat') => …`.
- `%%` header directives take `%%name value` or `%%name:value`; `%%%name` sets
  a file-scoped default for a rule directive.

## Directives

`%%clock`, `%%speed`, `%%exit`, `%%include`, `%%group`, `%%start`,
`%%disabled`, `%%catchup`, `%%verbose` / `%%silent` / `%%normal`, and
`%%python name=module.attr` (bind a Python callable as an ES name).

## Run and debug

```sh
.venv/bin/python -m eventrunner compile examples/app/rules.es        # inspect generated Python
.venv/bin/python -m eventrunner run examples/app/eventrunner.toml --offline  # in-process FakeHass
```

- `--offline` runs a seeded `FakeHass` with a virtual clock starting at the
  current local time (pin it with `%%clock`); `%%speed instant` fast-forwards.
- `%%silent` suppresses a rule's own chatter; your `log(...)` lines still print.
- Device/entity names are **strings**, never language identifiers: bind them
  with a table + `defvar`, e.g. `for k,v in pairs(HT) do defvar(k,v) end`.

## Stateful guards

- `trueFor(dur, expr)` — true once `expr` has been continuously true for `dur`.
- `once(expr)` / `once(expr, dur)` — true on the false→true edge; put it
  **last** in an `&` chain.
- `again(n)` — inside a `trueFor` action: re-arm the gate, return count 1..n.
- `eval(str)` — evaluate an ES string; a `cond => action` string registers a rule.
- `%%python` — the FFI for calling Python (`%%python floor=math.floor`).
