"""``listdevices()`` — log the available devices (and optionally entities)."""

import asyncio
import logging

from eventrunner.runtime import EventRunner


def run(coro):
    return asyncio.run(coro)


def _messages(caplog):
    return [r.getMessage() for r in caplog.records]


def test_listdevices_logs_summary(caplog):
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.backend.register_area("area_1", "Living room")
        er.backend.register_device("dev1", name="Kitchen light", area_id="area_1")
        er.backend.register_device("dev2", name="Motion sensor")
        er.backend.register_entity("light.kitchen", device_id="dev1")
        er.backend.register_entity("binary_sensor.motion", device_id="dev2", device_class="motion")
        await er.refresh_registry()

        assert er.eval("return listdevices()") == 2

    run(main())

    messages = _messages(caplog)
    assert any("Kitchen light  device_id=dev1  Living room" in m for m in messages)
    assert any("Motion sensor  device_id=dev2  -" in m for m in messages)


def test_listdevices_with_entities(caplog):
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.backend.register_device("dev1", name="Kitchen light")
        er.backend.register_entity("light.kitchen", device_id="dev1")
        er.backend.register_entity("sensor.kitchen_battery", device_id="dev1", device_class="battery")
        await er.refresh_registry()

        er.eval("listdevices(true)")

    run(main())

    messages = _messages(caplog)
    assert any("light.kitchen  light [value]" in m for m in messages)
    assert any("sensor.kitchen_battery  sensor_battery [bat]" in m for m in messages)


def test_listdevices_requires_refresh():
    async def main():
        er = EventRunner()
        # No registry refresh -> the device table is empty.
        assert er.eval("return listdevices()") == 0

    run(main())


def test_hometable_groups_by_room(caplog):
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.backend.register_area("area_1", "Living room")
        er.backend.register_device("dev1", name="Kitchen light", area_id="area_1")
        er.backend.register_device("dev2", name="Motion sensor")
        er.backend.register_entity("light.kitchen", device_id="dev1")
        er.backend.register_entity("binary_sensor.motion", device_id="dev2", device_class="motion")
        await er.refresh_registry()

        text = er.eval("return hometable()")
        assert "livingRoom = {" in text
        assert "noRoom = {" in text
        assert "  kitchenLight = 'device_id=dev1',  -- light" in text
        assert "  motionSensor = 'device_id=dev2',  -- binary_sensor_motion" in text

    run(main())


def test_hometable_enables_dotted_path():
    async def main():
        er = EventRunner()
        er.backend.register_area("area_1", "Living room")
        er.backend.register_device("dev1", name="Kitchen light", area_id="area_1")
        er.backend.register_entity("light.kitchen", device_id="dev1")
        er.backend.set_state("light.kitchen", "off")
        await er.refresh_registry()

        text = er.eval("return hometable()")
        er.eval(text)  # create the room script vars

        assert er.eval("return livingRoom.kitchenLight:isOn") is False
        assert er.eval("return livingRoom.kitchenLight") == "device_id=dev1"

    run(main())


def test_hass_info():
    async def main():
        er = EventRunner()
        await er.refresh_registry()
        assert er.eval("return hassVersion()") == "2026.12.2"
        assert er.eval("return hassInfo().name") == "Home"
        assert er.eval("return hassInfo().timezone") == "Europe/Stockholm"
        assert er.eval("return hassInfo().latitude") == 59.33

    run(main())
