# ER-spec — EventRunner-style rules for Home Assistant

Status: **draft** — MVP scope and the core design decisions are locked (§9);
❓ marks the few items still open.

## 1. What this is

Port the *spirit* of EventRunner 7 (ER7) — the rule DSL, event matching, and
`wait`-based async actions — to Home Assistant (HASS), as a Python extension.

ER7 exists as a Lua compiler + a continuation-passing (CSP) VM because the HC3's
Lua runtime can't dynamically load Lua or use coroutines, so ER7 implements its
own concurrency. **Python already has `asyncio`, so we don't need the CSP VM.**
The bet that drives this whole design:

> **Compile EventScript to Python source. `wait(sec)` becomes
> `await asyncio.sleep(sec)`, and Python's task cancellation gives us `single`
> for free. The ER "runtime" shrinks to a small host library.**

We start from an **MVP**, and we run it against an **emulated HASS** (no real
instance, no WebSocket) so development and tests are deterministic and offline.

## 2. Goals / non-goals

### In scope (MVP)

- Rule syntax: `cond => action` and `when cond then action`.
- Conditions: entity property reads, comparisons, `&` / `|` / `!`, time
  windows `T1..T2`, custom events `#name{...}` with `$var` pattern binding and
  constraints.
- Time triggers: `@HH:MM` daily, `@@interval` interval, `@{t1,t2,...}`, and
  solar `@sunrise` / `@sunset` / `@dawn` / `@dusk` (with `+HH:MM` offsets).
- Actions: assignment, `if/else`, `for`, entity control (`:on`, `:off`,
  `:toggle`, `:open`, `:close`), `log`, `post`, and `wait(sec)`.
- Trigger variables (`er.triggerVars.x`), rule groups, `enable`/`disable`.
- Emulated HASS backend: entity state store, services, events, **virtual
  clock** for deterministic tests.
- A command line: `run` (compile+run rules), `compile` (emit `.py`), `sim`
  (emulated HASS). (Names TBD.)

### Deferred (design the seam, don't build yet)

- The long tail of EventScript: list comprehensions, `case`, named scenes,
  HTTP helpers, templates, the `weather` object, `dim`, partition and
  thermostat specifics.
- Rule modifiers (`since`, `debounce`, `cooldown`, `every`, `first_in`) —
  revisit once the core loop works (`single` is implemented).
- `recompile()`, head-purity enforcement, fine-grained `disableOnError`,
  `BREAK`, and `again()`.

## 3. The two models and how they map

| Concept | ER7 / HC3 | HASS |
|---|---|---|
| Addressable thing | device (numeric `id`) | entity (`domain.object_id`, e.g. `light.kitchen`) |
| Read state | `device:property` | entity `.state` (str) + `.attributes` (dict) |
| Change notification | source-trigger event `{type='device', id, property, value}` | `state_changed` event (`entity_id`, `old_state`, `new_state`) |
| Control | `fibaro.call(id, action, ...)` | service call `domain.service(entity_id=..., ...)` |
| Custom event | `#name{...}` (`{type='name', ...}`) | event bus event `name` with `data={...}` |
| Global/trigger var | Fibaro global / `triggerVars` | runtime-internal store (see §6) |
| Clock | HC3 `os.time()` | scheduler / `time_changed` |

### 3.1 Binding names → entities

ER7 binds names to devices with `defvars` (the HomeTable). HASS-EventRunner
binds names in the rules file itself: a bare assignment is both a variable and
a binding, so the `.es` file is the single source of truth.

```text
btn     = 'device_id=…'              -- a device
kitchen = {light = 'light.kitchen'}  -- a nested table (room)
```

Shared definitions live in a separate file and are pulled in with `%%include`.

