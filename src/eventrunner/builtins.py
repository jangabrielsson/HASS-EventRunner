"""Built-in functions and helpers available to compiled EventScript.

The code generator emits calls to these by bare name (``concat``, ``coalesce``,
``table``, ``size``, ``log``, ``math.floor``, ``json.encode``, …), and the
evaluator injects them into the compiled function's namespace.
"""

from __future__ import annotations

import contextvars
import inspect
import json as _json
import logging
import math as _math
import random as _random
from datetime import datetime as _datetime
from typing import Any

from .clock import datetime_to_epoch, display_now, epoch_to_datetime, format_now
from .colors import RGB
from .cron import date_test as _date_test
from .table import Table

logger = logging.getLogger("eventrunner")


async def maybe_await(value: Any) -> Any:
    """Await ``value`` if it's awaitable, else return it unchanged.

    Used at async call sites so a called EventScript function may be sync or
    async without the caller knowing which. ``inspect.isawaitable`` (not
    ``asyncio.iscoroutine``) is the correct test: on Python 3.11
    ``asyncio.iscoroutine`` misclassifies plain generators as coroutines, which
    made ``for … in ipairs(…)`` fail with "object generator can't be used in
    'await' expression".
    """
    if inspect.isawaitable(value):
        return await value
    return value


def concat(a: Any, b: Any) -> str:
    """String concatenation for the ``++`` operator (auto-stringifies)."""
    return str(a) + str(b)


def coalesce(a: Any, b: Any) -> Any:
    """``a ?? b``: return ``a`` unless it is nil (``None``)."""
    return a if a is not None else b


def table(array: list[Any] | None = None, hash: dict[str, Any] | None = None) -> Table:
    """Construct a 1-based EventScript table."""
    return Table(array, hash)


def size(t: Any) -> int:
    """Number of elements (the array part for tables, else ``len``)."""
    if isinstance(t, Table):
        return len(t.array)
    return len(t)


_ANSI_COLORS = {
    "black": "30", "red": "31", "green": "32", "yellow": "33",
    "blue": "34", "magenta": "35", "cyan": "36", "white": "37",
    "gray": "90", "grey": "90",
    "bright_black": "90", "bright_red": "91", "bright_green": "92",
    "bright_yellow": "93", "bright_blue": "94", "bright_magenta": "95",
    "bright_cyan": "96", "bright_white": "97",
}
_RESET = "\033[0m"

# The default color for bare ``log(...)`` calls in the current rule (``%%color``).
# Set by the runtime around ``Rule._invoke``; ``None`` means no color.
_log_color: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "eventrunner_log_color", default=None
)


def colorize(color: str | None, text: str) -> str:
    """Wrap ``text`` in an ANSI color (a name like ``'blue'``, or ``None``)."""
    code = _ANSI_COLORS.get(color) if color else None
    if code is None:
        return text
    return f"\033[{code}m{text}{_RESET}"


class _Log:
    """Callable ``log`` object: ``log(...)`` plain, ``log.<color>(...)`` colored."""

    def __call__(self, format_str: str, *args: Any) -> str:
        code = _ANSI_COLORS.get(_log_color.get()) if _log_color.get() else None
        return self._emit(code, format_str, *args)

    def __getattr__(self, name: str):
        code = _ANSI_COLORS.get(name)
        if code is None:
            raise AttributeError(name)

        def colored(format_str: str, *args: Any) -> str:
            return self._emit(code, format_str, *args)

        return colored

    def _emit(self, code: str | None, format_str: str, *args: Any) -> str:
        message = format_str % args if args else format_str
        ts = _timestamp()
        if code is None:
            logger.info("%s: %s", ts, message)
        else:
            logger.info("%s: \033[%sm%s%s", ts, code, message, _RESET)
        return message


log = _Log()


def _timestamp() -> str:
    """``[YY-MM-DD][HH:MM:SS]`` prefix for log lines (from the display clock)."""
    return format_now(display_now())


def fmt(format_str: str, *args: Any) -> str:
    """Format (C-style ``%``) a string without logging it."""
    return format_str % args if args else format_str


def mireds(kelvin: Any) -> int:
    """Convert a Kelvin color temperature to mireds (``mireds(2700)`` → 370)."""
    return round(1_000_000 / float(kelvin))


def kelvin(mireds_value: Any) -> int:
    """Convert mireds to Kelvin (``kelvin(500)`` → 2000)."""
    return round(1_000_000 / float(mireds_value))


