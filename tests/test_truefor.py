"""``trueFor(duration, expr)``: the continuously-true gate."""

import asyncio

import pytest

from eventrunner.runtime import EventRunner


async def settle(er: EventRunner, seconds: float = 0.0):
    """Let pending rule tasks run, then fast-forward the virtual clock."""
    for _ in range(8):
        await asyncio.sleep(0)
    if seconds:
        await er.backend.advance(seconds)
    for _ in range(8):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


def test_truefor_fires_after_duration():
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"light": "light.k"})
        rule = er.rule("trueFor(00:05, light:isOn) => return 'on5'")

        er.backend.set_state("light.k", "on")
        await settle(er)
        assert rule.result is None

        await settle(er, 299)
        assert rule.result is None

        await settle(er, 1)  # 300s total
        assert rule.result == "on5"

    run(main())


def test_truefor_cancelled_when_condition_drops():
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"light": "light.k"})
        rule = er.rule("trueFor(00:05, light:isOn) => return 'on5'")

        er.backend.set_state("light.k", "on")
        await settle(er)
        await settle(er, 100)
        er.backend.set_state("light.k", "off")
        await settle(er)

        await settle(er, 300)  # past where the window would have fired
        assert rule.result is None

    run(main())


def test_truefor_fires_once_per_true_period():
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"light": "light.k"})
        rule = er.rule("trueFor(00:05, light:isOn) => return 'on5'")

        er.backend.set_state("light.k", "on")
        await settle(er)
        await settle(er, 300)
        assert rule.result == "on5"

        rule.result = None
        await settle(er, 600)  # still on, no state change -> no re-fire
        assert rule.result is None

        # A new on period re-arms the gate.
        er.backend.set_state("light.k", "off")
        await settle(er)
        er.backend.set_state("light.k", "on")
        await settle(er)
        await settle(er, 300)
        assert rule.result == "on5"

    run(main())


def test_truefor_combined_with_pure_guard():
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"light": "light.k"})
        rule = er.rule("trueFor(00:05, light:isOn) & (2 > 1) => return 'on5'")

        er.backend.set_state("light.k", "on")
        await settle(er, 300)
        assert rule.result == "on5"

    run(main())


def test_truefor_trigger_variable():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        rule = er.rule("trueFor(00:02, go) => return 'g2'")

        er.triggerVars.go = 1
        await settle(er)
        assert rule.result is None

        await settle(er, 120)
        assert rule.result == "g2"

    run(main())


def test_truefor_state_via_trigger_var_events():
    # On/off events keep the state in a triggerVar (non-persistent), so
    # trueFor can test "on for 5 min" even though the device is stateless.
    async def main():
        er = EventRunner()
        er.eval("triggerVar pump")
        er.eval("pump = false")
        rule = er.rule("trueFor(00:05, pump) => return 'pump5'")
        er.rule("#pump_on  => pump = true")
        er.rule("#pump_off => pump = false")

        er.backend.fire_event("pump_on", {})
        await settle(er)
        assert rule.result is None

        await settle(er, 300)
        assert rule.result == "pump5"

    run(main())


def test_truefor_requires_two_arguments():
    async def main():
        er = EventRunner()
        with pytest.raises(NotImplementedError):
            er.rule("trueFor(00:05) => return 1")

    run(main())


def test_truefor_again_retriggers_n_times():
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"light": "light.k"})
        er.eval("n = 0")
        er.rule("trueFor(10, light:isOn) => n = n + 10*again(5)")

        er.backend.set_state("light.k", "on")
        await settle(er)  # arm the gate
        assert er.env.n == 0

        # again(5) returns 1..5, so n accumulates 10, 30, 60, 100, 150.
        for expected in (10, 30, 60, 100, 150):
            await settle(er, 10)
            assert er.env.n == expected

        # count reached 5 — no further re-arm.
        await settle(er, 10)
        assert er.env.n == 150

    run(main())