A name in a rule resolves at **compile/registration time** (compile-time
binding, exactly like ER7's `scanHead`). The object of a `:prop` access is an
expression: a bare name evaluates to its bound value (script variable first,
then `defvars`), while a string literal is a device/entity reference. Device
references are strings:

- `'device_id=…'` — a literal device id (unambiguous).
- `'room/name'` — a device named `name` in area `room` (`'/name'` = no area).
- `'name'` — a device name (camelCase auto-name or raw HASS name; ambiguous).
- `'light.kitchen'` — a raw entity id.

A bare name is **never** auto-resolved to a device: ``kitchenLight:on`` is a
variable read (nil unless bound). Bind it first — ``kitchenLight =
lookupDevice(…)`` or ``kitchenLight = 'device_id=…'``.

`lookupDevice(room, type, name)` returns the first matching device's
``device_id=…``, for building bindings programmatically.

`defvars` remains as a Python-only API (ER7 parity and the test seam); it is
not exposed through `eventrunner.toml`. A bare assignment in the file beats a
`defvars` entry with the same name.

### 3.2 Property vocabulary

`obj:prop` reads/writes go through an adapter layer (ER7's `Props.lua` /
`addStdProp`, in Python). The MVP ships a small table; anything unknown falls
through to a generic rule (see below).

| ER property | Read (expression) | Write/action (statement) | HASS mapping |
|---|---|---|---|
| `value` | light: `brightness` as 0-100 if dimmable, else coerced (on/off → bool, numeric → number, else string); cover: `current_position` | light: turn_on/turn_off (+ `brightness` 0-255); cover: set_cover_position; else set state (sim) | entity state / attributes |
| `state` | `state == "on"` (bool) | set state (sim) | entity state |
| `isOn` / `isOff` | `state == "on"` / `"off"` | — | |
| `breached` / `safe` | "active" state (`"on"`/`"open"`/`"unlocked"`, domain-aware) | — | domain-aware predicate |
| `isOpen` / `isClosed` | `state in ("open", ...)` / `("closed", ...)` | — | |
| `temp` | `current_temperature` (climate) else state | `climate.set_temperature` | attribute / state |
| `position` | `current_position` (cover) | `cover.set_cover_position` | attribute |
| `brightness` | `brightness` (light) | `light.turn_on` + `brightness` 0-255 | attribute |
| `color` | `rgb_color` (light) | `light.turn_on` + `rgb_color` | attribute |
| `temperature` | `color_temp` (light) | `light.turn_on` + `color_temp` | attribute |
| `volume` | `volume_level` scaled 0-100 (media_player) | `media_player.volume_set` (0-1) | attribute |
| `on` / `off` / `toggle` | — (action only) | turn on/off/toggle | `turn_on`/`turn_off`/`toggle` (near-universal) |
| `open` / `close` / `stop` | — (action only) | open/close/stop | domain-aware (`cover.*_cover`, `valve.*_valve`, `lock.lock/unlock`) |
| `play` / `pause` / `next` / `previous` | — (action only) | media transport | `media_player.media_*` |

Actions resolve per entity **domain** (not device class): a verb is looked up in
a domain table first, then falls back to the generic map. That is how `stop`
means `cover.stop_cover`, `valve.stop_valve`, and `media_player.media_stop`
respectively, and `open`/`close` mean the right service on cover vs lock vs
valve. The table grows as integrations appear (ER7's per-device-type action
classes, flattened to the HASS domain axis).

Reads and writes are likewise domain-aware. Attribute-backed props read from
the HASS attribute name (`temp`→`current_temperature`, `position`→
`current_position`, `color`→`rgb_color`, `temperature`→`color_temp`), and a
write maps to the domain's service (`cover.set_cover_position`,
`climate.set_temperature`, `light.turn_on` + `brightness`/`rgb_color`). The
`temp` facet on a *climate* reads the attribute, while on a temperature *sensor*
it reads the entity state — the facet layer has already picked the right entity.

`:value` is the ER7 **main value** and is an *alias* for the real property
name where one exists: a dimmable light's `:value` ≡ `:brightness` (both
0-100), a cover's `:value` ≡ `:position`. Where no more-specific name exists
(switch, sensor, binary sensor, climate), `:value` is the coerced state.
`brightness` is therefore reported on ER7's 0-100 scale, not HASS's raw 0-255.
The explicit names (`brightness`, `temp`, `position`) read/write the same value
and exist for rule readability, mirroring ER7's property aliases.

The whole vocabulary (facets, attribute names, action verbs) lives in
`src/eventrunner/props.py`. A user can override or extend it without editing source
by pointing `eventrunner.toml` at a props file (`[runner] props_file = "props.toml"`);
the file merges over the built-in tables — see `examples/app/props.toml` for the
schema. Transforms (scaling/coercion) stay in code and are referenced by name.

Value semantics are **lenient** (locked §9.3). A ``:value`` read follows the
ER7 device model:
- a dimmable `light` (one with a `brightness` attribute) reports the
  brightness scaled from HASS 0-255 to **0-100**;
- otherwise `on`/`true` → `True`, `off`/`false` → `False`, a numeric state
  → `float`, and anything else stays a string.

A ``:state`` read coerces the raw HASS state like ``:value`` (on/off → bool,
numeric → float, else the string), with ``unavailable`` / ``unknown`` staying
`nil` (falsy). ``:isOn`` / ``:isOff`` are the explicit on/off boolean tests.
Comparisons coerce both sides numerically when possible and fall back to
string/boolean ordering; no explicit `tonumber` calls in rules.

