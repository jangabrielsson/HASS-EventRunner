# Python Implementation and Architecture Review

**Date:** 2026-12-25  
**Scope:** Python implementation and architecture, with recommendations for
improving `docs/ARCHITECTURE.md`.

## Summary

The architecture is coherent for an early-stage engine. EventScript is compiled
to Python coroutines, Home Assistant is isolated behind a backend seam, and a
fake backend plus virtual clock make rule behavior deterministic to test. The
dispatch indexes and data-driven property mappings are also sound choices.

The main implementation risks are in lifecycle and failure handling, rather
than the compiler design itself. The test suite passed with **443 tests** during
this review, though most HASS behavior is exercised through `FakeHass` or
mocked WebSocket methods rather than a live Home Assistant connection.

## Strengths

- **Clear compiler stages.** Tokenization, parsing, AST construction, and code
  generation have distinct responsibilities. Rules compile at registration
  rather than being interpreted on every event.
- **Useful backend boundary.** `EventRunner` can use the same interface with
  `FakeHass` or `WebsocketHass`; the virtual clock enables fast, deterministic
  tests.
- **Indexed event dispatch.** Trigger discovery happens during registration;
  dispatch gathers candidates from indexes, de-duplicates them, and restores
  declaration order.
- **Data-driven HASS vocabulary.** Keeping facets, attributes, and service
  mappings in `props.py` avoids scattering domain-specific behavior throughout
  the runtime.
- **A practical architecture guide.** `ARCHITECTURE.md` explains the compiler,
  dispatch indexes, device resolution, concurrency model, and known
  performance tradeoffs clearly.

## Implementation concerns

### 1. Exceptions after an async suspension may not be reported

Dispatch checks a rule task for failure after yielding once. A task that fails
later—after `wait`, a service call, or another suspension—does not appear to
have a reliable exception-reporting path: the completion callback only removes
the task from the set.

**Recommendation:** Add a task supervisor or completion callback that always
retrieves task exceptions and logs the rule id and source. Preserve the current
`BREAK` ordering behavior.

### 2. WebSocket cleanup and subscription readiness need explicit ownership

App teardown calls `er.shutdown()`, but does not call
`WebsocketHass.disconnect()`. This may be hidden when the CLI's event loop
closes, but an embedding host that keeps its loop alive could retain the reader
task and socket.

Startup also waits a fixed 500 ms after registering rules so asynchronous
subscriptions can settle. A fixed delay is not a readiness guarantee and can
miss early events on a slow connection.

**Recommendation:** Add an async close operation to the backend contract and
await it from teardown. Make subscription setup awaitable or expose an
explicit readiness signal instead of sleeping for a fixed interval.

### 3. Some configuration and clock state is process-global

Property overrides mutate module-level tables, and log timestamps use a
module-global clock callback. If multiple runners with different property
overrides or clocks share a process, they can affect one another.

This is not necessarily a problem for the current one-runner CLI, but it matters
for embedded or multi-instance use.

**Recommendation:** Scope property tables and display-clock behavior to a
runner instance, or explicitly document that only one configured runner per
process is supported.

### 4. `runtime.py` is the main maintainability hotspot

`runtime.py` contains rule registration, dispatch, event matching, timers,
persistence, device resolution, HASS property reads/writes, and several public
facades. Centralization is understandable at MVP size, but it makes unrelated
changes increasingly coupled.

**Recommendation:** Avoid splitting solely for line count, but extract stable
responsibilities as they evolve: dispatch/subscription indexes, scheduler,
HASS property resolution, and persistent-variable storage are natural seams.

### 5. The fake backend is not a real-HASS contract test

`FakeHass` is valuable for language and rule semantics, but it cannot validate
that real integrations accept a service payload or that WebSocket reconnect
works end-to-end. The WebSocket tests currently use mocked methods and do not
connect to a live server.

**Recommendation:** Keep the fake tests as the fast default, and add a small,
opt-in live-HASS smoke test for connection, subscription, service calls, and
recovery after disconnect.

### 6. Persistent variable failure behavior deserves attention

`$var` values are written directly to a JSON file, and malformed JSON is
silently ignored on load. An interrupted write can therefore leave a corrupt
file and silently reset persistent values on restart.

**Recommendation:** Use an atomic write/replace pattern and report a corrupt
vars file explicitly. Document what persistence guarantees the runtime
provides.

## Improvements to `ARCHITECTURE.md`

The document is a good high-level map. The following additions would make it
more useful as an implementation guide:

1. **Startup and shutdown sequence.** Show config and property loading, rule
   include/directive expansion, HASS state/registry/config fetch, timezone and
   location setup, rule registration, subscription readiness, startup rules,
   and teardown.
2. **Failure and task lifecycle.** Explain whether registration errors skip a
   rule or stop startup, how exceptions after `await` are surfaced, and what
   `disable`, `single`, cancellation, and `BREAK` do to in-flight work.
3. **State and persistence ownership.** Describe the HASS state cache,
   state-change-to-sourceTrigger flow, script globals versus trigger variables
   versus `$var`, and the `$var` file's load/save behavior.
4. **Clock guarantees and limits.** Distinguish the real and virtual clocks,
   describe timezone handling, and state the current startup-offset/DST
   limitation so the scheduler is not mistaken for fully zone-aware timing.
5. **Test boundaries.** State which behaviors are covered by `FakeHass`,
   mocked WebSocket tests, and any live-HASS tests; the fake is not a substitute
   for validating real service semantics.
6. **Execution and trust boundary.** Explain that generated Python is executed
   in-process and that EventScript is not a sandbox for untrusted rule authors.
7. **Compilation entry points.** Clarify that runtime rule files use async
   evaluation for top-level actions, while the synchronous evaluator is also
   available as a separate API. “Name resolution at compile time” could be
   renamed to distinguish code generation from `env` lookup at runtime.

The design spec's proposed package-layout section also still describes
`ws.py` as a future module and lists a `triggers.py` that does not exist. It
should be aligned with the implementation or clearly marked as historical.

## Overall assessment

The compiler/backend split and deterministic test seam are strong foundations.
Prioritize reliable async error reporting and explicit backend lifecycle
management before investing in finer modularization. The architecture
document is already useful; a startup/shutdown walkthrough and explicit
failure, state, and testing guarantees would make it substantially easier for a
new contributor to understand the real runtime.

