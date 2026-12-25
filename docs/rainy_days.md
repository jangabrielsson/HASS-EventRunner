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

## Device/entity string lookup: hash `room/name` and raw names

**Context.** A device reference string resolves to a `Device` in
`runtime._resolve_device` / `device.DeviceTable`. The lookups are split:

- `device_id=…` → `DeviceTable.by_id` → `self._by_id` dict — **O(1)**.
- camelCase auto-name → `DeviceTable.by_name` → `self._names` dict — **O(1)**.
- dotted binding (`a.b.c`) → `_lookup_binding` walks script-var/defvars dicts —
  **O(path length)**.
- raw HASS name (`"Kitchen light"`, not the auto-name) → `by_name` falls back to
  a **linear scan** over all devices.
- `room/name` → `_room_device` scans `self._areas` for the area id and then
  `DeviceTable.all()` for the device, calling `to_identifier` per item and
  allocating a fresh list — **O(areas + devices)**.

**Why it matters.** `_resolve_device` runs in the fire path, not just at
registration: a rule head/action calls it via `env.get_prop` / `env.act` on
every trigger. So a `'kitchen/kitchenLight'` or raw-name rule pays an O(devices)
scan per fire; `device_id=` and auto-name rules do not.

**Proposed fix (more indexes, no special cases).** Build two hashed indexes in
`DeviceTable.from_registries` — `(area_id, identifier) → device` and
`raw_name → device` — and have `by_name` and `_room_device` use them instead of
scanning. Removes the remaining linear lookups from the hot path. Note
`_room_device` also needs the area name→id index (it currently scans `_areas`).

**Caveat.** At tens-to-low-hundreds of devices this is negligible; it only pays
off at scale or for very chatty rules.

Status: **idea** (not implemented).

## VS Code extension: language server (diagnostics + completions)

**Context.** The extension in `vscode/` provides syntax highlighting only (a
TextMate grammar), plus bracket auto-closing and indentation rules. It has no
inline diagnostics or completions.

**What's wanted.** Inline parser/compiler errors (red squiggles with
line/column, matching the runtime's source-map error style), and completions
for devices, entity ids, `:properties`, and verbs.

**Why it's deferred.** The compiler is Python and the extension is JavaScript,
so inline diagnostics need either a Python language server (LSP) driving the
existing compiler, or a JavaScript port of the tokenizer/parser — plus the VS
Code client wiring. That is a project of its own, not a small fix.

**Minimal first cut (if scoped down).** "Compile on save + show errors": run
the CLI `compile` from the extension (spawn Python) and surface the failures as
problems. This reuses the existing compiler unchanged and defers a full LSP.

Status: **deferred** (editor work). See
docs/reviews/architecture-review-12-25.md and docs/reviews/review-24-12.md.

## Sourcemap + source-mapped debugger

**Idea.** Add a source map from generated Python back to EventScript, then use
it both for error reporting and (eventually) for a VS Code debugger that runs
the Python debugger but shows EventScript.

**Stage 1 — sourcemap (foundation).** Today the AST carries no source positions
and the codegen emits Python lines without tracking their originating ES line.
Add file/line/column to the AST (from tokenizer/parser), and have codegen tag
each emitted line with its ES source, producing a `python_line → (es_file,
es_line)` map. This is not optional: it is the same thing needed to upgrade
compile/runtime errors to `file:line:col` with a caret.

**Stage 2 — LSP diagnostics.** With the map, a "compile on save → problems"
extension reuses the existing compiler to show ES-line errors (see the
language-server entry above).

**Stage 3 — source-mapped debugger.** A Debug Adapter that wraps `debugpy` and
applies the map both ways: ES breakpoint → Python line; Python frame → ES line
(show ES source, highlight the current line). The fiddly parts: writing the
generated Python to a real file (rules are `exec`'d under `"<rule>"`), the
event-driven "attach and break when a rule fires" UX, and variable translation
(`env.light` → `light`; a first cut exposes `env` raw). This is the largest and
most speculative of the three.

Status: **idea** — do stages in order; stage 1 also pays for error reporting.