**:trigger** — a head suffix that fires on a value event *regardless of the
value*. `star:state:trigger => …` subscribes to the `state` field and always
evaluates the head true, so the body runs on both the on and off edges. The
bare form `star:trigger` is ER7's shorthand for `star:value:trigger`. It is the
idiomatic way to say "on any change" (more robust than `:prop ~= nil`, which
misses props whose value goes `nil`, e.g. a light's `:color_temp` when off).

**Lists** (`{a,b}:prop`) map the property over the members and reduce: `mapOr`
(any) for `isOn`/`breached`/`isOpen`, `mapAnd` (all) for
`isOff`/`safe`/`isClosed`. Every other property maps to a 1-based list of
values (`{a,b}:value` → `{a:value, b:value}`). Actions and writes apply to
every member (`{a,b}:on`).

Fallbacks (mirrors ER7 extensibility):
- unknown `obj:prop` read → `attributes[prop]` if present, else `None`.
- unknown `obj:prop = v` write → generic `set_state` / domain service.
- extensibility hooks (`add_prop`, `define_prop_class`) are design goals, not
  MVP.

This table is the **locked MVP vocabulary**; grow it as integrations appear.

### 3.3 Device association (HASS registries)

HASS groups related entities under a **device** (metadata + an `area`), but the
`device_id` is *not* on the entity's state — it lives in the **entity
registry**, queried via `config/entity_registry/list` (WS) or
`GET /api/config/entity_registry/<id>`. The **device registry**
(`config/device_registry/list`) holds the device metadata.

This is how the HC3 "interfaces" model maps: a battery light is one HASS
device with several entities (`light.bulb` + `sensor.bulb_battery`), each
sharing one `device_id`. EventRunner fetches both registries once at startup
(`er.refresh_registry()`, called by the app) and exposes:

```python
er.device_of("light.bulb")           # -> device_id or None
er.device_entities("light.bulb")     # -> ["light.bulb", "sensor.bulb_battery", ...]
```

The snapshot is refresh-on-demand; new devices/entities appear after the next
`refresh_registry()` (or a restart). A later refinement can subscribe to
`entity_registry_updated` / `device_registry_updated` to keep it live.

### 3.4 Device model — the primary object

ER7/HC3 centers on *devices* (each with properties/interfaces); HASS centers on
*entities*, grouped into devices. This section makes the **device** the primary
object EventRunner users bind and trigger on, with entities as the implementation
behind each property. It **supersedes** the entity-centric spelling in §3.1/§4.2
for triggers; raw entities remain addressable for actions (§3.4.6).

#### 3.4.1 Device identity

A EventRunner device is identified by a stable string:

```text
'device_id=92ff95f7…'
```

It is hashable and unambiguous (which removes ER7's integer-vs-propObject
hashing problem), and it mirrors HASS's device registry exactly. Users normally
**do not** write the literal id — they bind a name through the HomeTable below.

#### 3.4.2 The HomeTable (auto-generated + helpers)

Startup builds a device table from the registries: one entry per HASS device
(`{id, name, area, entities}`) plus a generated identifier derived from the
device name — non-identifier characters stripped, camelCase where appropriate,
collisions disambiguated with a suffix.

A bare assignment in the rules file overrides an auto-name; `defvars` remains a
Python-only override layer. Helpers let users build mappings at a higher level
without touching ids:

```text
er.device('outdoorSensor')               -> 'device_id=…'
er.devices(name='outdoor')               -> ['device_id=…', …]
er.devices(room='garden')                -> ['device_id=…', …]
er.devices(type='sensor_temperature')    -> devices carrying a temperature entity
```

`room` is the HASS device's `area`; `type` is the `domain_deviceClass` string
from §3.4.3.

#### 3.4.3 Type → facet mapping

Each entity gets a **type** = `<domain>_<device_class>` (with a `customTypes`
override table for entities that lack a clean `device_class`). A small table
maps type → **facet name**, reusing ER7's property names for backward
compatibility:

| type | facet (ER7 name) |
|---|---|
| `sensor_temperature` | `temp` |
| `sensor_battery` | `bat` |
| `sensor_illuminance` | `lux` |
| `sensor_humidity` | `hum` *(verify ER7 name)* |
| `binary_sensor_motion` / `_occupancy` | `breached` |
| `sensor_power` / `sensor_energy` | `power` / `energy` |
| `light_rgb` / `light_dim` | `value` (+ `color`) |

The full table is a living list aligned against ER7's class props; HASS-only
types may add HASS-specific facets, and ER7-only props that don't map to HASS
can be dropped.

**Buttons** have no single HASS representation (a `button`/`input_button`
entity's state is a press timestamp, or the press arrives as a `binary_sensor`
toggle or a custom event), so `centralSceneEvent` is provided by **translation
rules**: a `post(...)` rule normalizes whatever HASS shape you have into the
ER7 `#device{property='centralSceneEvent', value={keyId=…, keyAttribute=…}}`
form. `id:central` then both *triggers* on that event and *reads* the last
value (`id:central.keyId`), matching ER7's `scanHead` mapping. `id:key` is an
alias that returns the concatenated ``"keyId:keyAttribute"`` string, so
`btn:key == '1:initial_press'` matches a single key press.

#### 3.4.4 Resolution: `dev:facet`

- read  `sensor:temp`        → device `sensor`, facet `temp` → its entity's value
- read  `sensor:bat`         → facet `bat`
- write `light:value = 40`   → the light's value entity
- act   `light:on` / `light:toggle` → the device's primary entity

A facet resolves to a sibling entity on the device (by type). Most facets are
aliases for the entity's primary `value` (`temp`, `bat`, `lux`); a few are
derived (`breached`/`safe`, `isOn`/`isOff`, `state`) — see `FACET_PROPERTY`.

#### 3.4.5 Events

A `state_changed` for an entity is translated to a **device** sourceTrigger whose
`property` names the ground-truth HASS location:

```text
#device{id='device_id=…', property='<entity_id>:<state-or-attribute>', value=<raw>}
```

so `sensor:temp > 20` and `#{id=sensor, property='sensor.outdoor_temperature:state', value='$>20'}` key on the same thing. Friendly facets are a **rule-side alias**; the event stays HASS-honest.

`property` accepts three spellings, resolved against the device in `id`:

```text
'temp'                           # facet alias -> the temp entity :state
'sensor.outdoor_temperature'     # entity only  -> defaults to :state
'sensor.outdoor_temperature:state'  # full form
```

`:state` is the default field; attributes are always explicit
(`light.bulb:brightness`). This replaces the entity-id form materialized in §4.2.

#### 3.4.6 Raw entity access (actions only)

Raw `entity_id`s remain addressable for **actions** — call a specific entity
function, write a specific attribute — but not for triggers. Triggers go
through the device + facet model.

## 4. EventScript → Python mapping

### 4.1 Core translation

| EventScript | Python |
|---|---|
| `cond => action` / `when cond then action` | an `async def` rule + trigger subscription |
| `wait(sec)` | `await env.sleep(sec)` |
| `&`, `\|`, `!` | `and`, `or`, `not` |
| `==`, `~=` / `!=`, `<`, `<=`, `>`, `>=` | same |
| `++` (string concat) | `+` (via a `concat` helper that stringifies) |
| `===`, `<>` (string pattern match) | `re.search` / `fnmatch` helper |
| `??` (nil-coalesce) | `a if a is not None else b` |
| `+=`, `-=`, `*=`, `/=` | same |
| `x:prop` read / `x:prop = v` write / `x:on` action | `env.get_prop(x, prop)` / `env.set_prop(x, prop, v)` / `env.act(x, "on")` |
| `{1,2,3}` / `{k=v}` | `[1,2,3]` / `{"k": v}` |
| `#name{k=v}` (event) | `Event("name", {"k": v})` + matcher |
| `@HH:MM`, `@@int`, `HH:MM..HH:MM` | scheduler registration / `env.in_window(...)` |
| duration literals `5s 30sec 5min 2h 1d` | seconds int |
| `log(fmt, ...)` | Python `log()` (keeps C-style `%` formatting — Lua and Python `%` are compatible) |

Time and introspection helpers (available as bare calls):

- `HHMM()` → current time-of-day as `"HH:MM"`; `HHMMSS()` → `"HH:MM:SS"`
  (both read the runtime's display clock, so they honour `clock`/offline speed).
- `deviceClass(dev)` → the device's class string (its primary entity type, e.g.
  `"light"`, `"sensor_temperature"`), or `nil` if unknown.
- `parent(entity)` → the `device_id=…` the entity belongs to, or `nil` if the
  entity is orphaned or not an entity.
- `devices()` / `entities(dev)` / `entityInfo(entity)` / `hasFacet(dev, facet)` /
  `facets(dev)` / `props(dev)` / `actions(dev)` / `lookupDevice(room, type, name)` /
  `hassInfo()` — the HASS/device introspection helpers (`facets(dev)` lists a
  device's facet names; `props(dev)` its readable properties; `actions(dev)` its
  verbs; `hasFacet(dev, 'bat')` is true when it has a battery entity).
- The same introspection is grouped under the built-in **`ER`** namespace:
  `ER.version`, `ER.hass`, `ER.devices()`, `ER.type(dev)`, `ER.entities(dev)`,
  `ER.entityInfo(entity)`, `ER.parent(entity)`, `ER.hasFacet(dev, facet)`,
  `ER.facets(dev)`, `ER.props(dev)`, `ER.actions(dev)`, `ER.lookup(room, type, name)`.
- `date("min hour day month wday")` → a cron guard (ER7 `dateTest`): boolean
  test on the current time. Conveniences `day(s)`, `month(s)`, `wday(s)` fill
  the leading `*` fields. Fields support `*`, ranges (`8-17`, wrapping
  `10-2`), lists (`1,3,5`), steps (`10/2`, `10-20/3`), names (`fri`, `jan`),
  and `last`/`lastw` on the day field. Used as guards: `motion:breached &
  wday('fri-sat') => …`.
- `exit(code)` → stop the run with the given exit code (default `0`), so a rule
  can terminate the process (useful for shell test scripts).

### 4.2 A rule becomes one async function + one subscription

ER7:
```lua
rule("when motion:breached then light:on; wait(2min); light:off")
```

Conceptual generated Python (the real codegen emits a function the runtime
`exec`s; `compile` mode dumps this to a `.py`):

```python
async def rule_1(env, ev):
    if env.get_prop("motion", "breached"):        # condition
        await env.act("light", "on")              # action: light:on
        await env.sleep(120)                      # wait(2min)
        await env.act("light", "off")             # light:off
```

Registration (compile time) records the trigger as an entity *property*; the
runtime subscribes to the raw HASS field behind it (`state`, `brightness`, …):

```python
register(rule_1, triggers=[("entity_field", ("binary_sensor.kitchen_motion", "state"))])
```

At runtime a `state_changed` event is **diffed** against the previous state, and
each changed field is materialized as a **device** sourceTrigger with the
ground-truth HASS location:

```python
Event("device", {"id": "device_id=…", "property": "binary_sensor.kitchen_motion:state", "value": "on"})
```

This is ER7's unified event model: `entity:prop`, `dev:facet`, and `#device{...}`
rules subscribe to and consume the *same* `#device{id, property, value}` events,
so "fire only on change" falls out naturally — a `light:value` rule is not run
when only `light:color` moved. The rule's condition then re-reads the current
value of the property.

### 4.2a Groups, `%%disabled`, `enable`/`disable`

A rule may carry a `%%group NAME` directive; `enable(name)` / `disable(name)`
(from a rule action, or `er.enable_group`/`er.disable_group` from the host)
toggle every rule in the group. `%%disabled` registers a rule in the disabled
state. A `%%name LABEL` gives a rule a log label (``rule 5 (label)``); a
`%%syscolor COLOR` colors its firing/wait (system) logs, and a `%%color COLOR`
sets the default color for its bare `log(...)` calls (an explicit
`log.<color>(…)` overrides). Colors use the `log.<color>(…)` names: ``blue``,
``yellow``, ``red``, ….

Rules are numbered by registration order (`rule.id`). When a rule's condition
is true the runner logs it, gated by its verbosity: `%%silent` → nothing,
`%%normal` → `rule N fired by <event>`, `%%verbose` → also the source and each
`wait(sec)` as `rule N waiting 120s`. The `<event>` is a short description
(trigger var, device property, custom event, schedule, startup, or manual).

Disabling is **destructive**: it cancels the rule's in-flight `asyncio.Task`s
(running or `wait`-ing) and every `post(event, time)` it has scheduled into the
future — each rule tracks its post timers in `_post_timers`. `enable()` only
clears the flag; a later trigger re-runs the rule fresh. This matches ER7's
`killTimers()`, which cancels both `setTimeout` timers and queued `postR` events.

### 4.2b `%%include FILE` (rules-file splicing)

The rules loader (`app.read_rules`) expands `%%include FILE` before splitting
directives/rules: the target file's lines are spliced in place, relative to the
including file's directory, recursively. Each file is expanded **once** (by
resolved path), so repeat includes and cycles are no-ops. File-level directives
(`%%clock`/`%%speed`/`%%exit`) are honored only from the top-level file; rule-level
directives in included files apply normally.

