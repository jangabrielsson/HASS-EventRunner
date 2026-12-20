# EventScript Reference

EventScript is the rule language used by EventRunner. It compiles to async
Python, but you never need to know that: you write small rules that react to
your Home Assistant devices. This reference assumes no knowledge of ER7 or Lua.

A rules file is plain text, one rule per line (with optional indented
continuation lines). Comments start with `--`.

```text
-- rules.es
motion:breached => light:on
```

---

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

Multiple actions are separated by semicolons or written one per line:

```text
motion:breached =>
  light:on;
  wait(5min);
  light:off
```

A line is a **condition** (`=>` present) or a **bare expression** evaluated at
load time (no `=>`):

```text
log("rules loaded")          -- runs once, at load
x = 'light.kitchen'          -- a script-global assignment (see §7)
```

---

## 2. File header (`%%` directives)

Lines starting with `%%` at the top of the file set options. Both
`%%name value` and `%%name:value` are accepted, and a trailing `--` comment is
ignored.

| Directive | Meaning |
|---|---|
| `%%clock 2027-12-20T07:00:00` | Pin the time-of-day. Offline: the virtual clock starts there. Online: becomes a ± offset. |
| `%%speed 60` | Offline: run the virtual clock 60× real time. |
| `%%speed instant` | Offline: jump straight to each timer's deadline (fast-forward). |
| `%%exit 42` | Offline: stop after 42 virtual hours (`42h`, `90m`, `30s`, `2d` also accepted). |
| `%%start` | Mark the next rule to evaluate once at startup. |
| `%%group NAME` | Put the next rule in a named group. |
| `%%verbose` / `%%silent` / `%%normal` | Logging for the next rule. |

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
light:isOn                 -- is the light on?
light:value = 40           -- set brightness to 40
light:on                   -- turn the light on
```

### What `name` can be

Resolution order (first match wins):

1. `device_id=<uuid>` — a literal Home Assistant device id.
2. an **auto-name** — the device's name turned into `camelCase`
   (`"Bedroom light"` → `bedroomLight`).
3. a `[bindings]` entry from `eventrunner.toml`.
4. a bare-assigned variable (§7).
5. a raw entity id (`light.kitchen`), or a quoted one (`'light.kitchen'`).

You can bind a friendlier name in the config file:

```toml
[bindings]
bedroom = "Bedroom light"
```

or in the rules file:

```text
bedroom = 'Bedroom light'
bedroom:on
```

### Property vocabulary

| Property | Meaning |
|---|---|
| `state` | `true` when on, else `false`. |
| `isOn` / `isOff` | On/off booleans. |
| `breached` / `safe` | Binary-sensor pair (`on`/`open`/`unlocked` ⇒ breached). |
| `isOpen` / `isClosed` | Cover/door state. |
| `value` | The device's "main value": brightness for a dimmable light (0–100), position for a cover, else the coerced state. |
| `brightness` | Light brightness 0–100 (alias of `value` on lights). |
| `temp` | Temperature (climate/thermometer). |
| `position` | Cover position 0–100. |
| `volume` | Media-player volume 0–100. |
| `color` | Light RGB color. |
| `temperature` | Light color temperature. |
| `bat` / `lux` / `hum` / `power` / `energy` | Battery, illuminance, humidity, power, energy sensor facets. |
| `central` | The last `centralSceneEvent` value (button events). |
| `key` | The last button key as `"keyId:keyAttr"`, e.g. `"1:initial_press"`. |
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

Guards are just additional boolean expressions joined with `&`:

```text
motion:breached & wday('fri-sat') => log("weekend motion")
```

### Time triggers

| Trigger | Meaning |
|---|---|
| `@HH:MM` (or `@HH:MM:SS`) | Daily at that time. |
| `@@interval` | Repeat every interval (`@@5s`, `@@00:01:00`). |
| `22:00..06:00` | Time window (true between the two times; fires at the boundaries). |
| `@sunrise` / `@sunset` / `@dawn` / `@dusk` | Daily at that solar time. Offsets: `@sunset+00:10`. |

```text
@15:00 => log("afternoon")
@@00:00:05 => log("heartbeat")
@sunset => light:on
```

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

`post(#device{id='device_id=…', property='centralSceneEvent', value={keyId=1,
keyAttr='pressed'}})` is the bridge for button/remote events (§12).

---

## 6. Variables

| Kind | Syntax | Scope |
|---|---|---|
| Local | `local x = 1` | The rule that declares it. |
| Script global | `x = 1` (bare assignment) | All rules; exists from the point of assignment onward. |
| Persistent | `$x = 1`, read `$x` | Saved to `vars_file`, survives restarts. |

A bare name used as the object of `:prop` also resolves against script globals
(`btn = 'device_id=…'` then `btn:on`).

---

## 7. Control flow

```text
if cond then ... elseif cond then ... else ... end
while cond do ... end
repeat ... until cond
for i = 1, 10 do ... end          -- numeric, optional ,step
for i = 1, 10, 2 do ... end
for k, v in table do ... end      -- iterator
```

`return VALUE` ends the rule; `break` exits a loop.

---

## 8. Built-in functions

| Function | Returns / effect |
|---|---|
| `log(fmt, ...)` | Logs a `%`-formatted line (also `log.red(...)`, `log.green(...)`, …). |
| `fmt(fmt, ...)` | Returns the formatted string without logging. |
| `wait(sec)` | Pauses the rule for `sec` seconds (`wait(2min)`). |
| `post(event)` | Emits a source trigger (see §5). |
| `return v` | Returns `v` from the rule. |
| `exit(code)` | Terminates the whole run with exit `code` (`exit(0)`, `exit(1)`). |
| `HHMM()` / `HHMMSS()` | Current time-of-day strings. |
| `date(spec)` | Cron guard, `"min hour day month wday"`. |
| `day(s)` / `month(s)` / `wday(s)` | Cron guards on one field (§11). |
| `deviceClass(dev)` | The device's class string (e.g. `"light"`). |
| `parent(entity)` | The `device_id=…` an entity belongs to, or `nil`. |
| `size(t)` | Number of elements. |
| `rnd(a, b)` | Random integer in `[a, b]`. |
| `pairs(t)` / `ipairs(t)` | Iterate a table (§9). |
| `concat(a, b)` | String concatenation (the `++` operator). |
| `coalesce(a, b)` | Nil-coalesce (the `??` operator). |
| `table(array, hash)` | Build a table. |
| `math.abs/max/min/floor/ceil/sqrt` | Math helpers. |
| `json.encode(v)` / `json.decode(s)` | JSON round-trip. |

The solar constants `sunrise`, `sunset`, `dawn`, `dusk` are plain values
(seconds since midnight, recomputed daily) usable in any expression:
`sunset - HHMM()`.

---

## 9. Tables

```text
local t = {1, 2, 3}          -- list
local u = {name='kitchen'}   -- map
local v = {1, 2, name='x'}   -- mixed
```

Index with `t[1]` or `t.name`; use `pairs(t)`/`ipairs(t)` in `for` loops.
`size(t)` counts elements.

---

## 10. `event`, `:central`, `:key`, `:trigger`

Inside a rule action, **`event`** is the triggering event.

```text
#hue_event{id='$id', type='$t'} => log('got %s', event)
```

- **`:central`** returns the last `centralSceneEvent` value for a device
  (`btn:central.keyId`, `btn:central.keyAttr`).
- **`:key`** is a shorthand: `btn:key` is `"keyId:keyAttr"`, so
  `btn:key == '1:initial_press'` matches a single button press.
- **`:trigger`** is a head suffix meaning "fire on any value change, whatever
  the value": `star:state:trigger => log(...)` runs on both on and off.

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
- `last` / `lastw` — day-of-month field only

`date` takes the full five fields; `day`/`month`/`wday` fill the leading `*`s
for you.

---

## 12. Buttons and remotes

Buttons have no single Home Assistant shape, so you write a small translation
rule to normalize whatever HASS emits into a `centralSceneEvent`:

```text
#hue_event{device_id='$did', subtype='$s', type='$t'} =>
  post(#device{id="device_id="++did, property='centralSceneEvent',
              value={keyId=s, keyAttr=t}})

HueButton:key == '1:initial_press' => log("button 1 pressed")
```

Then `btn:key` / `btn:central` match any button source the same way.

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

[bindings]
bedroom = "Bedroom light"
```

Run with `eventrunner run config.toml` (add `--offline` to use the in-process
fake HASS and the virtual clock) or `eventrunner compile rules.es` to inspect
the generated Python.

---

## 14. Not yet implemented

These keywords are reserved for future rule modifiers and are not yet usable:
`single`, `since`, `debounce`, `cooldown`, `every`, `first_in`, `case`.