def type(value: Any) -> str:
    """EventScript/Lua type name: ``nil``/``boolean``/``number``/``string``/
    ``table``/``function`` (anything else is ``userdata``)."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (Table, list, tuple, dict)):
        return "table"
    if callable(value):
        return "function"
    return "userdata"


def assert_(condition: Any, message: Any = "assertion failed") -> Any:
    """Lua-style ``assert``: return *condition* if truthy, else raise with
    *message*. Exposed as ``assert(...)`` in EventScript (the codegen maps the
    keyword-safe name)."""
    if not condition:
        raise AssertionError(str(message))
    return condition


def _seconds_since_midnight(value: Any) -> int:
    """Seconds since midnight for ``HHMM``/``HHMMSS``.

    A short time (seconds since midnight) is used as-is; a long time (epoch)
    contributes its day part; ``None`` is the current display-clock time.
    """
    if value is None:
        return int(display_now()) % 86400
    return int(float(value)) % 86400


def HHMM(time: Any = None) -> str:
    """Time-of-day as ``"HH:MM"`` (current time, or a short/long time)."""
    secs = _seconds_since_midnight(time)
    return f"{secs // 3600:02d}:{(secs % 3600) // 60:02d}"


def HHMMSS(time: Any = None) -> str:
    """Time-of-day as ``"HH:MM:SS"`` (current time, or a short/long time)."""
    secs = _seconds_since_midnight(time)
    return f"{secs // 3600:02d}:{(secs % 3600) // 60:02d}:{secs % 60:02d}"


def _to_datetime(time: Any) -> _datetime:
    """Current datetime, or the datetime of a long time (epoch)."""
    return epoch_to_datetime(display_now() if time is None else float(time))


def timeparts(time: Any = None) -> Table:
    """Date parts of the current time (or a long time): ``{year, month, day,
    hour, min, sec, wday, yday}``. ``wday`` is 1=Sunday … 7=Saturday."""
    dt = _to_datetime(time)
    return Table(
        [],
        {
            "year": dt.year,
            "month": dt.month,
            "day": dt.day,
            "hour": dt.hour,
            "min": dt.minute,
            "sec": dt.second,
            "wday": ((dt.weekday() + 1) % 7) + 1,
            "yday": dt.timetuple().tm_yday,
        },
    )


def strftime(fmt: str, time: Any = None) -> str:
    """Format the current time (or a long time) with Python ``strftime`` codes."""
    return _to_datetime(time).strftime(fmt)


def mktime(parts: Any) -> float:
    """Build a long time (local epoch) from ``{year, month, day, hour, min, sec}``."""
    p = parts.hash if isinstance(parts, Table) else parts
    dt = _datetime(
        int(p.get("year", 1970)),
        int(p.get("month", 1)),
        int(p.get("day", 1)),
        int(p.get("hour", 0)),
        int(p.get("min", 0)),
        int(p.get("sec", 0)),
    )
    return datetime_to_epoch(dt)


def _require_spec(name: str, spec: Any) -> str:
    """A cron guard's spec must be a string (e.g. ``wday('fri')``, not ``wday(fri)``)."""
    if not isinstance(spec, str):
        raise TypeError(f"{name}() expects a string spec, got {spec!r}")
    return spec


def date(spec: str) -> bool:
    """Cron guard: ``date("min hour day month wday")`` matches the current time."""
    return _date_test(_require_spec("date", spec))(display_now())


def day(spec: str) -> bool:
    """Cron guard on the day-of-month field (``day('1,3,5')``)."""
    return _date_test("* * " + _require_spec("day", spec))(display_now())


def month(spec: str) -> bool:
    """Cron guard on the month field (``month('jan-feb')``)."""
    return _date_test("* * * " + _require_spec("month", spec))(display_now())


def wday(spec: str) -> bool:
    """Cron guard on the weekday field (``wday('fri-sat')``, 1=Sun..7=Sat)."""
    return _date_test("* * * * " + _require_spec("wday", spec))(display_now())


def cancel(ref: Any) -> None:
    """Cancel a scheduled ``post(event, time)`` (a timer reference)."""
    if ref is not None and hasattr(ref, "cancel"):
        ref.cancel()


def rnd(a: int, b: int) -> int:
    """Random integer in ``[a, b]`` (inclusive)."""
    return _random.randint(int(a), int(b))


def pairs(t: Any):
    """Iterate ``t`` as (key, value) pairs — list-like by 1-based index, else key/value.

    Replaces Lua's ``pairs``/``ipairs`` distinction: a list yields ``(1, v1),
    (2, v2), ...``, a dict yields ``(k, v)``, and a ``Table`` yields its array
    part then its hash part.
    """
    if isinstance(t, Table):
        yield from enumerate(t.array, start=1)
        yield from t.hash.items()
    elif isinstance(t, dict):
        yield from t.items()
    else:
        yield from enumerate(t, start=1)


def ipairs(t: Any):
    """Iterate the array part of ``t`` as (1-based index, value) pairs."""
    if isinstance(t, Table):
        arr = t.array
    elif isinstance(t, dict):
        arr = []  # Lua's ipairs on a pure dict iterates nothing
    else:
        arr = t
    yield from enumerate(arr, start=1)


class _MathNamespace:
    abs = abs
    max = max
    min = min
    floor = _math.floor
    ceil = _math.ceil
    sqrt = _math.sqrt


math = _MathNamespace()


class _JsonNamespace:
    encode = staticmethod(_json.dumps)
    decode = staticmethod(_json.loads)


json = _JsonNamespace()


class _BreakSentinel:
    def __repr__(self) -> str:
        return "BREAK"


# ``return BREAK`` in a rule action stops the dispatch of subsequent rules that
# share the same trigger (ER7 semantics).
BREAK = _BreakSentinel()
