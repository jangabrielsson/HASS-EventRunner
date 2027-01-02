"""Machine-readable capability description (``eventrunner.capabilities.v1``).

A single, version-matched snapshot of the implemented EventScript surface:
statements, operators, builtins, namespaces, header directives, the
property/action vocabulary, and the CLI commands. Agents (and tooling) use this
to avoid inventing syntax; the vocabulary is derived from the code where
possible so it cannot drift from the runtime.
"""

from __future__ import annotations

from typing import Any

from . import __version__
from .colors import RGB_COLORS
from .compiler.codegen import _BINARY_OPS, _COMPOUND_OPS
from .props import (
    ACTION_SERVICE,
    ACTION_SERVICE_BY_DOMAIN,
    FACET_PROPERTY,
    PROP_ATTRIBUTE,
    SOLAR_NAMES,
    STATE_PROPS,
)

SCHEMA = "eventrunner.capabilities.v1"

# Reserved by the grammar but not implemented yet — do not use.
RESERVED_NOT_IMPLEMENTED = ["since", "debounce", "cooldown", "every", "first_in"]

# ES-callable functions. ``kind`` is "runtime" (mapped to the ``env`` object) or
# "builtin" (injected as a bare name). Names are the EventScript spelling.
FUNCTIONS: list[dict[str, str]] = [
    # -- runtime (env) -----------------------------------------------------
    {"name": "post", "kind": "runtime", "signature": "post(event[, time])", "summary": "emit an event now, or schedule one at ``time``"},
    {"name": "syslog", "kind": "runtime", "signature": "syslog(category)", "summary": "tag subsequent log output with a HASS syslog category"},
    {"name": "defvar", "kind": "runtime", "signature": "defvar(name, value)", "summary": "define a script global from a dynamic name"},
    {"name": "eval", "kind": "runtime", "signature": "eval(source)", "summary": "evaluate an EventScript string (a ``=>`` string registers a rule)"},
    {"name": "assert", "kind": "runtime", "signature": "assert(cond[, message])", "summary": "raise unless ``cond`` is truthy"},
    {"name": "serviceCalls", "kind": "runtime", "signature": "serviceCalls([domain, service])", "summary": "recorded HASS service calls (offline testing)"},
    {"name": "service", "kind": "runtime", "signature": "service(name[, data])", "summary": "call a HASS service by name"},
    {"name": "hometable", "kind": "runtime", "signature": "hometable()", "summary": "print the hometable literal for the discovered house"},
    {"name": "listdevices", "kind": "runtime", "signature": "listdevices([with_entities])", "summary": "list devices (optionally with their entities)"},
    {"name": "triggerVar", "kind": "runtime", "signature": "triggerVar name[, ...]", "summary": "declare a bare global as a trigger variable"},
    {"name": "enable", "kind": "runtime", "signature": "enable(group)", "summary": "enable every rule in a group"},
    {"name": "disable", "kind": "runtime", "signature": "disable(group)", "summary": "disable every rule in a group"},
    {"name": "refresh", "kind": "runtime", "signature": "refresh()", "summary": "re-read the entity/device registry"},
    {"name": "sleep", "kind": "runtime", "signature": "sleep(seconds)", "summary": "pause the rule (also ``wait(seconds)``)"},
    {"name": "again", "kind": "runtime", "signature": "again(n)", "summary": "repeat the current ``trueFor`` action n times"},
    # -- builtin -----------------------------------------------------------
    {"name": "concat", "kind": "builtin", "signature": "concat(a, b)", "summary": "string concatenation (``a ++ b``)"},
    {"name": "coalesce", "kind": "builtin", "signature": "coalesce(a, b)", "summary": "``a ?? b`` — return ``b`` when ``a`` is nil"},
    {"name": "table", "kind": "builtin", "signature": "table([array[, hash]])", "summary": "construct a table"},
    {"name": "size", "kind": "builtin", "signature": "size(t)", "summary": "array length / element count"},
    {"name": "log", "kind": "builtin", "signature": "log(fmt, ...)", "summary": "log to stdout; ``log.<color>(fmt, ...)`` for color"},
    {"name": "fmt", "kind": "builtin", "signature": "fmt(fmt, ...)", "summary": "C-style format without logging"},
    {"name": "mireds", "kind": "builtin", "signature": "mireds(kelvin)", "summary": "Kelvin → mireds"},
    {"name": "kelvin", "kind": "builtin", "signature": "kelvin(mireds)", "summary": "mireds → Kelvin"},
    {"name": "type", "kind": "builtin", "signature": "type(value)", "summary": "EventScript type name (nil/boolean/number/string/table/function/userdata)"},
    {"name": "HHMM", "kind": "builtin", "signature": "HHMM([time])", "summary": "time-of-day as ``HH:MM``"},
    {"name": "HHMMSS", "kind": "builtin", "signature": "HHMMSS([time])", "summary": "time-of-day as ``HH:MM:SS``"},
    {"name": "timeparts", "kind": "builtin", "signature": "timeparts([time])", "summary": "date parts table (year/month/day/hour/min/sec/wday/yday)"},
    {"name": "strftime", "kind": "builtin", "signature": "strftime(fmt[, time])", "summary": "format with Python strftime codes"},
    {"name": "mktime", "kind": "builtin", "signature": "mktime(parts)", "summary": "date-parts table → epoch"},
    {"name": "date", "kind": "builtin", "signature": "date(spec)", "summary": "cron guard on all fields (min hour day month wday)"},
    {"name": "day", "kind": "builtin", "signature": "day(spec)", "summary": "cron guard on day-of-month"},
    {"name": "month", "kind": "builtin", "signature": "month(spec)", "summary": "cron guard on month"},
    {"name": "wday", "kind": "builtin", "signature": "wday(spec)", "summary": "cron guard on weekday (1=Sun..7=Sat)"},
    {"name": "cancel", "kind": "builtin", "signature": "cancel(ref)", "summary": "cancel a scheduled ``post(event, time)``"},
    {"name": "rnd", "kind": "builtin", "signature": "rnd(a, b)", "summary": "random integer in ``[a, b]`` inclusive"},
    {"name": "pairs", "kind": "builtin", "signature": "pairs(t)", "summary": "iterate (key, value) pairs"},
    {"name": "ipairs", "kind": "builtin", "signature": "ipairs(t)", "summary": "iterate the array part as (1-based index, value)"},
    # -- head guards -------------------------------------------------------
    {"name": "trueFor", "kind": "guard", "signature": "trueFor(duration, expr)", "summary": "stateful head guard: true after ``expr`` held for ``duration``"},
    {"name": "once", "kind": "guard", "signature": "once(expr[, duration])", "summary": "rising-edge head guard"},
]

