# 3. Binding model: `defvars` paths and raw `entity_id`s

Status: Accepted
Date: 2026-12-19

## Context

ER7 binds rule names to numeric device ids via `defvars` (the HomeTable). HASS
entity ids are dotted strings (`domain.object_id`). A name in a rule resolves at
compile/registration time (ER7's `scanHead`), which raises the question of how
to disambiguate "a name in my HomeTable" from "a literal entity id".

## Decision

A name that is the object of a `:prop` access resolves in this order:

1. **`defvars` path** — walk the dotted name through the binding table (leaf
   string = entity id, leaf list = collection, nested table = namespace). A
   defined binding **always wins**.
2. **raw `entity_id`** — if the name is not bound and has exactly one dot
   (`domain.object_id`), treat it as a literal entity id (`light.kitchen:on`).
3. **variable** — otherwise a plain script variable (trigger/global/local).

A bare name *not* followed by `:` never hits the binding table (it is a plain
variable), the same split ER7 makes between the HomeTable and script variables.
A quoted string (`"light.kitchen"`) is the escape hatch to force a raw entity id
when a binding would otherwise shadow it.

## Consequences

- (+) Compile-time binding, matching ER7's deterministic `scanHead` behaviour.
- (+) Most ambiguity is removed by the "exactly one dot" rule: HASS entity ids
  have exactly one dot, so a multi-segment name (`kitchen.light.roof`) can only
  be a `defvars` path (or a compile error).
- (−) A one-dot name that is both a binding path and a real entity id is
  shadowed by `defvars`; the quote escape hatch covers the rare collision.
