# EventScript and Home Assistant Project Review

**Date:** 2026-12-24  
**Scope:** EventScript's implemented language, its suitability for home
automation and Home Assistant, user experience, and notable gaps.

## Summary

EventScript has a strong foundation for an alpha project. Its core model —
**trigger plus guards, then actions** — fits home automation well. It already
covers useful Home Assistant scenarios: entity properties, bus events,
schedules and cron guards, service calls, persistent and trigger variables,
groups, and asynchronous actions.

The tutorial and reference are unusually approachable, and the offline fake
house and virtual clock are valuable for learning and testing. The full test
suite passed during this review: **435 tests**.

The current implementation is best suited to **experimentation and personal
automations**, rather than being a dependable replacement for mature Home
Assistant automation tooling. Several runtime semantics could produce
surprising results in a real home.

## Findings

### 1. Rule executions can overlap, with no selectable run mode

Every trigger starts a new task, including while that rule is already running
or waiting. For example, a second motion event can start a second delayed
motion-light run; the first run may turn the light off while the second is
still active. The runtime starts tasks unconditionally
([`runtime.py`](../src/eventrunner/runtime.py#L387)). The reference lists
`single` and related modifiers as not implemented
([`es-reference.md`](./es-reference.md#L664)).

**Recommendation:** Add explicit execution policies such as `single`,
restart, queued, or parallel. At minimum, make the current parallel behavior
prominent in the tutorial and document its implications for `wait`.

### 2. Scheduling may not follow Home Assistant's timezone or DST

The real clock uses the process host's local time
([`clock.py`](../src/eventrunner/clock.py#L54)), and solar calculations also
use the host's local timezone
([`solar.py`](../src/eventrunner/solar.py#L73)). If the EventRunner host
timezone differs from Home Assistant's configured timezone, schedules and
solar events can disagree with Home Assistant. The fixed-length local-day
representation also merits explicit testing around daylight-saving
transitions.

**Recommendation:** Use Home Assistant's configured timezone for scheduling
and solar calculations, and add tests for host/Home Assistant timezone
mismatch and both DST transitions.

### 3. Generic property writes can change HASS state without controlling a device

Known operations such as light brightness map to Home Assistant services.
Other property writes use `set_state_async`
([`runtime.py`](../src/eventrunner/runtime.py#L1222)), which the WebSocket
backend implements through `POST /api/states/<id>`
([`ws.py`](../src/eventrunner/hass/ws.py#L122)). This updates Home Assistant's
state representation; it does not necessarily command the integration or
physical device.

The reference's generic property wording may lead users to assume that any
write controls the device
([`es-reference.md`](./es-reference.md#L215)).

**Recommendation:** Clearly distinguish service-backed device actions from
state-machine updates. Consider rejecting unsupported writes in live mode,
rather than returning a success-shaped result.

### 4. `:state` is boolean, unlike Home Assistant's raw state

In Home Assistant, an entity's state is typically a string such as `"on"`,
`"off"`, `"playing"`, or `"unavailable"`. EventScript's `:state` instead
returns a boolean, as documented in its property table
([`es-reference.md`](./es-reference.md#L195)). Although this is explicit, the
name is likely to surprise Home Assistant users and does not directly expose
all native state values.

**Recommendation:** Consider exposing a clearly named raw-state property, or
make the difference especially prominent in the tutorial.

### 5. Property comparisons are not threshold-crossing triggers

For example, `light:value > 50` subscribes to value changes and re-evaluates
the condition after each change. It can run repeatedly as brightness changes
from 60 to 70, not only when it crosses 50
([`es-reference.md`](./es-reference.md#L279),
[`runtime.py`](../src/eventrunner/runtime.py#L1377)).

**Recommendation:** Document this as “run on each matching change,” and
consider syntax for from/to transitions or rising/falling edges.

### 6. Rule-head side-effect checks can be bypassed through aliases or helpers

The runtime blocks a list of known side-effecting function names
([`runtime.py`](../src/eventrunner/runtime.py#L62)), but a user-defined helper
or alias can evade the check. That conflicts with the spec's claim that rule
heads are side-effect-free
([`ER-spec.md`](./ER-spec.md#L534)).

**Recommendation:** Restrict rule-head calls more strictly, or provide an
explicit way to designate functions as pure.

### 7. Compile errors do not fail the command

The compile command prints errors and continues, but returns success
([`cli.py`](../src/eventrunner/cli.py#L33)). This makes it difficult to use as
a reliable pre-deployment or CI check.

**Recommendation:** Return a nonzero exit status if any rule fails to compile,
while retaining useful per-rule diagnostics.

## User experience and Home Assistant fit

### Strengths

- The rule form is compact and easy to scan.
- The tutorial starts from basic automations and does not assume EventRunner7
  or Lua knowledge ([`es-tutorial.md`](./es-tutorial.md)).
- The reference explains the language surface, variables, property vocabulary,
  events, buttons, scheduling, and configuration
  ([`es-reference.md`](./es-reference.md)).
- Device/entity introspection and room-scoped tables help users discover and
  organize HASS devices.
- The offline fake house and virtual clock make schedule testing practical
  without waiting for real devices or time.
- Event posting is a flexible bridge for normalizing Home Assistant events,
  including button integrations with different event shapes.

### Gaps

- The VS Code extension currently provides syntax highlighting, not inline
  diagnostics, completions, or device/property discovery
  ([`vscode/README.md`](../vscode/README.md#L9)). Those features would reduce
  the amount of HASS vocabulary users need to memorize.
- Common button integrations still require users to write translation rules.
  Shipped examples for popular integrations would improve out-of-box usability.
- The maintainer spec contains stale statements; for example, it describes
  the real WebSocket backend as deferred
  ([`ER-spec.md`](./ER-spec.md#L596)) even though a backend is implemented in
  [`ws.py`](../src/eventrunner/hass/ws.py). Keeping the spec aligned with the
  shipped implementation would reduce contributor confusion.
- The live WebSocket tests exercise routing without a live connection
  ([`test_ws.py`](../tests/test_ws.py)). Reconnection and subscription
  restoration after a disconnect should be validated before relying on the
  service for unattended automations.

## Recommended priorities

1. Define and implement rule execution policies to prevent harmful overlap.
2. Align schedules and solar calculations with Home Assistant's timezone and
   test DST transitions.
3. Make the difference between device service calls and HASS state updates
   explicit, and fail clearly on unsupported live writes.
4. Clarify `:state` and level-versus-edge trigger semantics.
5. Make compilation failures detectable through the CLI's exit status.
6. Improve editor assistance and keep the maintainer spec synchronized with
   implemented behavior.

## Overall assessment

EventScript is a promising, expressive rule language with good documentation
and a useful testing story. Its ER-style property vocabulary and compact
syntax are a reasonable abstraction over Home Assistant, but they need clear
boundaries where they differ from HASS's native state and service model. The
top readiness concerns are execution overlap, timezone/DST behavior, and
state writes that may appear successful without controlling a device.