A `%%%directive` sets a **file-scoped default** for a rule directive (merged
under a per-rule `%%`, which wins). The expansion carries each line's source
file, so `%%%` defaults are scoped to the file that declared them — an included
file's `%%%silent` does not leak into its parent. This is plain file I/O, so it
works identically in the CLI and in a HASS add-on/native integration (the rules
live in the mounted/accessed config directory).

### 4.3 Event matching (`#name{...}`)

ER7:
```lua
rule("#myEvent{x='$v>8'} => log('x is %s', v)")
```

Compiles to a subscription on `myEvent` plus a matcher/guard that:
1. requires `data["x"]` to exist,
2. binds local `v = data["x"]`,
3. requires `v > 8`.

```python
@subscribe("myEvent")
async def rule_2(env, ev):
    v = ev.data.get("x")                  # bind
    if v is not None and v > 8:           # constraint
        log("x is %s", v)
```

Pattern matching is **one-sided**: the event is a ground term and the rule head
structurally matches it, binding `$vars` and applying constraints — Erlang
clause-head / Prolog predicate dispatch, not full bidirectional unification.
That makes a `#name{...}` rule a reusable *subroutine*: `post(#do_thing{arg=1})`
is a call, and `#do_thing{arg='$a>8'} => …` is a guarded clause. Nested tables
match and bind too (`#device{value={keyId='$kid'}}` binds `kid`).

