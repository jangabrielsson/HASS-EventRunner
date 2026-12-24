"""Time abstraction: real (asyncio) and virtual (deterministic) clocks.

The runtime never sleeps against the wall clock directly; it sleeps against a
``Clock``. Tests use ``VirtualClock`` and fast-forward with ``advance()``, so
time-based rules run deterministically and instantly (the flua ``--step`` idea).
"""

from __future__ import annotations

import asyncio
import datetime as _datetime
import heapq
import re as _re
import time as _time
import zoneinfo as _zoneinfo
from abc import ABC, abstractmethod
from typing import Any, Callable


def parse_clock(text: str) -> float:
    """Parse a local date/time into a clock value.

    Accepts ``HH:MM[:SS]`` or ``YYYY-MM-DDTHH:MM[:SS]`` (space also accepted).
    Returns ``days_since_1970 * 86400 + seconds_since_local_midnight``, so
    ``now() % 86400`` is the local time-of-day. A time-only value anchors to
    today's local date.
    """
    text = text.strip()
    if "T" in text or " " in text:
        dt = _datetime.datetime.fromisoformat(text.replace(" ", "T"))
        days = (dt.date() - _datetime.date(1970, 1, 1)).days
        secs = dt.hour * 3600 + dt.minute * 60 + dt.second + dt.microsecond / 1e6
        return days * 86400.0 + secs

    parts = text.split(":")
    if len(parts) not in (2, 3):
        raise ValueError(f"invalid clock value {text!r}; use HH:MM[:SS] or YYYY-MM-DDTHH:MM[:SS]")
    try:
        hour, minute = int(parts[0]), int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
    except ValueError as exc:
        raise ValueError(f"invalid clock value {text!r}") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        raise ValueError(f"invalid clock value {text!r}")
    today = _datetime.date.today()
    days = (today - _datetime.date(1970, 1, 1)).days
    return days * 86400.0 + hour * 3600 + minute * 60 + second


def _secs_of_day(t: Any) -> float:
    """Seconds since local midnight for a ``localtime`` struct."""
    return t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec


def real_local_epoch() -> float:
    """The current real local time as ``days_since_1970 * 86400 + secs_of_day``."""
    t = _time.localtime()
    today = _datetime.date(t.tm_year, t.tm_mon, t.tm_mday)
    days = (today - _datetime.date(1970, 1, 1)).days
    return days * 86400.0 + _secs_of_day(t)


def format_now(now: float) -> str:
    """Format a clock value as ``[YY-MM-DD][HH:MM:SS]`` (local)."""
    days = int(now) // 86400
    secs = int(now) % 86400
    dt = _datetime.datetime(1970, 1, 1) + _datetime.timedelta(days=days, seconds=secs)
    return f"[{dt:%y-%m-%d}][{dt:%H:%M:%S}]"


_display_now: Callable[[], float] = real_local_epoch


def set_display_now(fn: Callable[[], float]) -> None:
    """Point log timestamps at a clock's ``now`` (the runtime calls this)."""
    global _display_now
    _display_now = fn


def display_now() -> float:
    return _display_now()


def offset_for(value: Any) -> float:
    """The offset (seconds) that shifts the real clock to the chosen ``clock``.

    ``value`` is the absolute ``[runner] clock`` value; the full date+time is
    used, so a future/past date shifts the clock by the whole difference.
    """
    return parse_clock(str(value)) - real_local_epoch()


def tz_offset_seconds(time_zone: str) -> float:
    """Seconds to add to host-local time to align with ``time_zone``.

    Correct at the current instant; a DST transition can shift the two zones'
    relationship, so this is a startup-time snapshot, not a fixed constant.
    Returns ``0.0`` for an unknown/unparseable zone.
    """
    try:
        tz = _zoneinfo.ZoneInfo(time_zone)
    except (KeyError, ValueError, _zoneinfo.ZoneInfoNotFoundError):
        return 0.0
    host = _datetime.datetime.now().astimezone()
    target = host.astimezone(tz)
    return (target.replace(tzinfo=None) - host.replace(tzinfo=None)).total_seconds()


_DURATION_UNITS = {"s": 1, "m": 60, "min": 60, "h": 3600, "hr": 3600, "d": 86400}


def parse_duration(text: str) -> float:
    """Parse a duration into seconds: ``'42'`` (hours), ``'42h'``, ``'90m'``, ``'30s'``."""
    s = str(text).strip()
    m = _re.fullmatch(r"(\d+(?:\.\d+)?)\s*([a-zA-Z]*)", s)
    if not m:
        raise ValueError(f"invalid duration {text!r}")
    value = float(m.group(1))
    unit = m.group(2).lower() or "h"
    mult = _DURATION_UNITS.get(unit)
    if mult is None:
        raise ValueError(f"unknown duration unit {unit!r}")
    return value * mult


def epoch_to_datetime(now: float) -> _datetime.datetime:
    """Local datetime for a clock value (days since 1970 × 86400 + secs of day)."""
    return _datetime.datetime(1970, 1, 1) + _datetime.timedelta(
        days=int(now) // 86400, seconds=int(now) % 86400
    )


def datetime_to_epoch(dt: _datetime.datetime) -> float:
    """Clock value (local epoch) for a naive local datetime."""
    days = (dt.date() - _datetime.date(1970, 1, 1)).days
    return days * 86400.0 + dt.hour * 3600 + dt.minute * 60 + dt.second + dt.microsecond / 1e6


