# Architecture

How EventRunner works, end to end. This is the "why and how" complement to the
design spec ([`ER-spec.md`](ER-spec.md)) and the language reference
([`es-reference.md`](es-reference.md)).

## Big picture

EventRunner turns EventScript rule files (`.es`) into **async Python** and runs
them against Home Assistant. There is no interpreter: each rule is compiled to a
Python coroutine function, and the runtime drives it with asyncio.

```text
.es source ──read_rules──▶ split into rules/statements
                          │  (column-0 lines + %% directives)
                          ▼
                     tokenizer ──▶ parser ──▶ AST ──▶ codegen ──▶ Python source
                                                                    │
                                                                    ▼
                                                   exec → async def _rule(env, event)
                                                                    │
                                                                    ▼
                                          EventRunner registers, subscribes, runs
```

The pipeline is deliberately a compiler, not a tree-walker: the per-fire cost
is running compiled Python, not re-parsing or interpreting EventScript.

## Compile pipeline

`src/eventrunner/compiler/` holds the four stages:

1. **`tokenizer.py`** — turns source into tokens. Comments (`--`) and whitespace
   are dropped; keywords, symbols, numbers, strings, and time/duration literals
   become typed tokens. No state is kept between lines.
2. **`parser.py`** — a recursive-descent parser producing the AST
   (`ast.py`). One rule is `cond => action` (or `when cond then action`);
   expressions are Pratt/precedence-climbed (`or`, `and`, `??`, comparisons,
   arithmetic, unary, postfix `:prop` / `.field` / `[i]` / `(args)` / `->`).
   Statements cover `return`, assignment, `local`, `if`/`for`/`while`/`repeat`,
   and property writes.
3. **`ast.py`** — frozen dataclasses for expressions, statements, `Rule`,
   and `Lambda`.
4. **`codegen.py`** — walks the AST and emits Python source:
   `generate_rule(rule, tvars)` → `async def _rule(env, event): …`, and
   `generate(stmts)` → `def _script(env): …` for bare top-level statements.

**Name resolution at compile time.** A bare identifier compiles to `env.<name>`
(the `Env` object resolves it to a script variable, a `defvars` binding, or a
builtin at access time). Trigger variables compile to `env.get_trigger(name)`,
and `local` names to plain Python locals. `:prop` compiles to
`env.get_prop(<obj>, "prop")` for reads, `env.act(<obj>, "verb")` for actions,
and `env.set_prop(<obj>, "prop", value)` for writes. `wait(sec)` compiles to
`await env.sleep(sec)`.

**Lambdas/functions** compile to Python lambdas (`->` expression body) or hoisted
`def`s (`function … end` statement body); a body with `wait`/`service`/`:verb`
becomes an `async def`, and call sites go through a `maybe_await` helper so a
callee may be sync or async.

## Runtime

`src/eventrunner/runtime.py` holds `EventRunner`, `Env`, and `Rule`.

- **`Env`** is the `env` object rules see. Attribute reads fall back through the
  script-variable store, `defvars`, solar constants (`sunrise`/`sunset`), `now`,
  `midnight`, and finally the injected builtins.
- **`Rule`** wraps the compiled `fn` plus metadata (source, group, `single`,
  disabled). `Rule._start_task` creates an asyncio `Task` per firing;
  `Rule._invoke` runs `await fn(env, event)` and unwraps the first return value.

**Registration** (`_add_rule`) scans the head with `_scan` to find its *trigger
atoms*, subscribes to each, and indexes the rule so an incoming event can find
it without scanning all rules. See *Dispatch* below.

## Dispatch

This is where the ER7 `toHash`/`fromHash` idea lives, adapted to HASS.

`_scan` walks the head AST and yields trigger atoms; each atom subscribes the
rule under a hash map:

| atom | example | index |
|---|---|---|
| `event` | `#device{…}` | `_event_subs[event_type]` |
| `entity_prop` | `light:value` | `_entity_subs[(entity_id, field)]` |
| `central` | `'b1':central` / `:key` | `_central_subs[(device_id, property)]` |
| `tvar` | trigger variable `go` | `_tvar_subs[name]` |
| `localvar` | `$var` | `_localvar_subs[name]` |
| `daily`/`interval`/`between` | `@07:00` / `@@30` / `T1..T2` | self-scheduled asyncio timers |

At dispatch, `_matching_rules` looks candidates up by the event's shape (O(1)
hash lookups), dedupes, and sorts by `rule.id` to restore **declaration order**.
`_dispatch` starts each in order; a rule returning `BREAK` stops the rest. Time
triggers never go through the event path — each is a per-rule asyncio timer.

A HASS `state_changed` event is translated by `_on_state_changed` into
per-changed-field `device` sourceTrigger events, which then hit the
`_entity_subs` / `_central_subs` indexes.

Known gaps in this area are recorded in [`rainy_days.md`](rainy_days.md).

## Device and entity resolution

A rule object is an evaluated expression — a **string** reference. Strings
resolve in `_resolve_device` / `_resolve_entities`:

1. `device_id=…` → device by id (hashed).
2. `room/name` → device in that area (`/name` = no area).
3. `a.b.c` (dotted) → walk a bound table to a value, then re-resolve.
4. `name` → device by camelCase auto-name or raw HASS name.
5. otherwise → a raw entity id (`light.kitchen`).

`_target_entities` maps a device to its concrete entity: a `:prop` read/write
uses the entity whose **facet** matches that property (`:bat` → battery), else
the **primary** entity; a verb acts on the primary entity.

`device.py` builds the `DeviceTable` once at `refresh_registry()`:
`_by_id` (device id → device) and `_names` (auto-name → device id) are hashes;
raw HASS name and `room/name` are currently linear scans (see
[`rainy_days.md`](rainy_days.md)).

## HASS integration

`src/eventrunner/hass/` defines a `HassBackend` seam with two implementations:

- **`FakeHass`** — an in-process HASS for offline/tests, driven by a
  `VirtualClock` you `advance()` manually. Seeds a small demo house.
- **`WebsocketHass`** — the real backend over the HASS WebSocket API
  (`websockets`): state/registry fetch, event subscription, `call_service`, and
  a REST fallback for state writes. It reconnects and re-subscribes after a
  disconnect.

The clock (real wall-clock with a HASS-timezone offset, or a virtual clock)
and solar (NOAA `sunrise`/`sunset`, timezone-aware) live outside the backend.

## Concurrency model

- Each rule firing is an asyncio `Task`; overlapping firings are allowed by
  default. `single` limits a rule to one run at a time.
- `wait(sec)` suspends only that rule's task (a virtual-clock sleep offline, a
  real `asyncio.sleep` online).
- `BREAK` stops dispatch only for the synchronous portion — a rule that has
  already `await`ed keeps running in the background.
- Persistent `$var`s and trigger variables are shared state read through `env`;
  writes are synchronous, and trigger-variable writes re-fire subscribed rules.

## Performance characteristics

- **Compile once, run fast**: rules are Python functions; no EventScript is
  interpreted per fire.
- **Dispatch is indexed**: candidates come from hash lookups keyed by trigger
  atom, then a small sort for declaration order.
- **Device lookup is mostly hashed**: `device_id=` and auto-names are O(1);
  `room/name` and raw names are linear (see [`rainy_days.md`](rainy_days.md)).
- **Time triggers are per-rule timers**, not a shared scan.

The two deferred micro-optimizations (literal `#event` field sub-indexing, and
hashing `room/name` + raw names) are recorded, with rationale, in
[`rainy_days.md`](rainy_days.md).