### 4.3.1 Posting events (`post(...)`)

A rule action can emit a sourceTrigger event with `post(...)`. `#name{k=v}` is
shorthand for the table `{type='name', k=v, ...}` — both spellings compile to
the same dict, so they are interchangeable:

```text
button:value => post(#device{id=88, property='centralSceneEvent', value={keyId=1}})
button:value => post({type='device', id=88, property='centralSceneEvent', value={keyId=1}})
```

`post` dispatches a `device` event with that data, re-firing any rule written
against `#device{...}`. This is the primitive for ER7-compatibility shims: a
EventRunner-native event is mapped to the ER7 `#device` shape by a transformation
rule, then the (ported) ER7 rules listen for it unchanged.

### 4.3.2 Raw-event logging (`syslog(...)`)

`syslog` turns on diagnostic logging of the raw events EventRunner receives:

```text
#startup => syslog('HASS')          -- log the events EventRunner is subscribed to
#startup => syslog('HASS*')         -- additionally subscribe to '*' and log everything
#startup => syslog('sourceTrigger') -- log every sourceTrigger (unified event model)
```

- `syslog('HASS')` logs each `state_changed` and each subscribed custom event
  as `[YY-MM-DD][HH:MM:SS] [raw:<type>] <data>`.
- `syslog('HASS*')` subscribes to the HASS `*` stream (all events, including
  ones no rule references, e.g. `call_service`) and logs them once each. The
  `*` handler only logs — it never re-fires rules, so no double dispatch.
- `syslog('sourceTrigger')` logs the unified sourceTrigger stream as
  `[YY-MM-DD][HH:MM:SS] [sourceTrigger] {type=..., ...}` — i.e. every
  `#device{...}` (materialized from entity changes) and `#name{...}` event that
  reaches the rule bus. Internal triggers (trigger vars, local vars) are
  excluded; time triggers stay on the scheduler and emit no event.

### 4.4 Rule modifiers (deferred)

`single` is implemented (one run at a time — a re-trigger while the rule is
running or `wait`ing is ignored). The remaining modifiers (`since`, `debounce`,
`cooldown`, `every`, `first_in`) are **deferred** (locked §9.6); when they come
back they'll be small gates around the generated function — `since` /
`debounce` / `cooldown` to `env.sleep` timers. `wait(sec)` is *not* a modifier
and stays in scope.

### 4.4a `trueFor(duration, expr)` (function form of `since`)

`trueFor(duration, expr)` is the **function** spelling of the `since` modifier,
and it is in scope: ER7's `async.trueFor` delegates to the same `_sinceGate`
core as `since`. The inner `expr` is scanned as a trigger (so
`trueFor(00:05, light:isOn)` subscribes to `light:isOn`), while `trueFor`
itself is a stateful guard on the rule.

Semantics (mirrors `_sinceGate`):

- `expr` false → return false; cancel any pending window timer.
- `expr` true + a window timer already pending → return false (dedup).
- `expr` true + no timer → arm a one-shot timer for `duration`, return false.
- timer elapses → re-fire the rule; that run returns true, so the head (and
  any remaining pure guards) continues.