class Handle:
    """A cancellable scheduled callback."""

    def __init__(self, cancel: Callable[[], None]):
        self._cancel = cancel
        self._cancelled = False

    def cancel(self) -> None:
        if not self._cancelled:
            self._cancelled = True
            self._cancel()

    @property
    def cancelled(self) -> bool:
        return self._cancelled


class Clock(ABC):
    """Clock with ``now``, ``sleep`` and one-shot ``call_later`` scheduling."""

    @abstractmethod
    def now(self) -> float:
        ...

    @abstractmethod
    async def sleep(self, seconds: float) -> None:
        ...

    @abstractmethod
    def call_later(self, delay: float, callback: Callable[[], Any]) -> Handle:
        ...


class RealClock(Clock):
    """Wall-clock time with an optional fixed offset.

    ``now()`` reports the local time-of-day (plus ``offset`` seconds) encoded as
    ``days * 86400 + seconds_since_midnight``, so ``@HH:MM`` / ``T1..T2``
    compute against a shifted local time. ``sleep``/``call_later`` still run on
    the real asyncio loop, so ``wait()`` uses real time.
    """

    def __init__(self, offset: float = 0.0):
        self.offset = float(offset)

    def now(self) -> float:
        return real_local_epoch() + self.offset

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    def call_later(self, delay: float, callback: Callable[[], Any]) -> Handle:
        loop = asyncio.get_running_loop()
        timer = loop.call_later(delay, callback)
        return Handle(timer.cancel)


class VirtualClock(Clock):
    """Deterministic clock advanced manually with ``advance()``.

    ``sleep``/``call_later`` deadlines are recorded against a virtual "now";
    nothing fires until ``advance()`` moves the clock forward. ``advance()``
    runs deadlines in order and yields to the loop between deadlines so woken
    coroutines can schedule more work.
    """

    def __init__(self, start: float = 0.0):
        self._now = float(start)
        self._seq = 0
        # Heap of (deadline, seq, entry); entry is ("future", Future) or
        # ("callback", (callback, alive_flag)).
        self._timers: list[tuple[float, int, tuple[str, Any]]] = []

    def now(self) -> float:
        return self._now

    async def sleep(self, seconds: float) -> None:
        if seconds <= 0:
            await asyncio.sleep(0)
            return
        fut = asyncio.get_running_loop().create_future()
        self._push(self._now + seconds, ("future", fut))
        await fut

    def call_later(self, delay: float, callback: Callable[[], Any]) -> Handle:
        alive = [True]

        def cancel() -> None:
            alive[0] = False

        if delay <= 0:
            def run() -> None:
                if alive[0]:
                    alive[0] = False
                    callback()

            asyncio.get_running_loop().call_soon(run)
            return Handle(cancel)

        self._push(self._now + delay, ("callback", (callback, alive)))
        return Handle(cancel)

    def _push(self, deadline: float, entry: tuple[str, Any]) -> None:
        self._seq += 1
        heapq.heappush(self._timers, (deadline, self._seq, entry))

    async def advance(self, seconds: float) -> None:
        """Move virtual time forward, running due work to quiescence."""
        target = self._now + seconds
        while True:
            due = []
            while self._timers and self._timers[0][0] <= target:
                due.append(heapq.heappop(self._timers))
            if not due:
                break
            for deadline, _seq, entry in due:
                self._now = deadline
                kind, payload = entry
                if kind == "future":
                    if not payload.done():
                        payload.set_result(None)
                else:
                    callback, alive = payload
                    if alive[0]:
                        alive[0] = False
                        callback()
            # Let woken coroutines and call_soon callbacks run; they may
            # schedule new timers, which the next loop iteration picks up.
            await asyncio.sleep(0)
        self._now = target
        await asyncio.sleep(0)

    async def run_at(self, scale: float, stop: asyncio.Event) -> None:
        """Auto-advance virtual time at ``scale`` × real time until stopped.

        A small real-time tick periodically advances the clock by
        ``elapsed * scale``, so ``@@interval`` and ``wait()`` fire quickly while
        still using the deterministic timer heap. ``scale = 1`` runs at real
        time; ``scale = 60`` runs a minute per second.
        """
        loop = asyncio.get_running_loop()
        last = loop.time()
        while not stop.is_set():
            await asyncio.sleep(0.01)
            now = loop.time()
            delta = (now - last) * scale
            last = now
            if delta > 0:
                await self.advance(delta)

    async def run_instant(self, stop: asyncio.Event) -> None:
        """Run the virtual clock as fast as possible until idle or stopped.

        Each iteration jumps straight to the next timer's deadline and fires it
        (``wait()`` and time triggers share the same heap), so a finite
        week-long schedule runs in milliseconds. Repeating timers keep the
        queue non-empty, so this keeps firing until ``stop`` is set (Ctrl-C).
        """
        while not stop.is_set():
            if not self._timers:
                # Yield a few turns so pending post -> dispatch -> wait() chains
                # can schedule timers before we declare the queue idle.
                for _ in range(4):
                    await asyncio.sleep(0)
                    if self._timers:
                        break
                if not self._timers:
                    return
            target = self._timers[0][0]
            await self.advance(target - self._now)
