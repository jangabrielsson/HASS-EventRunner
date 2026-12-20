"""``@er.when`` decorator + ``er.entity`` handle tests."""

import asyncio

from eventrunner.runtime import EventRunner


async def drain(n: int = 5):
    for _ in range(n):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


def test_decorator_entity_rule():
    async def main():
        er = EventRunner()
        er.defvars({"motion": "binary_sensor.motion"})
        er.backend.set_state("binary_sensor.motion", "off")
        er.backend.set_state("light.kitchen", "off")
        light = er.entity("light.kitchen")

        @er.when("motion:breached")
        async def motion_light(env):
            await light.on()

        er.backend.set_state("binary_sensor.motion", "on")
        await drain()
        assert er.backend.get_state_sync("light.kitchen").state == "on"

    run(main())


def test_decorator_trigger_var_and_event_param():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        seen = {}

        @er.when("go == 1")
        async def act(env, event):
            seen["event_type"] = event.event_type

        er.triggerVars.go = 1
        await drain()
        assert seen["event_type"] == "__trigger_var__"

    run(main())


def test_decorator_handle_disable():
    async def main():
        er = EventRunner()
        er.defvars({"motion": "binary_sensor.motion"})
        er.backend.set_state("binary_sensor.motion", "off")
        er.backend.set_state("light.kitchen", "off")
        light = er.entity("light.kitchen")

        @er.when("motion:breached")
        async def r(env):
            await light.on()

        r.disable()
        er.backend.set_state("binary_sensor.motion", "on")
        await drain()
        assert er.backend.get_state_sync("light.kitchen").state == "off"

    run(main())


def test_entity_property_read():
    async def main():
        er = EventRunner()
        er.backend.set_state("light.kitchen", "off")
        light = er.entity("light.kitchen")
        er.triggerVars.go = 0
        seen = {}

        @er.when("go == 1")
        async def act(env):
            seen["is_on"] = light.is_on

        er.triggerVars.go = 1
        await drain()
        assert seen["is_on"] is False

    run(main())
