# 1. Compile EventScript to Python (asyncio), not a CSP VM

Status: Accepted
Date: 2026-12-18

## Context

EventRunner7 (ER7) compiles EventScript to a continuation-passing (CSP) VM
because the HC3's Lua runtime cannot dynamically load Lua or use coroutines.
Porting that VM to Python would reimplement what Python already provides.

## Decision

Compile EventScript rules to **Python source**. `wait(sec)` becomes
`await asyncio.sleep(sec)`; Python's task cancellation provides `single` for
free; the "runtime" shrinks to a small host library (`EventRunner` + `env`).
One codegen, two entry points: AOT `eventrunner compile` emits `.py`, and
`eventrunner run` / `eval` compile in memory.

## Consequences

- (+) Much smaller runtime; reuses Python's async machinery, tooling and tests.
- (+) Rule modifiers like `single` map to cancelling the previous
  `asyncio.Task`.
- (−) The codegen must emit correct `async def` + `await` code; subtle async
  bugs become codegen bugs.
- (−) `wait()` is inherently async, so rules and the builtins they call are
  coroutines.
