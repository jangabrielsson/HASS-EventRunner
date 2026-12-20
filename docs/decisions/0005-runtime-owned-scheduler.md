# 5. Runtime-owned scheduler + virtual clock

Status: Accepted
Date: 2026-12-19

## Context

ER7 schedules time events as events in its own event model. HASS has its own
scheduler (`time_changed`, `async_track_utc_time_change`). EventRunner needs
deterministic, offline-testable time triggers without depending on a real clock.

## Decision

The runtime owns its scheduling through a `Clock` seam (now / sleep /
one-shot `call_later`), with two implementations:

- **`RealClock`** — asyncio monotonic clock, used by the CLI/service.
- **`VirtualClock`** — a deadline-ordered clock advanced manually with
  `advance()`, used by tests so `@07:00` and `wait(2min)` run instantly and
  deterministically.

Time triggers (`@HH:MM`, `@@interval`, `T1..T2`) register on the clock and
emit **no** sourceTrigger event; they stay on the scheduler. Only entity/custom
events flow through the event bus.

## Consequences

- (+) Fully deterministic tests (ER7's flua `--step` idea), one seam, two
  clocks.
- (−) Wall-clock triggers are timezone/DST-naive on the real clock. A future
  in-process integration can supply a `Clock` backed by HA's scheduler without
  touching the rule engine (see ADR-0002).
