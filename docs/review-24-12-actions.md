# Response to the 2026-12-24 review

**Date:** 2026-12-24
**Status:** all findings addressed; editor tooling deferred.

This is the maintainer response to
[`review-24-12.md`](review-24-12.md). We agree with the review's overall
assessment and have addressed every finding. Where we made a different
judgement call than the recommendation, that is called out below.

## Findings

### 1. Rule executions can overlap (no run mode)

**Agreed.** Implemented the `single` modifier — a `single` rule runs at most
one instance at a time, and a re-trigger while it is running or `wait`ing is
ignored. The default (parallel) behaviour is now documented in the tutorial and
reference.

```text
single motion:breached =>
  light:on;
  wait(2min);
  light:off
```

**Deferred:** `restart` / `queued`, and the timer modifiers `since` / `debounce`
/ `cooldown` / `every` / `first_in`.

### 2. Scheduling may not follow HASS timezone or DST

**Agreed — partially addressed.** The real clock and solar calculations now
align with HASS's configured `time_zone` (`clock.tz_offset_seconds`,
`EventRunner.set_timezone`). Solar uses `zoneinfo`, so its DST offset is
honoured per date (covered by a test).

**Known, unfinished limitation:** the clock uses a *startup-time* offset
snapshot, while timer callbacks run on elapsed time. Across a DST transition the
two zones' relationship changes, so a daily schedule can shift or fire twice.
This is documented in the code, and fixing it (tracking the offset per date, as
solar already does) remains on the readiness list.

### 3. Generic writes update state, not the device

**Agreed, with a judgement call.** We did not blanket-reject generic writes —
writing an `input_boolean` helper is a legitimate state-machine update. Instead
the reference now clearly separates the two:

- **service-backed** writes (`light:value`, `climate:temp`, `cover:position`,
  `media_player:volume`, …) command the integration/device;
- any **other** write updates HASS state via `set_state` and does not
  necessarily command the device.

`service('domain.service', {...})` is documented as the escape hatch for full
control.

### 4. `:state` is boolean

**Agreed, and we revised our initial position.** On HC3 `:state` was a
light/boolean; in HASS, state is a per-domain string. Rather than only
documenting the difference, `:state` now coerces like `:value`:

- `on`/`off` → boolean (ER7 parity for lights/switches/binary sensors preserved);
- a numeric state → number;
- anything else → the string (e.g. `"playing"`);
- `unavailable` / `unknown` → `nil` (falsy).

### 5. Comparisons are not threshold-crossing triggers

**Agreed.** Documented that a comparison is a **level** condition — it re-fires
on every change that still matches (`light:value > 50` runs at 60 → 70, not only
at the crossing). An explicit edge trigger is a possible future addition.

### 6. Head side-effect checks can be bypassed

**Agreed, with a judgement call.** Statically proving a user function or called
lambda is pure is not practical, so we did not "restrict more strictly". The
boundary is now documented: the head whitelist matches *known* side-effecting
names, and heads should be kept pure by convention. A `pure` declaration to
enforce it is a future option.

### 7. Compile errors do not fail the command

**Agreed.** `eventrunner compile` now returns a nonzero exit status when any
rule fails, while still printing per-rule diagnostics. Suitable for CI.

## Gaps

- **VS Code editor assistance (diagnostics/completions):** **deferred.** This is
  a language-server-sized effort, not a small fix; see below.
- **Button-integration translations:** a Hue translation ships
  (`examples/integration.es`, used by `examples/test-hue.es`). Further
  integrations remain user-specific.
- **Stale spec statements:** fixed — the WebSocket backend and `while` / lambdas
  are now marked implemented; the "Real backend (deferred)" line is gone.
- **Live WebSocket reconnect:** implemented — `ws.py` reconnects and
  re-subscribes all event types after a disconnect, fails in-flight calls, logs
  retries with exponential backoff, and stops on `disconnect()`. Coverage is
  unit-level (the retry/resubscription control flow is mocked); a **live**
  drop-and-recover test against a real server remains on the readiness list.

## Deferred: editor tooling

VS Code diagnostics and completions are deferred as a separate, larger effort.
The compiler is Python and the extension is JavaScript, so inline diagnostics
need a Python language server or a JS compiler port plus client wiring. No
timeline is set.

---

*The execution-overlap and state-vs-device-write concerns are addressed;
timezone handling is partially addressed (clock DST tracking remains), and the
editor work is deferred.*
