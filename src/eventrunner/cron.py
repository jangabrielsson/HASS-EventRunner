"""Cron-style time/date matching (port of ER7's ``dateTest``).

A spec is five space-separated fields: ``min hour day month wday``. Each field
supports ``*``, single values, ranges (``8-17``, wrapping ``10-2``), lists
(``1,3,5``), steps (``10/2``, ``10-20/3``), and names (``fri``, ``jan``). The
day field also accepts ``last`` (last day of month), ``lastw`` (first day of
the last week), and the ``lastw-last`` range (the whole last week). Weekdays
are 1=Sunday … 7=Saturday.
"""

from __future__ import annotations

import calendar
import datetime
from functools import lru_cache
from typing import Any, Callable

_WDAYS = {"sun": 1, "mon": 2, "tue": 3, "wed": 4, "thu": 5, "fri": 6, "sat": 7}
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

# field index -> (min, max, name table): min, hour, day, month, wday
_FIELDS: list[tuple[int, int, dict[str, int]]] = [
    (0, 59, {}),
    (0, 23, {}),
    (1, 31, {}),
    (1, 12, _MONTHS),
    (1, 7, _WDAYS),
]

_LAST = -1   # day field: last day of the month
_LASTW = -2  # day field: last day - 6 (first day of the last week)


def _resolve(token: str, names: dict[str, int]) -> int:
    if token == "last":
        return _LAST
    if token == "lastw":
        return _LASTW
    if token in names:
        return names[token]
    if token.lstrip("+-").isdigit():
        return int(token)
    raise ValueError(f"Bad date specifier {token!r}")


def _expand(word: str, lo: int, hi: int, names: dict[str, int]) -> list[Any]:
    """Expand one comma-free word (``3``, ``3-5``, ``10/2``, ``10-20/3``).

    In the day field, a range whose endpoint is ``last`` / ``lastw`` is kept as
    an unresolved ``(start, stop)`` pair so it can be evaluated against the
    actual month length (``lastw-last`` = the last week).
    """
    step = 1
    if "/" in word:
        word, _, step_s = word.partition("/")
        step = int(step_s)
    if "-" in word:
        start_s, _, stop_s = word.partition("-")
        start = _resolve(start_s, names)
        stop = _resolve(stop_s, names)
        if start in (_LAST, _LASTW) or stop in (_LAST, _LASTW):
            if step != 1:
                raise ValueError(f"illegal date interval {word!r}")
            for v in (start, stop):
                if v not in (_LAST, _LASTW) and not (lo <= v <= hi):
                    raise ValueError(f"illegal date interval {word!r}")
            return [(start, stop)]
    else:
        value = _resolve(word, names)
        if step > 1:
            start, stop = value, hi  # "10/2" means 10..max step 2
        else:
            return [value]
    if not (lo <= start <= hi and lo <= stop <= hi):
        raise ValueError(f"illegal date interval {word!r}")
    result: list[int] = []
    cur = start
    while cur != stop:
        result.append(cur)
        cur += 1
        if cur > hi:
            cur = lo
    result.append(stop)
    return result[::step] if step > 1 else result


@lru_cache(maxsize=None)
def _parse(spec: str) -> tuple[tuple[frozenset[int], ...], frozenset[Any]]:
    fields = spec.split()
    if len(fields) > 5:
        raise ValueError(f"date spec has more than 5 fields: {spec!r}")
    while len(fields) < 5:
        fields.append("*")

    sets: list[frozenset[int]] = []
    day_flags: set[Any] = set()
    for i, field in enumerate(fields):
        lo, hi, names = _FIELDS[i]
        if field == "*":
            field = f"{lo}-{hi}"
        values: set[int] = set()
        for word in field.split(","):
            for v in _expand(word, lo, hi, names):
                if i == 2 and (v in (_LAST, _LASTW) or isinstance(v, tuple)):
                    day_flags.add(v)
                else:
                    values.add(v)
        sets.append(frozenset(values))
    return tuple(sets), frozenset(day_flags)


def _now_dt(now: float) -> datetime.datetime:
    return datetime.datetime(1970, 1, 1) + datetime.timedelta(
        days=int(now) // 86400, seconds=int(now) % 86400
    )


def _day_value(v: Any, last: int) -> int:
    """Resolve a day token (concrete, ``last`` or ``lastw``) to a day number."""
    if v == _LAST:
        return last
    if v == _LASTW:
        return last - 6
    return v


def _day_flag_match(day_flags: frozenset[Any], day: int, last: int) -> bool:
    for flag in day_flags:
        if isinstance(flag, tuple):
            start = _day_value(flag[0], last)
            stop = _day_value(flag[1], last)
            if start <= day <= stop:
                return True
        elif flag == _LAST and day == last:
            return True
        elif flag == _LASTW and day == last - 6:
            return True
    return False


def _matches(parsed: tuple[tuple[frozenset[int], ...], frozenset[Any]], now: float) -> bool:
    sets, day_flags = parsed
    dt = _now_dt(now)
    if dt.minute not in sets[0]:
        return False
    if dt.hour not in sets[1]:
        return False
    if dt.day not in sets[2]:
        last = calendar.monthrange(dt.year, dt.month)[1]
        if not _day_flag_match(day_flags, dt.day, last):
            return False
    if dt.month not in sets[3]:
        return False
    wday = ((dt.weekday() + 1) % 7) + 1  # 1=Sunday … 7=Saturday
    return wday in sets[4]


def date_test(spec: str) -> Callable[[float], bool]:
    """Return a matcher: ``matcher(clock_now) -> bool`` for a cron spec."""
    parsed = _parse(spec)
    return lambda now: _matches(parsed, now)
