# EventScript Reference

EventScript is the rule language used by EventRunner. It compiles to async
Python, but you never need to know that: you write small rules that react to
your Home Assistant devices. This reference assumes no knowledge of ER7 or Lua.

A rules file is plain text, one rule per line (with optional indented
continuation lines). Comments start with `--`.

```text
-- rules.es
motion = 'binary_sensor.hallway_motion'   -- bind a device name
light  = 'light.hallway'                  -- or a raw entity id
motion:breached => light:on
```

---

## Contents

- [1. Rules](#1-rules)
    - [`single`](#single)
- [2. File header (`%%` directives)](#2-file-header--directives)
- [3. Devices and properties](#3-devices-and-properties)
    - [What `name` can be](#what-name-can-be)
    - [Property vocabulary](#property-vocabulary)
    - [Actions (verbs)](#actions-verbs)
    - [Lists](#lists)
- [4. Conditions and operators](#4-conditions-and-operators)
- [5. Triggers](#5-triggers)
    - [Property triggers](#property-triggers)
    - [Time triggers](#time-triggers)
    - [`trueFor` — continuously true for a duration](#truefor--continuously-true-for-a-duration)
    - [`once` — rising edge](#once--rising-edge)
    - [Custom events](#custom-events)
- [6. Variables](#6-variables)
- [7. Control flow](#7-control-flow)
    - [Lambdas and functions](#lambdas-and-functions)
- [8. Built-in functions](#8-built-in-functions)
    - [The `ER` namespace](#the-er-namespace)
    - [The `RGB` namespace](#the-rgb-namespace)
- [9. Tables](#9-tables)
- [10. The `event` variable and `:trigger`](#10-the-event-variable-and-trigger)
- [11. Cron guards](#11-cron-guards)
- [12. Buttons, remotes, `:central`, `:key`](#12-buttons-remotes-central-key)
- [13. Configuration (`eventrunner.toml`)](#13-configuration-eventrunnertoml)
- [14. Not yet implemented](#14-not-yet-implemented)

## 1. Rules

The core shape is **`condition => action`**. When the condition fires, the
action runs.

```text
motion:breached => light:on
```

There is also the wordier **`when condition then action`** form:

```text
when motion:breached then light:on
```

Multiple actions are separated by semicolons on one line, or by putting them
on **indented** continuation lines. A line starting at the left margin begins a
new rule; anything indented under a `=>` belongs to that rule:

```text
motion:breached =>
  light:on;
  wait(5min);
  light:off

nextRule:on       -- a new rule (column 0)
```

A multi-line **statement** (a table or a `for` / `while` / `if` / `repeat` /
`do` / `function` block) may put its closing `}`, `end` or `until` at the left
margin — it still belongs to the statement (see §7 and §9).

A line is a **condition** (`=>` present) or a **bare expression** evaluated at
load time (no `=>`):

```text
log("rules loaded")          -- runs once, at load
x = 'light.kitchen'          -- a script-global assignment (see §7)
```

### `single`

Prefix a rule with `single` to run at most one instance at a time: a new
trigger while the rule is running (or `wait`ing) is ignored.

```text
single motion:breached =>
  light:on;
  wait(2min);
  light:off
```

Without `single`, every trigger starts a fresh run, so a second motion event
could leave two overlapping runs racing to turn the light on and off.

---

## 2. File header (`%%` directives)

Lines starting with `%%` at the top of the file set options. Both
`%%name value` and `%%name:value` are accepted, and a trailing `--` comment is
ignored. Several directives may share a line, separated by commas:
`%%silent, color:blue, name:kitchen` — a value that needs a comma quotes it:
`%%name "kitchen, dining"`. (`%%python` is the exception: its comma-separated
bindings are never split.)

| Directive | Meaning |
|---|---|
| `%%include FILE` | Splice another rules file in place (see below). |
| `%%clock 2027-12-20T07:00:00` | Pin the time-of-day. Offline: the virtual clock starts there. Online: becomes a ± offset. |
| `%%speed 60` | Offline: run the virtual clock 60× real time (no `%%speed` = 1× real time). |
| `%%speed instant` | Offline: jump straight to each timer's deadline (fast-forward). |
| `%%exit 42` | Offline: stop after 42 virtual hours (`42h`, `90m`, `30s`, `2d` also accepted). |
| `%%python name=module.attr` | Bind a Python callable as an ES name (the FFI) — see below. |
| `%%start` | Mark the next rule to evaluate once at startup. |
| `%%catchup` | Fire the next rule's `@` trigger once at load if its time has already passed today. |
| `%%disabled` | Register the next rule **disabled** (it won't trigger until `enable`d). |
| `%%group NAME` | Put the next rule in a named group. |
| `%%name LABEL` | Give the next rule a label, shown in firing logs. |
| `%%syscolor COLOR` | Color the rule's firing/wait (system) logs (e.g. `blue`, `yellow`). |
| `%%color COLOR` | Default color for bare `log(...)` calls in the rule; `log.<color>(...)` overrides. |
| `%%verbose` / `%%silent` / `%%normal` | Internal logging level for the next rule (see below). |

`%%include FILE` loads another rules file as if its lines were typed in place —
useful for shared libraries or splitting a large file:

```text
%%include lib/buttons.es
%%include rules/lights.es
```

The path is relative to the file that contains the directive. Each file is
included **once** (by resolved path), so repeat includes and include cycles are
harmless. `%%clock` / `%%speed` / `%%exit` / `%%python` inside an included file
are ignored — those belong to the top-level file only; rule-level directives
(`%%group`, `%%start`, …) in an included file work normally.

`%%python name=module.attr` imports a Python callable and binds it as a bare ES
name (the FFI), so you can reach any Python function without a code change:

```text
%%python floor=math.floor, rand=random.randint, choice=random.choice
```

`floor(3.7)` is then `math.floor(3.7)`, `rand(1, 6)` is `random.randint(1, 6)`.
The value passes through as-is: ES numbers/strings/bools/nil map naturally, but
an ES table (`{...}`) stays a `Table` object — bind a function that accepts it,
or convert first. Both sync and async callables work. The host-side equivalent
is `er.register_function('name', fn)`.

`%%verbose` / `%%silent` / `%%normal` set the **internal** logging level of the
next rule (silent < normal < verbose). `%%silent` suppresses that rule's own
declaration and lifecycle messages; your own `log(...)` calls and errors still
print. When a rule fires (its condition is true), the runner logs it:

| Level | Log |
|---|---|
| `silent` | nothing |
| `normal` | `rule 5 fired by <event>` |
| `verbose` | `rule 5 fired by <event>: <source>`, plus each `wait(sec)` as `rule 5 waiting 120s` |

A `%%name LABEL` adds a label: `rule 5 (kitchen light) fired by …`.

Any rule directive can be written with an extra `%` to make it a **file-scoped
default** (applies to every rule in the file unless overridden):

```text
%%%silent             -- every rule in this file defaults to silent
rule1 => a:on
%%verbose             -- …unless a rule overrides it
rule2 => b:on
```

A `%%%` default is scoped to the file that declares it (an included file's
`%%%silent` doesn't leak into the parent), and a per-rule `%%` always wins.

Rules in a `%%group` can be switched on and off together:

```text
%%group holiday
@sunset => lights:on

@00:00 & wday('sat') => enable('holiday')
@00:00 & wday('mon') => disable('holiday')
```

`disable(name)` cancels a group's in-flight runs, waits **and** scheduled
`post(event, time)`s, then stops it from triggering; `enable(name)` re-arms it.

---

## 3. Devices and properties

You address a **device** (or entity), then read, write, or act on a
**property** with the `:` syntax:

```text
name:prop            -- read a property
name:prop = value    -- write a property
name:verb            -- perform an action (verb)
```

Examples:

```text
light = 'light.kitchen'    -- bind a name to an entity
light:isOn                 -- is the light on?
light:value = 40           -- set brightness to 40
light:on                   -- turn the light on
```

### What `name` can be

The object of `:prop` is an expression: a **string** is a device or entity
reference, while a bare name is a variable (its bound value is used). There are
two kinds of reference:

- an **entity** reference names one HASS entity directly — `'light.kitchen'`.
- a **device** reference names a HASS device (a group of related entities); it
  resolves to one of them (see *Device → entity* below).

A string reference resolves in this order, first match wins:

1. `'device_id=<uuid>'` — a device by its literal Home Assistant id.
2. `'room/name'` — a device named `name` in area `room` (`'/name'` = a device
   with no area). `room` and `name` each match the raw HASS name or its
   camelCase auto-name (`"Kitchen light"` → `kitchenLight`).
3. `'a.b.c'` (dotted) — walk a bound table (`a = {b = {c = 'device_id=…'}}`)
   to a value, then resolve that value.
4. `'name'` — a device by camelCase auto-name or raw HASS name.
5. otherwise — a raw **entity id**, `'light.kitchen'`.

Identifiers (variable names, table keys, and the camelCase auto-names produced
by `hometable()`) may contain national letters — `köksö`, `køkken`, `żarówka`.
They are NFKC-normalized to match Python's identifier rules, so `light.köksö`
works and the compiled code stays valid.

#### Device → entity

A device usually carries several entities (a Sonos has a media player, a few
switches, and some number sensors). A `:prop` read/write targets the entity
whose **facet** matches that property — `:bat` → the battery entity, `:temp` →
the temperature entity; if nothing matches it falls back to the device's
**primary** entity. Verbs (`:on`, `:play`) always act on the primary entity.

#### Ambiguity and binding

A bare `name` (and even `room/name`) can be ambiguous when two devices share a
name. Pin it down with `'device_id=…'`, `lookupDevice(…)`, or a bound variable:

```text
kitchenLight = 'device_id=…'      -- or kitchenLight = lookupDevice('kitchen', 'light')
kitchenLight:on
```

A bare `kitchenLight` is **not** auto-resolved to a device — it reads the
variable. To share bindings across files, keep them in a separate file and
`%%include` it:

```text
%%include devices.es
bedroom:on
```

### Property vocabulary

| Property | Meaning |
|---|---|
| `state` | The coerced HASS state: `on`/`off` → boolean, a numeric string → number, otherwise the string (e.g. `"playing"`); `unavailable`/`unknown` → `nil`. |
| `isOn` / `isOff` | On/off booleans. |
| `breached` / `safe` | Binary-sensor pair (`on`/`open`/`unlocked` ⇒ breached). |
| `isOpen` / `isClosed` | Cover/door state. |
| `value` | The device's "main value": brightness for a dimmable light (0–100), position for a cover, else the coerced state. |
| `brightness` | Light brightness 0–100 (alias of `value` on lights). |
| `temp` | Temperature (climate/thermometer). |
| `position` | Cover position 0–100. |
| `volume` | Media-player volume 0–100. |
| `color` | Light RGB color. |
| `temperature` | Light color temperature (mireds). |
| `effect` | Light effect (read: current effect; write: service-backed). |
| `bat` / `lux` / `hum` / `power` / `energy` | Battery, illuminance, humidity, power, energy sensor facets. |
| `central` | The last `centralSceneEvent` value (button events). |
| `key` | The last button key as `"keyId:keyAttribute"`, e.g. `"1:initial_press"`. |
| `trigger` | Always true on a property change — fire on *any* value (head suffix, §10). |

Properties not listed here map to a Home Assistant attribute of the same name.

### Actions (verbs)

| Verb | Effect |
|---|---|
| `on` / `off` / `toggle` | Turn on / off / toggle (most domains). |
| `start` / `kill` | Aliases for on / off. |
| `open` / `close` / `stop` | Cover, lock (`open` = unlock), valve. |
| `play` / `pause` / `stop` / `next` / `prev` | Media player. |

`name:prop = value` writes a property (e.g. `light:value = 40`,
`climate:temp = 21`).

A write is **service-backed** when the property maps to a Home Assistant
service (`light:value`/`brightness`/`color`/`temperature`/`effect`,
`climate:temp`, `cover:position`, `media_player:volume`, …) — that commands the
integration and the physical device. A write to any *other* property updates
Home Assistant's state representation via `set_state`; it does **not**
necessarily command the device. For full control, call the service directly:

```text
service('light.turn_on', {entity_id='light.kitchen', brightness=102})
```

#### Custom prop actions

A write can be delegated to a function you register under `ER.propAction`.
`obj:name = value` then calls `ER.propAction.name(obj, value)` — with precedence
over the built-in handling, so you can even override `:color` etc.:

```text
ER.propAction = {}
ER.propAction.msg = deviceNotification

phone:msg = "Test5:Hello"          -- deviceNotification(phone, "Test5:Hello")
```

The function receives the resolved device/entity reference and the value, and
may be async. To pass several values, use a table:
`phone:msg = {'Test5', 'Hello'}`.

### Lists

`{a,b}:prop` applies the property to each member:

- `isOn`, `breached`, `isOpen` reduce to "any" (true if one matches).
- `isOff`, `safe`, `isClosed` reduce to "all".
- everything else maps to a list of per-member values.

```text
{light1, light2}:on        -- turn both on
{light1, light2}:isOn      -- true if either is on
```

---

## 4. Conditions and operators

| Operator | Meaning |
|---|---|
| `&` / `and` | Logical and. |
| `\|` / `or` | Logical or. |
| `!` / `not` | Logical not. |
| `==`, `~=` / `!=`, `<`, `<=`, `>`, `>=` | Comparison. |
| `++` | String concatenation (auto-stringifies). |
| `??` | Nil-coalesce: `a ?? b` is `a` unless `a` is nil. |
| `+` `-` `*` `/` `%` `^` | Arithmetic. |
| `+=` `-=` `*=` `/=` | Compound assignment. |

Precedence, loosest to tightest: `|` → `&` → `??` → comparison → `++` → `+ -`
→ `* / %` → `^` → unary `! -` → atom.

`a & 'on' | 'off'` is the classic ternary idiom (reads "if a then 'on' else
'off'").

---

## 5. Triggers

A rule fires when its **trigger** produces an event. The condition may also
carry extra **guards** (extra boolean tests that must be true when the trigger
fires).

### Property triggers

`name:prop` as a condition fires when that property **changes**:

```text
motion:breached => log("motion!")
```

Use a comparison to narrow it:

```text
light:value > 50 => log("bright")
```

A comparison is a **level** condition: it re-fires on *every* change that
still matches — `light:value > 50` runs again as brightness moves 60 → 70, not
only when it crosses 50. There is no built-in "crossed the threshold" edge
trigger yet.

Guards are just additional boolean expressions joined with `&`:

```text
motion:breached & wday('fri-sat') => log("weekend motion")
```

### Time triggers

| Trigger | Meaning |
|---|---|
| `@HH:MM` (or `@HH:MM:SS`) | Daily at that time. A list works too: `@{10:00, 12:00}`. |
| `@@interval` | Repeat every interval (`@@5s`, `@@00:01:00`). |
| `22:00..06:00` | Time window (see below). |
| `@sunrise` / `@sunset` / `@dawn` / `@dusk` | Daily at that solar time. Offsets: `@sunset+00:10`. |

```text
@15:00 => log("afternoon")
@@00:00:05 => log("heartbeat")
@sunset => light:on
```

A **time window** `22:00..23:00` is true between the two times, and it *is* a
trigger — it fires on the two transitions, entering the window (at `22:00:00`)
and leaving it (just after `23:00:00`). It's usually combined with another
trigger as a guard:

```text
sensor:breached & 22:00..23:00 => log("in the window")
```

If the sensor breaches at `21:59:59` and is still breached at `22:00:00`, this
fires when the window starts. The leaving transition exists so the negated form
also works:

```text
sensor:breached & !(22:00..23:00) => log("outside the window")
```

fires just after `23:00:00` if still breached.

### `trueFor` — continuously true for a duration

`trueFor(duration, expr)` fires once `expr` has been **continuously true** for
`duration` seconds:

```text
trueFor(00:05, light:isOn) => log('Light on for 5min')
```

The inner `expr` is the trigger (here `light:isOn`); `trueFor` is a stateful
guard. When `expr` changes, the rule evaluates it: true arms a timer, false
cancels it. If the timer elapses with `expr` still true, the rule runs once.

Because the timing is stateful, keep the tested condition *inside* `trueFor`
and combine it only with pure guards:

```text
trueFor(00:05, light:isOn) & wday('fri') => log("on 5 min on a Friday")
```

`trueFor` needs a **stateful** condition — something you can read back, such as
a property (`light:isOn`) or a remembered value. A one-shot event has no state,
so `trueFor(00:05, #button)` is meaningless. If a device only emits separate
"on" and "off" events, remember the state in a **trigger variable** and test
that:

```text
triggerVar pump             -- non-persistent global; writes re-fire rules

#pump_on  => pump = true
#pump_off => pump = false
trueFor(00:05, pump) => log("pump on for 5 min")
```

Writing `pump` re-fires any rule that reads it, so `trueFor(00:05, pump)`
works like a property trigger — the trigger variable keeps the state across the
events without persisting it.

`again(n)` is `trueFor`'s companion: called inside the action, it re-arms the
gate and returns the current re-trigger count (1-based), up to `n` total:

```text
trueFor(00:10, door:open) => log('Door open for %d minutes', 10*again(5))
-- logs 10, 20, 30, 40, 50 minutes while the door stays open
```

### `once` — rising edge

`once(expr)` is `true` only on the **false→true** transition of `expr`; it
doesn't re-trigger while `expr` stays true:

```text
06:00..08:00 & once(motion:breached) => radio:play
```

`expr` is the trigger (here `motion:breached`); each change re-fires the rule,
and `once` returns `true` only when it goes false→true. `once(expr, duration)`
adds a cooldown — at most one `true` per `duration` (from the last fire), even
if `expr` toggles faster:

```text
once(motion:breached, 5min) => log('first breach in 5 min')
```

Because `once` is stateful and `&` short-circuits, put it **last** in the chain:

```text
06:00..08:00 & once(motion:breached)   -- ✓ window first
once(motion:breached) & 06:00..08:00   -- ✗ may latch outside the window
```

There's **no midnight reset**; `once` clears when `expr` goes false, or (with a
duration) when the cooldown elapses and a fresh edge arrives.

### Custom events

Home Assistant bus events match with `#name{...}`. The fields bind `$vars`
and may carry constraints:

```text
#my_button{button_id='$b'} => log('button %s', b)
#sensor{value='$v>100'} => log('high: %s', v)
```

Constraint operators: `==`, `~=`, `<>`, `>`, `<`, `>=`, `<=`.

A rule can **emit** an event with `post`:

```text
post(#alarm{level='high'})
post({type='alarm', level='high'})    -- equivalent long form
```

`post(event, time)` schedules a **future** post and returns a timer reference:

```text
local t = post(#alarm{}, 5min)   -- in 5 minutes (relative)
post(#alarm{}, midnight + 3600)  -- at 01:00 today (absolute long time)
cancel(t)                        -- cancel the scheduled post
```

`time` semantics: `0` (or omitted) is now; a value above the 2026 epoch is an
absolute long time; anything else is seconds from now; a negative value means
"never post".

`post(#device{id='device_id=…', property='centralSceneEvent', value={keyId=1,
keyAttribute='pressed'}})` is the bridge for button/remote events (§12).

### Scheduling semantics and overrides

- `wday(...)`, `day(...)`, `month(...)` and `date(...)` evaluate against the
  rule's *current* time — at a cutoff that crosses midnight the day has already
  changed, so each guard must name the day it actually runs on (see
  `docs/recipes.md`).
- `%%catchup` on a `@time` rule fires it once at startup if that time already
  passed today.
- `$var` values persist across restarts **only** when `[runner] vars_file` is
  configured; otherwise they live in memory for the current run.
- A schedule override is just a `$var` guard, e.g. `… & !$vacation => …` (see
  `docs/recipes.md`).

---

## 6. Variables

| Kind | Syntax | Scope |
|---|---|---|
| Local | `local x = 1` | The innermost block (`do`/`if`/`for`/`while`/`repeat`/function) that declares it. |
| Script global | `x = 1` (bare assignment) | All rules; exists from the point of assignment onward. |
| Script global (dynamic) | `defvar(name, v)` | All rules — `name` is a string, so a loop can bind several names. |
| Trigger | `triggerVar x` | Non-persistent global; writing `x` re-fires rules that read it. |
| Persistent | `$x = 1`, read `$x` | Saved to `vars_file`, survives restarts. |

A bare name used as the object of `:prop` also resolves against script globals
(`btn = 'device_id=…'` then `btn:on`). `defvar('btn', 'device_id=…')` does the
same with a computed name — handy for binding a whole table at once:

```text
for k, v in pairs(HT) do
  defvar(k, v)   -- defines kitchen, livingRoom, … as script globals
end
```

A `triggerVar` is a script global whose *writes* post an internal event, so it
can act as a trigger; unlike `$var` it is not written to disk.

---

## 7. Control flow

```text
if cond then ... elseif cond then ... else ... end
while cond do ... end
repeat ... until cond
for i = 1, 10 do ... end          -- numeric, optional ,step
for i = 1, 10, 2 do ... end
for k, v in pairs(t) do ... end  -- key/value pairs (array then hash)
for i, v in ipairs(t) do ... end -- array part only
do ... end                       -- bare block: introduces a local scope
case v                           -- constant dispatch (a Python switch)
  || 1 >> ...
  || 2*3 >> ...
  || _ >> ...
end
```

`return VALUE` ends the rule; `break` exits a loop.

A `case` matches its subject (evaluated once) against a list of constant
labels, compiling to Python's `match` statement. Labels must be compile-time
constants — literals or constant expressions such as `2*3` or `5min + 30sec`;
`_` is the default branch. Names, `now`/`sunset`/`midnight`, and calls are
rejected as labels:

```text
case sensor:value
  || 0 >> log('closed')
  || 1 >> log('open')
  || _ >> log('unknown')
end
```

A bare `do ... end` block exists only to open a local scope — a `local` declared
inside it does not leak out:

```text
do
  local tmp = expensive()
  log('tmp = %s', tmp)
end
```

Blocks span multiple lines naturally — `end` / `until` sits at the left margin
under the opener:

```text
for i = 1, 3 do
  log('loop %s', i)
end
```

### Lambdas and functions

An anonymous function is written with `->` (a single-expression body) or
`function … end` (a statement body):

```text
(x) -> x * 2            -- arrow: expression body
(x, y) -> x + y         -- several parameters
function(x, y)          -- function: statement body
  return x + y
end
```

A function is a value — bind it to a variable and call it like a function:

```text
double = (x) -> x * 2
double(21)              -- 42
```

A named function is syntactic sugar for a bound function:

```text
function add(a, b)        add = function(a, b)
  return a + b            ≡     return a + b
end                       end
```

A dotted name works the same way — `function t.k(...) … end` is sugar for
`t.k = function(...) … end` (the table must already exist):

```text
function ER.propAction.msg(obj, value)   ER.propAction.msg = function(obj, value)
  ...                                    ≡     ...
end                                       end
```

Functions close over surrounding variables and globals, can return other
functions, and recurse (the body references the name at call time).

A function whose body contains async operations (`wait`, `service`, or a
`:verb` action) is async and is awaited at call sites:

```text
function blink()
  light:on;
  wait(1);
  light:off
end
motion:breached => blink()
```

---

## 8. Built-in functions

| Function | Returns / effect |
|---|---|
| `log(fmt, ...)` | Logs a `%`-formatted line (also `log.red(...)`, `log.green(...)`, …). |
| `fmt(fmt, ...)` | Returns the formatted string without logging. |
| `wait(sec)` | Pauses the rule for `sec` seconds (`wait(2min)`). |
| `post(event)` / `post(event, time)` | Emits a source trigger (see §5). With `time`, schedules a future post and returns a timer ref. |
| `cancel(ref)` | Cancels a scheduled `post(event, time)` (its timer ref). |
| `trueFor(duration, expr)` | Head guard: true once `expr` has been continuously true for `duration` (§5). |
| `again(n)` | Inside a `trueFor` action: re-arm the gate and return the re-trigger count (1..`n`) (§5). |
| `once(expr)` / `once(expr, duration)` | Head guard: true on the false→true edge of `expr`; the optional `duration` adds a cooldown (§5). |
| `return v` | Returns `v` from the rule. |
| `exit(code)` | Terminates the whole run with exit `code` (`exit(0)`, `exit(1)`). |
| `service('domain.service', data)` | Raw HASS service call, e.g. `service('tts.speak', {entity_id=…, message=…})`. |
| `defvar(name, value)` | Define a script global from a string name — see §6. |
| `eval(str)` | Evaluate an EventScript string. `eval('return 5+9')` → `14`; a `cond => action` string registers a rule and returns `nil`; a statement returns `nil`. Errors are raised (`error in eval("...")`). |
| `enable(name)` / `disable(name)` | Enable/disable a `%%group` (§2). `disable` also cancels its runs, waits and future posts. |
| `HHMM()` / `HHMMSS()` | Time-of-day strings. With a time argument, format a short time (`HHMM(sunset)`) or a long time (`HHMM(midnight+3600)`). |
| `timeparts([time])` | Date parts table `{year, month, day, hour, min, sec, wday, yday}` (current, or a long time). `wday` 1=Sun..7=Sat. |
| `strftime(fmt[, time])` | Format a date/time with Python `strftime` codes (`%Y-%m-%d`, `%A`). |
| `mktime(parts)` | Build a long time from `{year, month, day, hour, min, sec}`. |
| `date(spec)` | Cron guard, `"min hour day month wday"`. |
| `day(s)` / `month(s)` / `wday(s)` | Cron guards on one field (§11). |
| `deviceClass(dev)` | The device's class string (e.g. `"light"`). |
| `entities(dev)` | The entity ids of a device (`entities('device_id=…')`; alias `deviceEntities`). |
| `hasFacet(dev, facet)` | True when `dev` has an entity providing `facet` (`hasFacet(dev, 'bat')` → battery). |
| `facets(dev)` | The facet names a device supports as a list (`facets('device_id=…')` → `['bat','temp']`). |
| `props(dev)` | The readable properties a device supports — generic `value`/`state`/`isOn`/`isOff` plus its facets. |
| `actions(dev)` | The verbs a device supports (from its primary domain): `['on','off','toggle',…]`. |
| `entityInfo(entity)` | Table inspecting an entity id: `id`, `domain`, `type`, `device`, `state`, `attributes`, `actions`. |
| `lookupDevice(room, type, name)` | First device matching the criteria; returns its `device_id=…` (empty criteria match anything). |
| `parent(entity)` | The `device_id=…` an entity belongs to, or `nil`. |
| `listdevices([withEntities])` | Logs the device table — `name id room`; `listdevices(true)` also logs each entity (`entity_id type [facet]`). |
| `devices()` | The devices as a list of tables: `{id, name, room, type, entities, facets, props, actions}` (alias `getDevices`). |
| `hometable()` | Logs (and returns) a hometable grouped by room — one `roomName = { deviceName = "device_id=…",  -- type }` per room, so `livingRoom.kitchenLight:isOn` works. |
| `refresh()` | Re-fetches the HASS device/entity/area registries — pick up device renames/additions without a restart. |
| `serviceCalls([domain], [service])` | Recorded HASS service calls (offline `test` runs only) as a list of `{domain, service, data}` tables; `size(serviceCalls('light','turn_on'))` counts matching calls. |
| `hassVersion()` | The connected Home Assistant version string. |
| `hassInfo()` | Table of HASS instance config: `version`, `name`, `timezone`, `latitude`/`longitude`/`elevation`, `currency`. |
| `size(t)` | Number of elements. |
| `type(v)` | EventScript/Lua type name: `nil`, `boolean`, `number`, `string`, `table`, `function` (`userdata` for anything else). |
| `assert(v, msg)` | Returns `v` if truthy, else raises an error with `msg` (argument checking). |
| `rnd(a, b)` | Random integer in `[a, b]`. |
| `pairs(t)` / `ipairs(t)` | Iterate a table (§9). |
| `concat(a, b)` | String concatenation (the `++` operator). |
| `coalesce(a, b)` | Nil-coalesce (the `??` operator). |
| `table(array, hash)` | Build a table. |
| `math.abs/max/min/floor/ceil/sqrt` | Math helpers. |
| `json.encode(v)` / `json.decode(s)` | JSON round-trip. |
| `mireds(k)` / `kelvin(m)` | Color-temperature conversion (mireds ↔ Kelvin). |

### The `ER` namespace

The HASS/EventRunner introspection functions are grouped under the built-in
`ER` table:

| Member | Meaning |
|---|---|
| `ER.version` | The EventRunner version string. |
| `ER.hass` | The `hassInfo()` table. |
| `ER.devices()` | Same as `devices()`. |
| `ER.type(dev)` | Same as `deviceClass(dev)`. |
| `ER.entities(dev)` | Same as `entities(dev)`. |
| `ER.entityInfo(entity)` | Same as `entityInfo(entity)`. |
| `ER.parent(entity)` | Same as `parent(entity)`. |
| `ER.hasFacet(dev, facet)` | Same as `hasFacet(dev, facet)`. |
| `ER.facets(dev)` | Same as `facets(dev)`. |
| `ER.props(dev)` | Same as `props(dev)`. |
| `ER.actions(dev)` | Same as `actions(dev)`. |
| `ER.serviceCalls([domain], [service])` | Same as `serviceCalls(...)`. |
| `ER.lookup(room, type, name)` | Same as `lookupDevice(room, type, name)`. |
| `ER.propAction` | Writable table of custom prop-action handlers (name → function); see *Custom prop actions*. |

### The `RGB` namespace

`RGB.<name>` returns an `[r, g, b]` list (0–255) for the named X11 color —
e.g. `lamp:color = RGB.linen`. Names are camelCase (spaces removed, first
letter lowercase). The full list lives in `src/eventrunner/colors.py`.

Two kinds of time appear as constants:

- **Short time** — seconds since midnight: `now` (full-second resolution, read
  live), and `sunrise`/`sunset`/`dawn`/`dusk` (minute resolution, recomputed
  at midnight).
- **Long time** — the local epoch (seconds since 1970): `midnight` is the long
  time of the last midnight, so `midnight + now` is the current long time.

Three prefix operators build long times from a short time or a duration (they
bind tightly, so use parens to add: `+/(10:00+05:00)`):

| Operator | Meaning |
|---|---|
| `+/X` | X seconds from now (`+/10:00` = in 10 hours). |
| `t/X` | X today (`t/10:00` = 10:00 today, even if passed). |
| `n/X` | the next X (`n/10:00` = today's 10:00, or tomorrow's if passed). |

They accept the solar names too: `t/sunset` is today's sunset, and `n/sunset`
is the *next* sunset (tomorrow's value is recomputed, not reused).

(`HHMM()` returns a **string** for logging, so don't do arithmetic on it.)

---

## 9. Tables

```text
local t = {1, 2, 3}          -- list
local u = {name='kitchen'}   -- map
local v = {1, 2, name='x'}   -- mixed
```

Index with `t[1]` or `t.name`; use `pairs(t)`/`ipairs(t)` in `for` loops.
`size(t)` counts elements.

A large table is often spread over several lines (the generated `hometable()`
uses this form). The closing `}` may sit at the left margin or be indented —
both read as the same table — and a trailing comma on the last entry is ok:

```text
vardagsrum = {
  vardagsrum = 'device_id=…',
}
```

---

## 10. The `event` variable and `:trigger`

Inside a rule action, **`event`** is the triggering event.

```text
#hue_event{id='$id', type='$t'} => log('got %s', event)
```

**`:trigger`** is a head suffix meaning "fire on any value change, whatever the
value": `star:state:trigger => log(...)` runs on both the on and off edges.

---

## 11. Cron guards

`date`, `day`, `month`, and `wday` are boolean **guards** — they never trigger a
rule on their own; they qualify another trigger.

```text
@@00:01 & wday('fri-sat') => log("weekend minute")
motion:breached & date("* 8-17 * * *") => log("daytime motion")
```

The five fields are `minute hour day month weekday` (weekday `1`=Sun … `7`=Sat).
Each field supports:

- `*` — any
- `8-17` — range (wrapping `22-2` is allowed)
- `1,3,5` — list
- `10/2`, `10-20/3` — step
- names: `jan`–`dec`, `sun`–`sat`
- `last` / `lastw` — day-of-month field only; `last` is the last day, `lastw`
  its first day of the last week (`last-6`), and `lastw-last` is the whole last
  week

`date` takes the full five fields; `day`/`month`/`wday` fill the leading `*`s
for you.

---

## 12. Buttons, remotes, `:central`, `:key`

Buttons have no single Home Assistant shape, so you write a small translation
rule to normalize whatever HASS emits into a `centralSceneEvent` source
trigger:

```text
#hue_event{device_id='$did', subtype='$s', type='$t'} =>
  post(#device{id="device_id="++did, property='centralSceneEvent',
              value={keyId=s, keyAttribute=t}})
```

The canonical value shape is `{keyId=<key>, keyAttribute=<attr>}`. Once a
button is translated to that, two properties match it:

- **`:central`** — the last value (`btn:central.keyId`,
  `btn:central.keyAttribute`).
- **`:key`** — a shorthand returning `"keyId:keyAttribute"`, so
  `btn:key == '1:initial_press'` matches a single press.

```text
HueButton:key == '1:initial_press' => log("button 1 pressed")
```

We intend to ship standard translations for common integrations (e.g. Hue
buttons); the rule above shows the pattern to add for anything else.

---

## 13. Configuration (`eventrunner.toml`)

```toml
[hass]
url = "ws://localhost:8123/api/websocket"
token_file = ".hass_token"

[runner]
rules_file = "rules.es"
vars_file = ".eventrunner-vars.json"
# clock = "2027-12-20T07:00:00"   # pin time-of-day
# speed = 60                       # offline: N× real time
# speed = "instant"                # offline: fast-forward
# exit = "42"                      # offline: stop after 42h

[location]
latitude = 59.3293
longitude = 18.0686                # for sunrise/sunset/dawn/dusk

[targets.local]
url = "ws://localhost:8123/api/websocket"
token_file = ".hass_token"

[targets.prod]
url = "ws://192.168.50.246:8123/api/websocket"
token_file = ".prod_hass_token"
```

Run with `eventrunner run config.toml` (add `--offline` to use the in-process
fake HASS and the virtual clock) or `eventrunner compile rules.es` to inspect
the generated Python.

Named `[targets.NAME]` tables are connection presets: `--target NAME` applies
that target's `url` / `token` / `token_file` (and `offline = true` when present)
over the `[hass]` section — handy for running the same rules file against
test and production without editing the config:

```sh
eventrunner run config.toml --target prod --rules rules.es
```

---

## 14. Not yet implemented

These keywords are reserved for future rule modifiers and are not yet usable:
`since`, `debounce`, `cooldown`, `every`, `first_in`.
