"""Time-trigger tests: @HH:MM daily, @@interval, and T1..T2 windows."""

import asyncio

import pytest

from eventrunner.runtime import EventRunner


def run(coro):
    return asyncio.run(coro)


def test_daily_trigger():
    async def main():
        er = EventRunner()
        rule = er.rule("@07:00 => return 'morning'")
        await er.backend.advance(25200)  # 07:00
        assert rule.result == "morning"

    run(main())


def test_daily_trigger_with_clock_start():
    # Starting the virtual clock at 06:59 makes @07:00 fire after 60s.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("06:59"))))
        rule = er.rule("@07:00 => return 'morning'")
        await er.backend.advance(60)
        assert rule.result == "morning"

    run(main())


def test_daily_does_not_fire_before_time():
    async def main():
        er = EventRunner()
        rule = er.rule("@07:00 => return 'morning'")
        await er.backend.advance(25199)
        assert rule.result is None

    run(main())


def test_sunset_trigger():
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2024-06-21T12:00:00"))))
        er.set_location(59.33, 18.07)
        rule = er.rule("@sunset => return 'sunset'")
        now_secs = int(er.backend.now()) % 86400
        await er.backend.advance(er._solar["sunset"] - now_secs + 5)
        assert rule.result == "sunset"

    run(main())


def test_sunset_offset_trigger():
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2024-06-21T12:00:00"))))
        er.set_location(59.33, 18.07)
        rule = er.rule("@sunset+00:10 => return 'sunset+10'")
        target = er._solar["sunset"] + 600
        now_secs = int(er.backend.now()) % 86400
        await er.backend.advance(target - now_secs + 5)
        assert rule.result == "sunset+10"

    run(main())


def test_solar_constants_as_values():
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2024-06-21T12:00:00"))))
        er.set_location(59.33, 18.07)
        assert er.eval("return sunset") == er._solar["sunset"]
        assert er.eval("return sunrise") == er._solar["sunrise"]

    run(main())


def test_sunset_with_guard():
    # @sunset & wday('mon') -> the & stays outside the trigger; guard gates the body.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2024-06-24T12:00:00"))))  # Monday
        er.set_location(59.33, 18.07)
        rule = er.rule("@sunset & wday('mon') => return 'monday sunset'")
        now_secs = int(er.backend.now()) % 86400
        await er.backend.advance(er._solar["sunset"] - now_secs + 5)
        assert rule.result == "monday sunset"

    run(main())


def test_interval_trigger():
    async def main():
        er = EventRunner()
        results = []
        rule = er.rule("@@2s => return 'tick'")
        rule.on_done = results.append
        await er.backend.advance(10)  # fires at 2,4,6,8,10
        assert results == ["tick"] * 5

    run(main())


def test_between_window_guard():
    # 22:00..06:00 & x == 1 fires when x changes during the night window.
    async def main():
        er = EventRunner()
        er.triggerVars.x = 0
        rule = er.rule("22:00..06:00 & x == 1 => return 'night'")
        await er.backend.advance(82800)  # 23:00
        er.triggerVars.x = 1
        for _ in range(3):
            await asyncio.sleep(0)
        assert rule.result == "night"

    run(main())


def test_between_window_day_guard_false():
    # Same rule must NOT fire when x changes during the day.
    async def main():
        er = EventRunner()
        er.triggerVars.x = 0
        rule = er.rule("22:00..06:00 & x == 1 => return 'night'")
        await er.backend.advance(43200)  # 12:00 (daytime)
        er.triggerVars.x = 1
        for _ in range(3):
            await asyncio.sleep(0)
        assert rule.result is None

    run(main())


def test_between_window_negated_guard_fires_on_leave():
    # Leaving the window is a trigger too, so `x & !(window)` fires just after stop.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("21:59:59"))))
        er.eval("motion = 'binary_sensor.m'")
        er.backend.set_state("binary_sensor.m", "on")
        rule = er.rule("motion:breached & !(22:00..23:00) => return 'out'")
        await er.backend.advance(3602)  # 23:00:01 — just after the window
        for _ in range(3):
            await asyncio.sleep(0)
        assert rule.result == "out"

    run(main())
