# EventScript Tutorial

This tutorial builds a small set of home-automation rules step by step. It
assumes you've never seen EventScript before — only that you have a Home
Assistant instance (or are happy to run against the built-in fake one).

You'll need the EventRunner service running, described in the root `README.md`.
For the examples here you can run **offline** (no HASS needed) with:

```sh
eventrunner run examples/app/eventrunner.toml --offline
```

or against a real HASS by pointing the config at it (see the
[reference](es-reference.md) §13).

---

## Contents

- [1. The shape of a rule](#1-the-shape-of-a-rule)
- [2. Turning a light on with a motion sensor](#2-turning-a-light-on-with-a-motion-sensor)
- [3. Turning it off again after a delay](#3-turning-it-off-again-after-a-delay)
- [4. Time-of-day triggers](#4-time-of-day-triggers)
- [5. Reacting to a button](#5-reacting-to-a-button)
- [6. Remembering things with `$variables`](#6-remembering-things-with-variables)
- [7. Weekdays and dates (cron guards)](#7-weekdays-and-dates-cron-guards)
- [8. Sunrise and sunset](#8-sunrise-and-sunset)
- [9. Fast-forwarding time for tests](#9-fast-forwarding-time-for-tests)
- [10. Stopping on a condition](#10-stopping-on-a-condition)
- [11. `trueFor` — "has been true for a while"](#11-truefor--has-been-true-for-a-while)
- [12. Defining functions](#12-defining-functions)
- [13. Logging](#13-logging)
- [14. Control flow](#14-control-flow)
- [Where to go next](#where-to-go-next)

## 1. The shape of a rule

Every rule is **`condition => action`**: when the condition fires, the action
runs.

```text
-- rules.es
log("rules loaded")
```

That first line has no `=>`, so it's just evaluated once at load — it prints
`rules loaded`. Now a real rule:

```text
@@00:00:05 => log("tick")
```

`@@interval` is a repeating timer, so this logs `tick` every five seconds. Run
it and press Ctrl-C when you're bored.

---

## 2. Turning a light on with a motion sensor

Say you have a motion sensor and a light. When the sensor **breaches** (detects
motion), turn the light on:

```text
motion:breached => light:on
```

`motion` and `light` are the names you gave the devices. A `:prop` condition
like `motion:breached` fires **when that property changes** — in this case when
the sensor goes from safe to breached.

Names are bound as variables in the rules file — assign each a device string:

```text
motion = 'hallwayMotion'        -- a device name
light  = 'light.hallway'         -- or a raw entity id
```

A quoted string also works inline: `'hallwayMotion':breached =>
'light.hallway':on`.

---

## 3. Turning it off again after a delay

Add a pause, then turn it off:

```text
motion:breached =>
  light:on;
  wait(2min);
  light:off
```

`wait(2min)` pauses **this rule** for two (virtual) minutes, then continues.
`5s`, `30sec`, `2min`, `1h`, `2d` all work.

Each trigger starts a fresh run, even if the rule is already running or
waiting. So a second motion event during the `wait(2min)` starts a second run,
and the first run's `light:off` can fire while the second is still "on".
Prefix the rule with `single` to run one instance at a time:

```text
single motion:breached => light:on; wait(2min); light:off
```

Other execution policies (`since`, `debounce`, …) are planned but not
implemented yet.

---

## 4. Time-of-day triggers

`@HH:MM` fires once a day at that time:

```text
@22:00 => light:off
```

`22:00..06:00` is a time window (true between the two times):

```text
motion:breached & 22:00..06:00 => log("night motion")
```

The `&` joins a trigger with a **guard** — the rule only logs when the motion
event happens *and* it's between 22:00 and 06:00.

---

## 5. Reacting to a button

Buttons arrive as Home Assistant **events**, matched with `#name{...}`:

```text
#my_button{button_id='$b'} => log('button %s pressed', b)
```

`'$b'` binds the event's `button_id` field to a local `b` you can use in the
action. You can also constrain a binding:

```text
#sensor{value='$v>100'} => log('high: %s', v)
```

The full button/remote story is in the [reference](es-reference.md) §12 — it
ends with `btn:key == '1:initial_press'` style rules.

---

## 6. Remembering things with `$variables`

Rules are short-lived, so to remember state across runs use a `$var`. It's
written to a file and survives a restart:

```text
#sensor{value='$v'} => $last = v
@@00:01 => log("last value: %s", $last)
```

Read it anywhere: `$last`.

`local x = …` is a per-rule temporary; a bare `x = …` is a script-wide
assignment available to later rules.

---

## 7. Weekdays and dates (cron guards)

Guards let you ask "is it the weekend?" etc.:

```text
motion:breached & wday('fri-sat') => log("weekend motion")
```

`wday('mon-fri')`, `month('jan,mar,jun')`, `day('1,3,5')`, and the full
`date("min hour day month wday")` are covered in the
[reference](es-reference.md) §11.

---

## 8. Sunrise and sunset

With `[location]` set in the config, the solar constants and triggers work:

```text
@sunset => light:on
@sunrise => light:off
```

`@sunset+00:10` runs ten minutes after sunset. The values are also readable:
`sunset`, `sunrise`, `dawn`, `dusk` (seconds since midnight).

---

## 9. Fast-forwarding time for tests

When you're developing schedules, you don't want to wait real days. Run
offline and pin the clock, then speed it up:

```text
%%clock 2027-12-20T07:00:00
%%speed instant
%%exit 168     -- stop after 168 virtual hours (a week)

@sunset & wday('mon') => log("Monday sunset!")
```

- `%%clock` pins the start time.
- `%%speed instant` jumps straight from one timer to the next, so a week of
  schedules runs in seconds.
- `%%exit 168` stops the run after 168 virtual hours.

A numeric `%%speed 60` runs 60× real time instead.

---

## 10. Stopping on a condition

A rule can end the whole run — useful for shell test scripts:

```text
#test{status='$s'} & s == 'done' => exit(0)
#test{status='$s'} & s == 'failed' => exit(1)
```

`exit(code)` stops the process with that exit code.

---

## 11. `trueFor` — "has been true for a while"

Some automations should fire only after a condition has *stayed* true for a
while — for example, "the light has been on for five minutes":

```text
trueFor(00:05, light:isOn) => log("light on for 5 min")
```

`trueFor(duration, expr)` is a **stateful** guard: when `expr` changes, a true
value starts a timer and a false value cancels it. The rule runs once if the
timer elapses with `expr` still true.

`expr` must be something with a **state you can read back** — a property like
`light:isOn`, or a remembered value. A one-shot event has no state, so
`trueFor(00:05, #button)` is meaningless. If your device only emits separate
"on" and "off" events, remember the state in a **trigger variable** and test
that:

```text
triggerVar pump             -- non-persistent global; writes re-fire rules

#pump_on  => pump = true
#pump_off => pump = false
trueFor(00:05, pump) => log("pump on for 5 min")
```

Writing `pump` re-fires any rule that reads it, so `trueFor(00:05, pump)` works
exactly like a property trigger — the trigger variable keeps the state across
the two events (unlike `$var`, it isn't written to disk).

---

## 12. Defining functions

Repeating logic? Write it once as a function. The `->` arrow makes a small
anonymous function:

```text
double = (x) -> x * 2
log('%s', double(21))          -- 42
```

For a body with several statements, use `function … end`:

```text
function blink()
  light:on;
  wait(1);
  light:off
end

motion:breached => blink()
```

`function name(...) … end` is shorthand for `name = function(...) … end`.
Functions recurse and close over surrounding variables. A body that uses
`wait` or a `:verb` is async and is awaited at the call site.

The full syntax (multi-parameter arrows, recursion, higher-order use) is in
**es-reference.md → Lambdas and functions**.

---

## 13. Logging

`log(fmt, ...)` prints one line, using C-style `%` placeholders:

```text
light = 'light.kitchen'
log('%s brightness %d%%', light, light:brightness)   -- %% prints a literal %
log('time of day: %s', now)
```

A string with no placeholders prints as-is: `log("done")`.

### Colored lines

`log.<color>(...)` prints in colour — useful for picking an event out of a busy
run:

```text
log.red('alarm!')
log.yellow('heartbeat')
log.green('done')
```

Colours: `black`, `red`, `green`, `yellow`, `blue`, `magenta`, `cyan`, `white`,
`gray`/`grey`, and the `bright_*` variants (`bright_red`, `bright_green`, …).

### Format without logging

`fmt(fmt, ...)` returns the formatted string instead of printing it:

```text
msg = fmt('%s brightness %d%%', light, light:brightness)
```

### Per-rule log control

`%%` header directives tune what a rule logs:

```text
%%silent                    -- no "rule fired" line for this rule
motion:breached => light:on

%%verbose                   -- extra detail (source line, waits)
%%color red                 -- colour this rule's log(...) output
%%syscolor yellow           -- colour the engine's "fired"/"waiting" lines
motion:breached => log('motion!')
```

`%%normal` is the default; several `%%` lines before a rule all apply to it.

---

## 14. Control flow

A rule action can be more than a one-liner. Blocks are opened by a keyword and
closed by `end` (or `until`), with the body indented.

### if / elseif / else

```text
light:isOn =>
  if light:brightness > 80 then
    log('very bright')
  elseif light:brightness > 30 then
    log('medium')
  else
    log('dim')
  end
```

Comparison and logic: `==`, `!=` (or `~=`), `<`, `<=`, `>`, `>=`, `&` (and),
`|` (or).

### for

Count with a numeric `for`:

```text
for i = 1, 5 do
  log('count %s', i)
end
```

Iterate a table's key/value pairs with `pairs`, or its array part with
`ipairs`:

```text
rooms = {kitchen = 'light.kitchen', living = 'light.living'}
for room, entity in pairs(rooms) do
  log('%s -> %s', room, entity)
end

lights = {'light.kitchen', 'light.living'}
for _, entity in ipairs(lights) do
  log('checking %s', entity)
end
```

### while and repeat

```text
local n = 3
while n > 0 do
  log('countdown %s', n)
  n = n - 1
end

local m = 0
repeat
  m = m + 1
until m >= 3
```

### case

`case` dispatches on a value — a compact chain of `if`s:

```text
case light:brightness
  || 0   >> log('off')
  || 100 >> log('full')
  || _   >> log('dimmed')
end
```

Labels are constants; `_` is the default.

### Scoping, break, return

`local` keeps a name inside its block; `break` leaves a loop; `return v` ends
the rule with a value. A bare `do … end` opens a new local scope. The full
grammar is in **es-reference.md → Control flow**.

## Where to go next

- **[es-reference.md](es-reference.md)** — the full language and property
  reference.
- **[ER-spec.md](ER-spec.md)** — the design spec and EventScript→Python
  mapping (for maintainers).
- **`examples/`** — working rule files (`rules.es`, `schedule.es`,
  `test-hue.es`).
