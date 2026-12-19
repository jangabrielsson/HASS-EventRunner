"""Deterministic virtual-clock tests."""

import asyncio

from hasser.clock import VirtualClock


def run(coro):
    return asyncio.run(coro)


def test_clock_starts_at_zero():
    clock = VirtualClock()
    assert clock.now() == 0.0


def test_sleep_resolves_at_virtual_time():
    clock = VirtualClock()
    seen = []

    async def main():
        async def waiter():
            await clock.sleep(5)
            seen.append(clock.now())

        task = asyncio.create_task(waiter())
        await asyncio.sleep(0)  # let waiter reach clock.sleep(5)
        await clock.advance(3)
        assert seen == []  # not yet
        await clock.advance(2)
        assert seen == [5.0]
        await task

    run(main())


def test_call_later_fires_in_deadline_order():
    clock = VirtualClock()
    order = []

    async def main():
        clock.call_later(10, lambda: order.append("b"))
        clock.call_later(5, lambda: order.append("a"))
        await clock.advance(10)
        assert order == ["a", "b"]

    run(main())


def test_call_later_cancel():
    clock = VirtualClock()
    fired = []

    async def main():
        handle = clock.call_later(5, lambda: fired.append(True))
        handle.cancel()
        await clock.advance(10)
        assert fired == []

    run(main())


def test_advance_runs_nested_timers():
    clock = VirtualClock()
    out = []

    async def main():
        def schedule():
            out.append(clock.now())
            if clock.now() < 8:
                clock.call_later(4, schedule)

        clock.call_later(4, schedule)
        await clock.advance(20)
        assert out == [4.0, 8.0]

    run(main())


def test_advance_stops_at_target():
    clock = VirtualClock()

    async def main():
        async def waiter():
            await clock.sleep(100)
            raise AssertionError("must not fire within advance(50)")

        task = asyncio.create_task(waiter())
        await asyncio.sleep(0)  # let waiter reach clock.sleep(100)
        await clock.advance(50)
        assert clock.now() == 50.0
        assert not task.done()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    run(main())
