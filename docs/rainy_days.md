# Rainy days

Ideas, rough edges, and deferred optimizations — written down so they are not
lost, but not yet scheduled.

## Event dispatch: sub-index literal `#event` fields

**Context.** ER7 routes every trigger as a `sourceTrigger` event and dispatches
via a composite hash with fallback to coarser keys: `device+id+prop` →
`device+id` → `device`. The goal is to find candidate rules for an incoming
event without scanning all rules.

EventRunner already does the equivalent multi-level lookup for `device` events
in `_matching_rules`:

- `_central_subs[(id, property)]` — `:central` / `:key` triggers (exact).
- `_entity_subs[(entity, field)]` — `:prop` triggers materialized from
  `state_changed`.
- `_event_subs["device"]` — raw `#device{…}` heads (coarse fallback).

Then it dedupes and sorts by `rule.id` to restore declaration order.

**Gap.** A raw `#device{id='b1', property='centralSceneEvent'} => …` head (or any
`#event{…}` head with literal fields) is indexed only under its event *type*,
not its literal fields. So every such rule is a candidate for any event of that
type, and `_match_event` filters them. That is the one spot where ER7's
field-pattern hash narrows the candidate set further than we do.

**Proposed fix (one mechanism, reused).** In `_scan`, when an `#event` head has
**literal** (non-`$var`) `id` and/or `property` fields, index it under a finer
key — `(event_type, id, property)` — and have `_matching_rules` try the finer
keys first, falling back to the coarse `event_type` bucket. This is not a new
per-trigger special case; it generalises the existing index.

**Caveat.** The shipped button examples already use `:central` / `:key`, which
are already O(1), so this only pays off for rules written as raw `#device{…}`
heads. At current rule counts it is a micro-optimization, but it is a clean,
self-contained change if we want the scale guarantee.

Status: **idea** (not implemented). Add a test that the coarse fallback still
works if/when it lands.