The state lives per rule call-site (`(rule_id, call_site)`), set via a
`contextvars.ContextVar` held for the duration of `Rule._invoke`. The timer
completion re-fires the rule with a synthetic event, so `trueFor`'s inner
condition should be a state-like test (property, trigger var, comparison) —
not an `#event{…}` atom (those bind from the current event and re-fire with
`None`).

`again(n)` is `trueFor`'s companion, valid only inside its action. It re-arms
the just-resumed gate and returns the re-trigger count (1-based), up to `n`
total: `trueFor(00:10, door:open) => log(..., 10*again(5))` fires at 10, 20,
30, 40, 50 minutes while the door stays open. The current gate is carried to
the action through a second `contextvars.ContextVar` set during the re-fire.

### 4.4b `once(expr)` / `once(expr, duration)` (rising-edge guard)

`once` is the ER7 rising-edge detector, **without** the midnight reset (that
reset was a daily-cycle hack). It returns true only on `expr`'s false→true
transition, with state per rule call-site (`(rule_id, call_site)`), like
`trueFor`.

- `once(expr)` — true on the edge; clears when `expr` goes false.
- `once(expr, duration)` — edge + cooldown: at most one true per `duration`
  (measured from the last fire), still requiring a fresh edge after the
  cooldown elapses. No calendar assumption, so night-shift "once per shift"
  uses the shift's own duration.

The inner `expr` is scanned as a trigger (like `trueFor`), so `once(go)` on a
trigger variable re-fires on both the true and false transitions — the false
transition is what clears the edge. Because evaluation short-circuits, `once`
must be placed **last** in an `&` chain (`window & once(expr)`), or the edge
memory never sees the false transition and latches.

### 4.5 Variables and scope

