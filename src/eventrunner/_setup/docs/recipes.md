# Automation recipes

Standard rules to copy, adapt, and combine. Bind your own device names first
(see the tutorial and `hometable()`); the names below are placeholders.

## Motion turns a light on

```text
motion:breached => light:on
```

Turn it off again after a delay:

```text
motion:breached =>
  light:on;
  wait(2min);
  light:off
```

## Sunset and sunrise

```text
@sunset => light:on
@sunrise => light:off
```

Run a little after sunset:

```text
@sunset+00:10 => light:on
```

## Only at night

```text
motion:breached & 22:00..06:00 => light:on
```

## Weekdays only

```text
motion:breached & wday('mon-fri') => light:on
```

## Weekday/weekend schedule (cutoff after midnight)

```text
@08:00 & wday('mon-fri') => light:on    -- weekday morning
@17:00 & wday('mon-fri') => light:off    -- weekday evening

@17:00 & wday('fri') => light:on        -- weekend starts Friday 17:00
@09:00 & wday('sat') => light:off       -- weekend ends Saturday 09:00 (after midnight)
```

`wday(...)` is evaluated at the rule's *current* time. The Friday rule fires at
17:00 while the day is still `fri`; the Saturday-morning cutoff fires at 09:00
when the day has already become `sat` — so each guard names the day it actually
runs on.

## A manual override / vacation pause

```text
#override_on => $vacation = true
#override_off => $vacation = false

@08:00 & wday('mon-fri') & !$vacation => light:on
```

`$vacation` is a global variable; it persists across restarts **only** when
`[runner] vars_file` is configured. Toggle it from another rule, or one-shot:
`eventrunner-cli eval "$vacation = true" --target prod`.

## Color and temperature

```text
light:color = RGB.linen
light:temperature = mireds(2700)
```

## A repeating heartbeat

```text
@@00:00:30 => log('heartbeat')
```

## Reacting to a button

```text
#my_button{button_id='$b'} => log('button %s pressed', b)
```

## Validate a function's arguments

```text
function notify(phone, title, msg)
  assert(type(phone) == 'string', 'phone must be a string')
  assert(type(title) == 'string', 'title must be a string')
  assert(type(msg)   == 'string', 'msg must be a string')
  -- ...
end
```

See `docs/es-reference.md` for the full language, and `docs/seed.md` to build a
fake house for offline tests.
