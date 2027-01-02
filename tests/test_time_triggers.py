"""Time-trigger tests: @HH:MM daily, @@interval, and T1..T2 windows."""

import asyncio

import pytest

from eventrunner.runtime import EventRunner


def run(coro):
    return asyncio.run(coro)


def test_advance_crosses_multiple_daily_timers():
    # Regression: one advance() that crosses several deadlines must fire each
    # rule at its own time, not the last timer's time.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        backend = FakeHass(clock=VirtualClock(start=parse_clock("2027-01-04T13:00:00")))
        er = EventRunner(backend)
        await er.refresh_registry()
        er.rule("@14:00 => $first = true")
        er.rule("@15:00 => $second = true")
        await backend.advance(3 * 3600)  # 13:00 -> 16:00, crosses both
        assert er.eval("return $first") is True
        assert er.eval("return $second") is True

    run(main())


def test_advance_settles_post_chain_between_timers():
    # A timer that posts an event must settle before the next timer's rule
    # evaluates its guard.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        backend = FakeHass(clock=VirtualClock(start=parse_clock("2027-01-04T13:00:00")))
        er = EventRunner(backend)
        await er.refresh_registry()
        er.rule("#mode{value='vacation'} => $mode = 'vacation'")
        er.rule("@13:01 => post(#mode{value='vacation'})")
        er.rule("@14:00 & $mode == 'vacation' => $observed = true")
        await backend.advance(2 * 3600)  # 13:00 -> 15:00
        assert er.eval("return $mode") == "vacation"
        assert er.eval("return $observed") is True

    run(main())


def test_weekend_schedule_cutoff_after_midnight():
    # wday(...) is evaluated at the current time: the Saturday-morning cutoff
    # sees ``sat``, not ``fri``.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        backend = FakeHass(clock=VirtualClock(start=parse_clock("2027-01-08T16:59:00")))
        er = EventRunner(backend)
        await er.refresh_registry()
        er.rule("@17:00 & wday('fri') => 'light.kitchen':on")
        er.rule("@09:00 & wday('sat') => 'light.kitchen':off")
        await backend.advance(2 * 60)  # 17:01 Friday
        assert er.backend.get_state_sync("light.kitchen").state == "on"
        await backend.advance(16 * 3600)  # 09:01 Saturday
        assert er.backend.get_state_sync("light.kitchen").state == "off"

    run(main())


def test_daily_trigger():
    async def main():
        er = EventRunner()
        rule = er.rule("@07:00 => return 'morning'")
        await er.backend.advance(25200)  # 07:00
        assert rule.result == "morning"

    run(main())


def test_daily_now_offset_fires_once():
    # @now+5 fires 5s after load, then daily at that time-of-day (not every 5s).
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("07:00:00"))))
        rule = er.rule("@now+5 => return 'fired'")

        await er.backend.advance(4)
        assert rule.result is None
        await er.backend.advance(1)
        assert rule.result == "fired"

        rule.result = None
        await er.backend.advance(10)
        assert rule.result is None  # daily, not every 5 seconds

    run(main())


def test_daily_catchup_fires_passed_time_at_load():
    # %%catchup runs the rule once at load if a @ time has already passed today.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("11:00:00"))))
        rule = er.rule("@10:00 => return 'fired'", catchup=True)
        for _ in range(8):
            await asyncio.sleep(0)
        assert rule.result == "fired"

    run(main())


def test_daily_catchup_ignores_future_time():
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("09:00:00"))))
        rule = er.rule("@10:00 => return 'fired'", catchup=True)
        for _ in range(8):
            await asyncio.sleep(0)
        assert rule.result is None  # 10:00 is still ahead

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


def test_now_constant():
    # `now` is seconds since midnight (full-second resolution), read live from the clock.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("15:30:45"))))
        assert er.eval("return now") == 15 * 3600 + 30 * 60 + 45
        await er.backend.advance(65)  # 15:31:50
        assert er.eval("return now") == 15 * 3600 + 31 * 60 + 50

    run(main())


def test_midnight_constant():
    # `midnight` is the long time (epoch) of the last midnight; + now is the clock.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T07:30:45"))))
        m = er.eval("return midnight")
        assert m == int(er.backend.now()) - (int(er.backend.now()) % 86400)
        assert er.eval("return midnight + now") == m + 7 * 3600 + 30 * 60 + 45

    run(main())


def test_time_operators():
    # +/X = now + X; t/X = today at X; n/X = next X (today or tomorrow).
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T07:00:00"))))
        now = er.eval("return midnight + now")
        assert er.eval("return +/10:00") == now + 36000
        assert er.eval("return t/10:00") == er.eval("return midnight") + 36000
        # 07:00 < 10:00, so the next 10:00 is today
        assert er.eval("return n/10:00") == er.eval("return midnight") + 36000

    run(main())


def test_next_time_rolls_to_tomorrow():
    # n/10:00 after 10:00 today returns 10:00 tomorrow.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T11:00:00"))))
        assert er.eval("return n/10:00") == er.eval("return midnight") + 86400 + 36000

    run(main())


def test_time_operator_precedence():
    # n/X binds tightly: n/10:00 - 05:00 == (n/10:00) - 05:00.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T07:00:00"))))
        assert er.eval("return n/10:00 - 05:00") == er.eval("return n/10:00") - 18000

    run(main())


def test_next_solar_uses_tomorrows_value():
    # n/sunset after today's sunset returns tomorrow's actual sunset.
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T18:00:00"))))
        er.set_location(59.3293, 18.0686)
        tomorrow = er._solar_for("sunset", er._date_of(er.backend.now() + 86400))
        assert er.eval("return n/sunset") == er.eval("return midnight") + 86400 + tomorrow
        # t/sunset is today's sunset as a long time
        assert er.eval("return t/sunset") == er.eval("return midnight") + er._solar["sunset"]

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
