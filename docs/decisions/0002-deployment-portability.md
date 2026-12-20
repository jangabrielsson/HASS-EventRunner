# 2. Deployment portability: standalone, add-on, in-process integration

Status: Accepted
Date: 2026-12-19

## Context

EventRunner runs today as a standalone process talking to HASS over WebSocket. Two
future deployment shapes are on the table:

- **HASS add-on** (Supervisor container): keeps the standalone process model,
  runs in a container, writes state under `/data`.
- **In-process custom component / integration**: runs inside HA's own asyncio
  loop with direct access to the `hass` object (registries, states, services,
  `async_track_state_change`).

Both should be reachable from the same rule engine without a rewrite.

## Decision

Keep the engine backend-agnostic and avoid owning process-level concerns:

1. **Backend seam.** The rule engine talks to HASS only through the
   `HassBackend` ABC (`get_state(s)`, registries, `call_service`,
   `set_state_async`, `subscribe`). A new in-process backend implements it
   against `hass`; the WebSocket backend stays for standalone/add-on.
2. **Loop ownership.** The library must not call `asyncio.run()`. `app.run()`
   stays an awaitable coroutine; the CLI is the only loop owner.
3. **Clock seam.** Wall-clock/time logic goes through the `Clock` interface. An
   integration can supply a `Clock` backed by HA's scheduler (timezone/DST
   aware) without touching the rule engine.
4. **Injected paths and config.** URL, token, rules and vars paths are
   config-driven and config-relative; never hardcode `~`, `cwd()`, or a
   `.hass_token` default. Add-on writes to `/data`; integration uses
   `hass.config.path` / `hass.helpers.storage`.
5. **Backend-local event diffing.** Translating `state_changed` into
   change-only device events is the WebSocket backend's job (raw subscribe +
   diff). The in-process backend will use `async_track_state_change` (exact
   old/new) instead, so the diff must not leak into `EventRunner`.

## Consequences

- (+) Standalone, add-on and integration all build on the same engine.
- (+) The `HassBackend` + `Clock` seams are already in place; the main work for
  an integration is one new backend implementation.
- (−) Small future-proofing refactors remain (none change behaviour today):
  - route `builtins.log` / `runtime` status / `app` status through
    `logging.getLogger("eventrunner")` instead of `print()`;
  - give `app.run()` an injectable shutdown event and cancel all tracked tasks;
  - centralize task/subscription registration for `async_unload` teardown;
  - disable ANSI colours when stdout is not a TTY.