- `local x = ...` → Python locals inside the generated function. Locals are
  **block-scoped**: a `local` in a nested `do`/`if`/`for`/`while`/`repeat`/
  function body shadows an outer one (the codegen renames shadowed locals to
  unique identifiers so they don't overwrite the outer binding).
- `do ... end` → a bare block that only opens a local scope; it emits the body
  inline (no Python syntax) so its `local`s stay inside it.
- bare assignment to an unknown name → a shared rule-store (ER7 "global
  EventScript variable"), written through ``env``; a bare name in an expression
  or as the object of `:prop` resolves to it (`btn = 'device_id=…'` then
  `btn:central`).
- `defvar(name, value)` → the same store, but with a **string** name — an
  ``env.defvar`` call, so a loop can bind several names (`for k, v in
  pairs(HT) do defvar(k, v) end`). It is side-effecting and rejected in rule
  heads.
- `eval(str)` → an ``async`` ``env.eval`` call that re-runs the compile
  pipeline on a string: a ``cond => action`` string registers a rule and
  returns ``nil``; otherwise it evaluates the string and returns its first
  ``return`` value. Errors are raised wrapped as ``error in eval("...")``;
  side-effecting, so rejected in rule heads.
- trigger variables → a bare global tagged as a trigger: ``triggerVar x, y;``
  (EventScript) or ``er.triggerVar('x')`` (host). Trigger vars and bare globals
  share one store; writing a trigger var — ``x = v`` in a rule, or
  ``er.triggerVars.x = v`` from the host — posts an internal event that re-fires
  any rule reading ``x`` (ER7 parity). They are **not** persistent.
- `$var` → the persistent **file store** (``[runner] vars_file``); a write posts
  an internal event that re-fires rules reading `$var`. ER7's `$$var`
  (QuickApp-scoped vars) is dropped.

A rule **head** is side-effect-free (scanHead whitelist): it may contain names,
property reads, events, comparisons, time atoms, and **pure** function calls
(guards like `wday('fri')`, `math.floor(…)`, `date(…)`). One stateful exception
is allowed: `trueFor(duration, expr)` — a head guard backed by a one-shot timer
(§4.4a). Side-effecting calls (`post`, `log`, `syslog`, `wait`) are rejected at
registration.

The whitelist matches *known* side-effecting names, so a user-defined function
or a called lambda with a side effect can still slip through. Heads should be
kept pure by convention; a ``pure`` declaration to enforce it is a future
option.

### 4.6 Lambdas and functions (design)

The anonymous function is the single primitive; a named function is **pure
syntactic sugar** for assigning a lambda to a variable.

Two body forms:

```text
(x, y) -> x + y          -- arrow: expression body
function(x, y)           -- function: block body (statements + return)
  return x + y
end
```

A named function desugars in the parser — no distinct named-function AST node:

```text
function double(x)          double = function(x)
  return x * 2              ≡     return x * 2
end                          end
```

**Recursion works for free.** The body references a global function by bare
name, compiled to ``env.name`` and resolved at *call* time, not definition
time; a local function (`local f = function() … f() … end`) resolves through
Python's closure late-binding. So `factorial = function(n) … n * factorial(n-1)
… end` recurses with no special handling — EventScript does not hit Lua's
`local function` gotcha.

**Implemented:** lambdas and functions — arrow (`x -> body`, `(x, y) -> body`),
block-body `function(x, y) … end`, and the named form
`function name(...) … end` (desugars to `name = function(...) … end`).
Recursion, closures, and locals work; a body containing async operations
(`wait` / `service` / `:verb`) becomes an `async def`, and call sites await it.

### 4.7 `case` dispatch

`case` is a constant-dispatch statement compiled to Python's `match`:

```text
case expr
  || lit >> body
  || lit >> body
  || _   >> body        -- default (wildcard)
end
```

- The **subject** (`expr`) is evaluated once and may be any expression
  (`now`, `sunset`, a property read, a call).
- Each **label** must be a compile-time constant — a number/string/bool/nil
  literal, a folded duration/time literal, or a constant arithmetic/`++`
  expression (`2*3`, `5min + 30sec`). The codegen folds it and emits a `match`
  literal pattern, so dispatch is a real jump table, not a linear scan.
- `_` is the **default** branch (`case _:`).
- Names (`now` / `sunset` / `midnight`), calls, and property reads are rejected
  as labels at compile time — they are not constants and cannot be a literal
  pattern. Duplicate labels are rejected too.

### 4.8 Reserved (unimplemented) rule modifiers

`since` / `debounce` / `cooldown` / `every` / `first_in` remain deferred.

### 4.9 Python FFI (`%%python` + `register_function`)

ES reaches Python functions without a code change through two equivalent seams:

- **`%%python name=module.attr`** — a file-scoped directive (top file only):
  ```text
  %%python floor=math.floor, rand=random.randint
  ```
  The runtime imports `module` and binds `name` into the builtin namespace, so
  `floor(3.7)` is a plain bare call. Both sync and async callables work (call
  sites route through ``maybe_await``).
- **`er.register_function(name, fn)`** — the host-side seam for callables that
  aren't importable by module path (closures, app-defined helpers).

Values pass through as-is: ES numbers/strings/bools/`nil` map naturally, an ES
`Table` stays a `Table` object, and a called function may be sync or async.
This is **not** a security boundary (rules are authored and run by the same
user); it's a convenience, and it's explicit — only declared names are bound,
so `os`/`sys` are never auto-exposed. The head whitelist is name-based, so an
imported side-effecting call can slip into a rule head (same caveat as
user-defined lambdas).

## 5. HASS integration

The runtime talks to HASS only through a narrow `HassBackend` interface, so the
emulator and the (future) real client are interchangeable.

```python
class HassBackend(Protocol):
    async def get_states(self) -> dict[str, State]: ...
    async def get_entity_registry(self) -> dict[str, dict]: ...
    async def get_device_registry(self) -> dict[str, dict]: ...
    async def get_area_registry(self) -> dict[str, dict]: ...
    async def get_config(self) -> dict[str, Any]: ...
    async def call_service(self, domain, service, data) -> None: ...
    def subscribe(self, event_type, handler) -> None: ...   # handler(Event)
    # clock (see §6)
    def time(self) -> float: ...
    async def sleep(self, sec) -> None: ...
    def call_later(self, delay, cb) -> Handle: ...
```

- **Real backend (implemented):** `WebsocketHass` (`ws.py`) speaks the HASS
  WebSocket API over `websockets` — `get_states`, `get_*_registry`, event
  subscription, `call_service`, and a REST fallback for state writes.
- **Emulated backend:** `FakeHass`, see §6.

Trigger discovery is done at compile time on the condition AST (ER7's
`scanHead`): entity property reads → `entity:<id>` subscription; `#name` →
`name` subscription; `@`/`@@`/`..` → scheduler; trigger vars → trigger-var
subscription.

## 6. Emulation (no real HASS)

`FakeHass` implements `HassBackend` in-process:

- `states: dict[str, State]` — the entity store.
- `set_state(entity_id, state, attributes)` — updates and emits `state_changed`.
- `call_service` — mutates `states` (so `light:on` flips the stored state and
  re-fires rules), defaulting to a per-domain service table.
- `fire_event(event_type, data)` — pushes a custom event through the bus.
- a **virtual clock**: `sleep`/`call_later` fast-forward in tests, exactly like
  flua's `--step` (deadline-ordered fast-forward), so `@07:00` + `since 2min`
  tests run in milliseconds and are fully deterministic.

```python
hass = FakeHass()
hass.set_state("binary_sensor.kitchen_motion", "off")
hass.set_state("light.kitchen", "off")

er = EventRunner(hass)
er.defvars({"kitchen": {"motion": "binary_sensor.kitchen_motion",
                        "light":  "light.kitchen"}})
er.eval("when kitchen.motion:breached then kitchen.light:on")

hass.set_state("binary_sensor.kitchen_motion", "on")   # rule fires
assert hass.states["light.kitchen"].state == "on"
```

Time-travel helper for tests:

```python
await hass.advance(120)   # virtual clock +120s, drains timers deterministically
```

The virtual clock is the test clock; the CLI drives the same `HassBackend`
clock seam with real `asyncio` time. One seam, two clocks (locked §9.4).

The virtual clock starts at the **current local time** by default (offline
runs without a pinned clock see today's date, not the 1970 epoch).
`[runner] clock` pins the scheduler's time-of-day in **both** modes —
`"HH:MM[:SS]"` or `"YYYY-MM-DDTHH:MM[:SS]"`. Offline it sets the virtual
clock's absolute start; online it is translated into a `+/-` offset from the
wall clock (full date+time), so a live run against a real HASS can still
exercise `@HH:MM` / `T1..T2` at a chosen virtual time. `sleep`/`wait()` keep
their normal timing, event timestamps are untouched, and **log line timestamps
follow the clock** (so a rule at virtual 07:00:05 logs `[27-12-20][07:00:05]`).

In offline mode `[runner] speed = N` runs the virtual clock `N`× real time — a
background ticker advances it, so `@@interval`, `@HH:MM`, `wait()` and time
windows elapse fast without manual `advance()` calls. The ticker starts *after*
startup rules, so `#startup` still sees the pinned time.

`speed = "instant"` (offline only) is the discrete-event driver: instead of a
fixed rate it jumps straight to each timer's next deadline and fires it, so a
finite week-long schedule runs in milliseconds. Because daily/interval triggers
re-schedule themselves, the queue never empties with repeating timers — instant
mode then keeps going until Ctrl-C (or until the queue truly drains).

`exit = "42"` (or a rules-file `%%exit 42` header) bounds an offline run: the
virtual clock schedules a stop after `42` hours (a bare number is hours; `90m`,
`30s`, `2d` suffixes are accepted). It pairs with `speed`/`instant` so a week
of schedules runs fast and then exits.

**Solar constants** — `sunrise`, `sunset`, `dawn`, `dusk` are integer
seconds-since-midnight (the ER7 `sunCalc` NOAA port), recomputed at midnight.
They work both as values (`sunset - HHMM()`) and as daily triggers (`@sunset`,
`@sunset+00:10`). Coordinates come from `[location]` in `eventrunner.toml`
(`latitude`, `longitude`); online, `zone.home` is the fallback. Without a
location the constants are `nil` and `@sunset` triggers never schedule.

These are computed locally, not read from HASS `sun`, because the scheduler
needs values for *future* dates — `@sunset` re-arms against tomorrow and
`n/sunset` is the next occurrence — whereas HASS `sun` only reports the next
rising/setting. ER7 carried its own `sunCalc` for the same reason: the HC3 only
returned *today's* sunset, so `n/sunset` needed its own computation. The local
port also keeps offline mode deterministic and the runtime dependency-free.

## 7. Package layout

```
EventRunner/
  pyproject.toml
  src/eventrunner/
    __init__.py
    cli.py                    # run / compile
    runtime.py                # rule registry, dispatch, env, scheduling
    engine.py                 # evaluator + builtin injection
    builtins.py               # log, fmt, math, table fns, post, cancel
    props.py                  # property/action/facet vocabulary (data)
    device.py                 # Device, EntityInfo, DeviceTable
    table.py                  # Table (array + hash)
    model.py                  # Event, State, Entity
    solar.py                  # NOAA sunrise/sunset
    cron.py                   # date/day/month/wday matcher
    clock.py                  # RealClock/VirtualClock + parse_clock/parse_duration
    compiler/
      tokenizer.py
      parser.py               # EventScript -> AST
      ast.py                  # AST dataclasses
      codegen.py              # AST -> Python source
    hass/
      backend.py              # HassBackend seam
      fake.py                 # emulated HASS + virtual clock
      ws.py                   # real WebSocket client
  tests/
    test_rules.py             # pytest + FakeHass + virtual clock
  docs/ER-spec.md
```

The compiler is the reuse point between the two entry modes:
`eventrunner compile rules.es` writes `.py`; `eventrunner run/sim` compiles to a code
object and executes it — both go through the same `parser → codegen`.

## 8. Milestones (MVP order)

1. **Backend seam + fake HASS** (`model`, `hass/backend`, `hass/fake`, virtual
   clock) — no DSL yet.
2. **Tokenizer + parser** for the MVP grammar subset.
3. **Codegen** (`wait` → `await`, property ops, events, `log`).
4. **Runtime** (registry, trigger discovery, dispatch, trigger vars).
5. **CLI** (`run`, `compile`, `sim`) + a handful of ported ER7 example rules
   as tests (motion-lights, door-alert, morning-routine).
6. **Real WebSocket backend** (stretch, once the seam is proven).

## 9. Decisions

Architectural decisions are recorded as ADRs in
[`decisions/`](decisions/README.md); the two foundational ones are
[0001](decisions/0001-compile-eventscript-to-python.md) and
[0002](decisions/0002-deployment-portability.md). This section is the
condensed list of what's locked.

Locked 2026-12-18:

1. **Package name** — `eventrunner`.
2. **Binding** — `.es` script variables, auto-names, and raw `entity_id`s;
   `defvars` is a Python-only seam (§3.1).
3. **Value semantics** — lenient: coerce to numbers where possible, else the
   raw string; comparisons coerce too (§3.2).
4. **Time** — runtime-owned scheduler (not HASS `time_changed`); virtual clock
   for tests, real clock in the CLI (§6).
5. **Compile target** — one codegen, two entry points: AOT `compile` emits
   `.py`, runtime `run`/`eval` compiles in memory (§7).
6. **Modifiers** — `single` is implemented; `since` / `debounce` / `cooldown` /
   `every` / `first_in` are deferred (§2, §4.4).

Still open (small):

- **Which ER7 examples/tests to port first** as the acceptance set. Proposal:
  `motion-lights`, `door-alert`, `morning-routine` (clean HASS mapping; cover
  event, time, and `wait` paths).
- **Action-language breadth** — `if`/`else`, `for`, `while`, `repeat`, and
  lambdas/functions are implemented; `case` remains deferred.

---
*Next: skeleton `src/eventrunner` (§7) — `HassBackend` + `FakeHass` + virtual clock,
then the tokenizer/parser for the MVP subset. I'll proceed with the two
still-open proposals above unless you redirect.*
