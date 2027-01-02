# Declarative offline test scenarios

`eventrunner-cli scenario FILE.toml` runs a whole timeline offline — a pinned
start time, an optional fake-house seed, and a list of steps that advance the
clock, change modes, post events, and assert outcomes. It never connects to
Home Assistant and exits nonzero on the first failed expectation (see
[ADR 0007](decisions/0007-declarative-test-scenarios.md)).

## Why scenarios

The one-shot `test` command answers "does this single assertion hold after one
advance?" A scenario answers "does this whole day/week behave correctly?":

- one file captures initial time, seed, events, several advances, and positive +
  negative assertions;
- failures print **expected vs actual** per expression;
- weekday/weekend boundaries, after-midnight cutoffs, and DST transitions run
  deterministically.

## Format

```toml
# scenario.toml
[meta]
clock = "2027-01-08T16:59:00"      # required: initial virtual time
timezone = "Europe/Stockholm"      # optional: solar/DST (defaults to host local)
rules = "rules.es"                 # required: rules under test
seed = "seed.toml"                 # optional: fake house (see docs/seed.md)
latitude = 59.33                   # optional: enables solar (@sunset)
longitude = 18.06

[[step]]
advance = "2min"                   # optional: virtual time to advance
eval = "$vacation = true"          # optional: EventScript to run (mode change)
post = "#mode{value='vacation'}"   # optional: event to post
expect = [
  "'light.kitchen':isOn",
  "size(serviceCalls('light','turn_on')) == 1",
]
expect_not = ["'light.living':isOn"]
```

Paths in `[meta]` (`rules`, `seed`) are resolved relative to the scenario file's
directory. `advance` accepts the same durations as `%%exit` (`90m`, `2h`, `1d`).

### `[meta]`

| Key | Required | Meaning |
|---|---|---|
| `clock` | yes | initial virtual clock (`YYYY-MM-DDTHH:MM[:SS]` or `HH:MM[:SS]`) |
| `rules` | yes | rules file under test |
| `timezone` | no | IANA zone for solar and DST-aware time |
| `seed` | no | fake areas/devices/entities/states (TOML) |
| `latitude` / `longitude` | no | coordinates for `@sunset`/`@sunrise`/`n/sunset` |

### `[[step]]`

Steps run in order. Each key is optional:

| Key | Meaning |
|---|---|
| `advance` | advance the virtual clock before evaluating |
| `eval` | run an EventScript statement (set `$var`, call a function, …) |
| `post` | post an event literal (``#type{field=…}``) |
| `expect` | expressions that must be **truthy** |
| `expect_not` | expressions that must be **falsy** |

## Examples

Weekday cutoff across midnight (Friday rule, off by Saturday morning):

```toml
[meta]
clock = "2027-01-08T16:59:00"
rules = "rules.es"

[[step]]
advance = "2min"
expect = ["'light.kitchen':isOn"]

[[step]]
advance = "16h"
expect = ["'light.kitchen':isOff"]
expect_not = ["'light.kitchen':isOn"]
```

Event chain (the #2 regression — one advance crosses several deadlines):

```toml
[meta]
clock = "2027-01-04T13:00:00"
rules = "rules.es"

[[step]]
post = "#mode{value='vacation'}"
expect = ["$mode == 'vacation'"]

[[step]]
advance = "2h"
expect = ["$observed == true"]
```

DST boundary (Stockholm springs forward 2027-03-28; local sunset jumps ~1h):

```toml
[meta]
clock = "2027-03-27T12:00:00"
timezone = "Europe/Stockholm"
rules = "rules.es"
latitude = 59.33
longitude = 18.06

[[step]]
eval = "$before = n/sunset % 86400"

[[step]]
advance = "2d"
eval = "$after = n/sunset % 86400"
expect = ["$after > $before + 3000"]
```

## Running and exit codes

```sh
eventrunner-cli scenario scenario.toml
```

- `0` — every step passed; prints `ok`.
- `1` — an expectation failed, an expression raised, or the file is invalid;
  prints `FAIL: step N: expected true/false but got <actual> for: <expr>`.

`serviceCalls()` and `serviceCalls(domain, service)` let expectations read the
service calls the rules invoked during the run (offline, recorded by the fake
backend).
