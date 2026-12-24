"""Deterministic virtual-clock tests."""

import asyncio

from eventrunner.clock import RealClock, VirtualClock, format_now, offset_for, parse_clock, tz_offset_seconds


def run(coro):
    return asyncio.run(coro)


def test_clock_starts_at_zero():
    clock = VirtualClock()
    assert clock.now() == 0.0


def test_parse_clock_time_only():
    assert parse_clock("07:00") % 86400 == 7 * 3600
    assert parse_clock("23:59:30") % 86400 == 23 * 3600 + 59 * 60 + 30


def test_tz_offset_seconds():
    # Unknown zones are ignored; a real zone returns the host-relative offset.
    assert tz_offset_seconds("Not/AZone") == 0.0
    # Stockholm is 1h (winter) or 2h (summer) ahead of UTC.
    delta = tz_offset_seconds("Europe/Stockholm") - tz_offset_seconds("UTC")
    assert delta in (3600.0, 7200.0)


def test_parse_clock_date_time():
    value = parse_clock("2026-12-20T07:00:00")
    assert value % 86400 == 7 * 3600
    assert value > 86400  # a real date puts us past virtual day 0


def test_parse_clock_invalid():
    import pytest

    with pytest.raises(ValueError):
        parse_clock("25:00")
    with pytest.raises(ValueError):
        parse_clock("not-a-time")


def test_format_now():
    assert format_now(25200) == "[70-01-01][07:00:00]"
    assert format_now(86400 + 3661) == "[70-01-02][01:01:01]"


def test_offset_for():
    # offset_for translates an absolute time-of-day into a shift from now.
    import time as _time

    now = _time.localtime()
    secs = now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec
    desired = int((secs + 3600) % 86400)
    h, rem = divmod(desired, 3600)
    m, s = divmod(rem, 60)
    offset = offset_for(f"{h:02d}:{m:02d}:{s:02d}")
    assert abs((offset - 3600) % 86400) < 2  # tolerate a second boundary


def test_real_clock_offset_shifts_time_of_day():
    # RealClock.now() % 86400 is the (offset) local time-of-day.
    a = RealClock(0.0).now() % 86400
    b = RealClock(3600.0).now() % 86400
    diff = (b - a) % 86400
    assert abs(diff - 3600) < 2  # tolerate a second boundary between calls


def test_log_timestamp_follows_clock(caplog):
    # log() timestamps come from the runtime's clock, not the wall clock.
    import logging

    from eventrunner.hass.fake import FakeHass
    from eventrunner.runtime import EventRunner

    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner(
            backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T07:00:00")))
        )
        er.eval("log('heartbeat')")

    run(main())
    assert "[27-12-20][07:00:00]" in caplog.text


def test_hhmm_hhmmss_follow_clock():
    # HHMM()/HHMMSS() read the runtime's clock, not the wall clock.
    from eventrunner.hass.fake import FakeHass
    from eventrunner.runtime import EventRunner

    async def main():
        er = EventRunner(
            backend=FakeHass(clock=VirtualClock(start=parse_clock("07:30:45")))
        )
        assert er.eval("return HHMM()") == "07:30"
        assert er.eval("return HHMMSS()") == "07:30:45"

    run(main())


def test_hhmm_hhmmss_time_argument():
    # HHMM/HHMMSS accept a short time (seconds since midnight) or a long time
    # (epoch, whose day part is used).
    from eventrunner.hass.fake import FakeHass
    from eventrunner.runtime import EventRunner

    async def main():
        er = EventRunner(
            backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T00:00:00")))
        )
        assert er.eval("return HHMM(36000)") == "10:00"
        assert er.eval("return HHMMSS(3723)") == "01:02:03"
        assert er.eval("return HHMM(midnight + 36000)") == "10:00"
        assert er.eval("return HHMMSS(midnight + 36000 + 45)") == "10:00:45"

    run(main())


def test_parse_duration():
    from eventrunner.clock import parse_duration

    assert parse_duration("42") == 42 * 3600      # bare = hours
    assert parse_duration("42h") == 42 * 3600
    assert parse_duration("90m") == 90 * 60
    assert parse_duration("30s") == 30
    assert parse_duration("2d") == 2 * 86400


def test_timeparts_strftime_mktime():
    from eventrunner.hass.fake import FakeHass
    from eventrunner.runtime import EventRunner

    async def main():
        er = EventRunner(
            backend=FakeHass(clock=VirtualClock(start=parse_clock("2026-12-21T09:14:32")))
        )
        # Monday 2026-12-21: wday 2 (1=Sun), yday 355.
        assert er.eval("return timeparts().year") == 2026
        assert er.eval("return timeparts().month") == 12
        assert er.eval("return timeparts().day") == 21
        assert er.eval("return timeparts().wday") == 2
        assert er.eval("return timeparts().yday") == 355
        assert er.eval("return strftime('%Y-%m-%d')") == "2026-12-21"
        assert er.eval("return strftime('%A %H:%M')") == "Monday 09:14"
        # mktime builds a long time; strftime(..., t) formats it; round-trip.
        xmas = er.eval("return mktime({year=2027, month=12, day=25, hour=8, min=0})")
        assert er.eval(f"return strftime('%Y-%m-%d %H:%M', {int(xmas)})") == "2027-12-25 08:00"
        assert er.eval("return mktime(timeparts()) == midnight + now") is True

    run(main())


def test_run_at_advances_and_resolves_wait():
    # run_at auto-advances the virtual clock, so sleep()/wait() resolve in
    # scaled real time rather than needing a manual advance().
    clock = VirtualClock()
    stop = asyncio.Event()

    async def main():
        task = asyncio.create_task(clock.run_at(50.0, stop))
        start = clock.now()
        await clock.sleep(10)  # 10 virtual sec -> ~0.2 real sec at 50x
        assert clock.now() - start >= 10
        stop.set()
        await task

    run(main())


def test_run_instant_drains_finite_schedule():
    # run_instant jumps straight to each timer deadline; a finite wait() drains.
    from eventrunner.hass.fake import FakeHass
    from eventrunner.runtime import EventRunner

    async def main():
        clock = VirtualClock(start=parse_clock("07:00:00"))
        er = EventRunner(backend=FakeHass(clock=clock))
        er.localVars.n = 0
        er.triggerVars.go = 0
        er.rule("go == 1 => wait(3600); $n = $n + 1")
        er.triggerVars.go = 1

        await clock.run_instant(asyncio.Event())
        assert er.localVars.n == 1
        assert int(clock.now()) % 86400 == 8 * 3600  # advanced past the wait

    run(main())


def test_run_instant_stops_on_event():
    # Repeating timers never drain, so run_instant runs until stop is set.
    from eventrunner.hass.fake import FakeHass
    from eventrunner.runtime import EventRunner

    async def main():
        clock = VirtualClock(start=parse_clock("07:00:00"))
        er = EventRunner(backend=FakeHass(clock=clock))
        er.localVars.ticks = 0
        er.rule("@@00:00:05 => $ticks = $ticks + 1")

        stop = asyncio.Event()
        task = asyncio.create_task(clock.run_instant(stop))
        await asyncio.sleep(0.05)
        stop.set()
        await task
        assert er.localVars.ticks > 0

    run(main())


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
