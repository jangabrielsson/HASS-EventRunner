# 7. Declarative offline test scenarios

Status: Accepted
Date: 2027-01-02

## Context

Testing a representative automation today means hand-building a `seed.toml` with
matching fake device ids, writing wrapper rules to set modes/post events, and
running `eventrunner-cli test` several times with different `--clock`,
`--advance` and `--assert` values. There is no negative assertion, no
multi-step timeline, and failures only say "assertion returned false" rather
than expected-vs-actual. Issue #3 (item 4) asks for a concise, declarative way
to express an initial time, a seed, mode/event changes, multiple advances,
expected service calls/states, and negative assertions — with timezone/weekday
examples and helpful failure messages.

The #2 regression ("one advance crosses several deadlines") is exactly the kind
of case a scenario should pin down in one file.

## Decision

Add a **declarative scenario file** (TOML) and a new CLI command:

```sh
eventrunner-cli scenario path/to/scenario.toml
```

It runs **offline only** and reuses the existing machinery rather than
introducing a new runtime: `prepare_runner` (FakeHass + `VirtualClock`), the
seed loader, `serviceCalls()` recording, and `eval_async` for step expressions.
No real HASS connection, no device actions against a live target.

Sketch of the format:

```toml
# scenario.toml
[meta]
clock = "2027-01-08T16:59:00"      # initial virtual time (required)
timezone = "Europe/Stockholm"      # optional; for wday/solar/DST
rules = "rules.es"                 # rules under test
seed = "seed.toml"                 # optional fake house

[[step]]
advance = "2min"                   # virtual time to advance
eval = "$vacation = true"          # optional EventScript to run (mode change)
post = "#mode{value='vacation'}"   # optional event to post
expect = [
  "light.kitchen:isOn",
  "size(serviceCalls('light','turn_on')) == 1",
]
expect_not = ["light.living:isOn"]
```

Execution semantics:

1. Pin the virtual clock to `meta.clock`, apply `seed` if present, register the
   rules, post `startup`, run `start`-flagged rules.
2. For each step in order: advance by `advance`, run `eval` (if any), post the
   event (if any), drain, then evaluate every `expect` (must be truthy) and
   every `expect_not` (must be falsy).
3. Exit `0` only if every step passes; otherwise exit `1` and print, for each
   failure, the step, the expression, and expected-vs-actual values.

Steps are **append-only timeline entries**; there is no branching or mocking of
HASS internals. Negative assertions are first-class (`expect_not`).

## Consequences

- (+) One file captures a whole timeline — initial time, seed, events, several
  advances, positive and negative assertions — and is re-runnable by humans and
  agents.
- (+) Reuses `VirtualClock`, seed, `serviceCalls`, and `eval_async`; no new
  backend or clock seam.
- (+) Failure messages can report expected vs actual per expression, which is
  much easier to debug than a single boolean.
- (−) The format is declarative but not a full test framework: no fixtures,
  parametrization, or mocking of individual integrations. For those, users can
  still write Python/pytest tests against `EventRunner` directly.
- (−) Scenarios are offline approximations — they cannot simulate real Hue
  group membership or integration behavior (documented alongside `seed`).
- (−) A `scenario` command overlaps slightly with the existing `test` command;
  `test` remains the one-shot convenience, while `scenario` is the
  multi-step/assertion form.

## Alternatives considered

- **Extend `test` flags** (`--advance` multiple times, `--expect`, …): the CLI
  becomes combinatorial and cannot express ordered timelines cleanly.
- **A pytest-style Python harness**: more powerful, but requires Python and is
  less accessible to rule-authoring agents.
- **Embed scenarios in the rules file** (`%%scenario`): mixes test data with the
  rules under test and complicates `read_rules`.