NAMESPACES: dict[str, Any] = {
    "math": ["abs", "max", "min", "floor", "ceil", "sqrt"],
    "json": ["encode", "decode"],
    "RGB": f"{len(RGB_COLORS)} named colors (camelCase, e.g. RGB.linen)",
    "n": "next time/solar: n/86340 (time-of-day) and n/sunset (solar)",
    "t": "today at a time-of-day: t/86340",
}

TIME_CONSTANTS = ["now", "midnight", "sunrise", "sunset", "dawn", "dusk"]

STATEMENTS = [
    "if cond then ... elseif ... else ... end",
    "while cond do ... end",
    "repeat ... until cond",
    "for k, v in pairs(t) do ... end",
    "local name = value",
    "function name(...) ... end (also table.key = function(...) ... end)",
    "return [value...]",
    "break",
    "single <rule>  (run one instance at a time)",
    "triggerVar name[, name...]",
]

OPERATORS = {
    "binary": sorted(_BINARY_OPS),
    "compound_assignment": sorted(_COMPOUND_OPS),
    "unary": ["not"],
    "sugar": {"++": "concat", "??": "coalesce"},
}

TYPES = ["nil", "boolean", "number", "string", "table", "function", "userdata"]

HEADER_DIRECTIVES = {
    "file": ["clock", "speed", "exit", "python", "include"],
    "rule": ["start", "disabled", "catchup", "verbose", "silent", "normal", "group", "name", "syscolor", "color"],
    "file_default": "%%%name value — set a file-scoped default for a rule directive",
}

PROPERTIES = {
    "state_predicates": sorted(STATE_PROPS),
    "attributes": dict(PROP_ATTRIBUTE),
    "solar": list(SOLAR_NAMES),
    "facets": dict(FACET_PROPERTY),
}

ACTIONS = {
    "generic": dict(ACTION_SERVICE),
    "by_domain": {d: dict(v) for d, v in ACTION_SERVICE_BY_DOMAIN.items()},
}

CLI_COMMANDS = [
    "setup",
    "compile",
    "run",
    "check",
    "doctor",
    "discover",  # devices | entities | entity | hometable | seed
    "solar",
    "eval",
    "serve",
    "test",
    "scenario",
    "capabilities",
    "guidance",  # status | diff | update | init | check
]

OUTPUT_SCHEMAS = [
    "eventrunner.check.v1",
    "eventrunner.doctor.v1",
    "eventrunner.test.v1",
    SCHEMA,
    "eventrunner.guidance.v1",
]


def capabilities() -> dict[str, Any]:
    """Return the full capability description as a plain dict."""
    return {
        "schema": SCHEMA,
        "version": __version__,
        "language": {
            "statements": STATEMENTS,
            "operators": OPERATORS,
            "types": TYPES,
            "comments": ["-- line comment"],
            "reserved_not_implemented": RESERVED_NOT_IMPLEMENTED,
            "rule_head": [
                "@HH:MM[:SS]  (also @daily / @interval N / @between A B)",
                "@sunset[± duration]  (sunrise/sunset/dawn/dusk)",
                "#type{field=...}  (event trigger)",
                "guards: bare callable (wday('fri'), $var, obj:prop, …) joined with &",
                "action: obj:verb or obj:prop = value  after =>",
            ],
        },
        "builtins": {
            "functions": FUNCTIONS,
            "namespaces": NAMESPACES,
            "time_constants": TIME_CONSTANTS,
        },
        "header_directives": HEADER_DIRECTIVES,
        "properties": PROPERTIES,
        "actions": ACTIONS,
        "cli": {
            "commands": CLI_COMMANDS,
            "discover_subcommands": ["devices", "entities", "entity", "hometable", "seed"],
            "output_schemas": OUTPUT_SCHEMAS,
        },
    }
