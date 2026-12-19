# 6. Rule modifiers deferred out of the MVP

Status: Accepted
Date: 2026-12-19

## Context

ER7 has a family of rule modifiers (`single`, `since`, `debounce`, `cooldown`,
`every`, `first_in`) that gate when a rule re-fires. They are independent of the
core trigger/action loop.

## Decision

All rule modifiers are **deferred** out of the MVP. `wait(sec)` is *not* a
modifier and stays in scope. They will be reintroduced as small gates around
the generated function once the core loop is stable — `single` maps naturally to
cancelling the rule's previous `asyncio.Task`.

## Consequences

- (+) Smaller, easier-to-verify MVP.
- (−) Rules that rely on modifiers cannot be ported verbatim until they land;
  they must be reworked or postponed.
