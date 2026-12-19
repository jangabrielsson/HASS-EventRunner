"""Time abstraction: real (asyncio) and virtual (deterministic) clocks.

The runtime never sleeps against the wall clock directly; it sleeps against a
``Clock``. Tests use ``VirtualClock`` and fast-forward with ``advance()``, so
time-based rules run deterministically and instantly (the flua ``--step`` idea).
"""

from __future__ import annotations

import asyncio
import heapq
import time as _time
from abc import ABC, abstractmethod
from typing import Any, Callable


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
    """Monotonic clock driven by the running asyncio loop."""

    def now(self) -> float:
        return _time.monotonic()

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
