"""Built-in functions and helpers available to compiled EventScript.

The code generator emits calls to these by bare name (``concat``, ``coalesce``,
``table``, ``size``, ``log``, ``math.floor``, ``json.encode``, …), and the
evaluator injects them into the compiled function's namespace.
"""

from __future__ import annotations

import json as _json
import logging
import math as _math
import random as _random
import time as _time
from typing import Any

from .table import Table

logger = logging.getLogger("hasser")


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


class _Log:
    """Callable ``log`` object: ``log(...)`` plain, ``log.<color>(...)`` colored."""

    def __call__(self, format_str: str, *args: Any) -> str:
        return self._emit(None, format_str, *args)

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
    """``[YY-MM-DD][HH:MM:SS]`` local time prefix for log lines."""
    now = _time.localtime()
    return f"[{_time.strftime('%y-%m-%d', now)}][{_time.strftime('%H:%M:%S', now)}]"


def fmt(format_str: str, *args: Any) -> str:
    """Format (C-style ``%``) a string without logging it."""
    return format_str % args if args else format_str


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
