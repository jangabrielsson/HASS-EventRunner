"""Rule groups: ``%%group``, ``enable``/``disable``, ``%%disabled``."""

import asyncio

from eventrunner.runtime import EventRunner


async def settle(er: EventRunner, seconds: float = 0.0):
    for _ in range(8):
        await asyncio.sleep(0)
    if seconds:
        await er.backend.advance(seconds)
    for _ in range(8):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


def test_group_enable_disable():
    async def main():
        er = EventRunner()
        er.defvars({"lights": "light.kitchen"})
        er.backend.set_state("light.kitchen", "off")
        rule = er.rule("lights:isOn => lights:off", group="holiday")

        er.eval("disable('holiday')")
        assert rule.disabled is True
        er.backend.set_state("light.kitchen", "on")
        await settle(er)
        assert er.backend.get_state_sync("light.kitchen").state == "on"  # didn't run

        er.eval("enable('holiday')")
        assert rule.disabled is False
        er.backend.set_state("light.kitchen", "off")
        await settle(er)
        er.backend.set_state("light.kitchen", "on")
        await settle(er)
        assert er.backend.get_state_sync("light.kitchen").state == "off"  # ran

    run(main())


def test_disable_cancels_in_flight_wait():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        rule = er.rule("go == 1 => wait(100); return 'done'")

        er.triggerVars.go = 1
        await settle(er)
        assert len(rule._tasks) == 1

        rule.disable()
        await settle(er, 200)
        assert rule.result is None

    run(main())


def test_disable_cancels_future_posts():
    async def main():
        er = EventRunner()
        caught = er.rule("#alarm => return 'fired'")
        er.triggerVars.go = 0
        poster = er.rule("go == 1 => post(#alarm{}, 10)")

        er.triggerVars.go = 1
        await settle(er)
        assert len(poster._post_timers) == 1

        poster.disable()
        await settle(er, 20)
        assert caught.result is None

    run(main())


def test_disabled_rule_starts_disabled():
    async def main():
        er = EventRunner()
        er.defvars({"motion": "binary_sensor.motion"})
        er.backend.set_state("binary_sensor.motion", "off")
        rule = er.rule("motion:breached => return 'breached'", disabled=True)

        er.backend.set_state("binary_sensor.motion", "on")
        await settle(er)
        assert rule.result is None

        rule.enable()
        er.backend.set_state("binary_sensor.motion", "off")
        await settle(er)
        er.backend.set_state("binary_sensor.motion", "on")
        await settle(er)
        assert rule.result == "breached"

    run(main())
