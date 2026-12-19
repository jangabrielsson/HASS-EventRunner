# 4. Lenient value semantics (coercion)

Status: Accepted
Date: 2026-12-19

## Context

HASS entity `state` and `attributes` are strings/dicts; ER7's device model
reports typed values (`value` is numeric for a sensor, boolean for a switch).
Rules should not need explicit `tonumber`/`tostring` calls.

## Decision

Property reads are **lenient** and coerce on the ER7 device model:

- a dimmable `light` (one with a `brightness` attribute) reports `:value` as
  brightness scaled from HASS 0-255 to **0-100**;
- otherwise `on`/`true` → `True`, `off`/`false` → `False`, a numeric state →
  `float`, anything else stays a string;
- comparisons coerce both sides numerically where possible and fall back to
  string/boolean ordering.

## Consequences

- (+) Fewer runtime type errors and less boilerplate in rules.
- (−) Coercion can mask an unexpected string state (e.g. `"unavailable"` reads
  as the string `"unavailable"`, not a number) — callers that care must be
  explicit. The fallback path (`unknown prop` → `attributes[prop]` or `None`)
  is deliberately predictable rather than an exception.
