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


def test_device_entities():
    async def main():
        er = EventRunner()
        er.backend.register_device("dev1", name="Thermostat")
        er.backend.register_entity("climate.living", device_id="dev1")
        er.backend.register_entity("sensor.thermostat_battery", device_id="dev1", device_class="battery")
        await er.refresh_registry()

        # by auto-name and by device_id
        assert er.eval("return deviceEntities('thermostat')").array == [
            "climate.living",
            "sensor.thermostat_battery",
        ]
        assert er.eval("return deviceEntities('device_id=dev1')").array == [
            "climate.living",
            "sensor.thermostat_battery",
        ]
        assert er.eval("return size(deviceEntities('missing'))") == 0

    run(main())


def test_entity_info():
    async def main():
        er = EventRunner()
        er.backend.register_device("dev1", name="Thermostat")
        er.backend.register_entity("climate.living", device_id="dev1")
        er.backend.set_state("climate.living", "heat", {"current_temperature": 21.5})
        await er.refresh_registry()

        info = er.eval("return entityInfo('climate.living')")
        assert info.id == "climate.living"
        assert info.domain == "climate"
        assert info.type == "climate"
        assert info.device == "device_id=dev1"
        assert info.state == "heat"
        assert info.attributes.current_temperature == 21.5
        assert "on" in info.actions.array and "off" in info.actions.array

        # non-entity input yields nil
        assert er.eval("return entityInfo('device_id=dev1')") is None

    run(main())


def test_get_devices():
    async def main():
        er = EventRunner()
        er.backend.register_area("area_1", "Living room")
        er.backend.register_device("dev1", name="Kitchen light", area_id="area_1")
        er.backend.register_entity("light.kitchen", device_id="dev1")
        er.backend.register_device("dev2", name="Motion sensor")
        er.backend.register_entity("binary_sensor.motion", device_id="dev2", device_class="motion")
        await er.refresh_registry()

        devs = er.eval("return getDevices()")
        assert len(devs.array) == 2
        first = devs[1]  # 1-based
        assert first.name == "Kitchen light"
        assert first.id == "device_id=dev1"
        assert first.room == "Living room"
        assert first.type == "light"
        assert first.entities.array == ["light.kitchen"]

    run(main())


def test_er_namespace_and_renamed_functions():
    async def main():
        er = EventRunner()
        er.backend.register_device("dev1", name="Thermostat")
        er.backend.register_entity("climate.living", device_id="dev1")
        er.backend.register_entity("sensor.thermostat_battery", device_id="dev1", device_class="battery")
        await er.refresh_registry()

        # renamed flat functions
        assert len(er.eval("return devices()").array) == 1
        assert er.eval("return entities('device_id=dev1')").array == [
            "climate.living", "sensor.thermostat_battery"
        ]
        assert er.eval("return hasFacet('device_id=dev1', 'bat')") is True
        assert er.eval("return hasFacet('device_id=dev1', 'temp')") is True
        assert er.eval("return hasFacet('device_id=dev1', 'breached')") is False

        # ER namespace
        assert isinstance(er.eval("return ER.version"), str)
        assert er.eval("return ER.hass.name") == "Home"
        assert len(er.eval("return ER.devices()").array) == 1
        assert er.eval("return ER.type('device_id=dev1')") == "climate"
        assert er.eval("return ER.entities('device_id=dev1')").array == [
            "climate.living", "sensor.thermostat_battery"
        ]
        assert er.eval("return ER.entityInfo('climate.living').domain") == "climate"
        assert er.eval("return ER.parent('climate.living')") == "device_id=dev1"
        assert er.eval("return ER.hasFacet('device_id=dev1', 'bat')") is True

    run(main())


def test_device_facets():
    async def main():
        er = EventRunner()
        er.backend.register_device("dev1", name="Thermostat")
        er.backend.register_entity("climate.living", device_id="dev1")
        er.backend.register_entity("sensor.thermostat_battery", device_id="dev1", device_class="battery")
        await er.refresh_registry()

        assert er.eval("return facets('device_id=dev1')").array == ["bat", "temp"]
        assert er.eval("return ER.facets('device_id=dev1')").array == ["bat", "temp"]
        dev = er.eval("return ER.devices()")[1]
        assert dev.facets.array == ["bat", "temp"]

    run(main())


def test_device_actions_and_props():
    async def main():
        er = EventRunner()
        er.backend.register_device("dev1", name="Light")
        er.backend.register_entity("light.kitchen", device_id="dev1")
        er.backend.register_device("dev2", name="Motion")
        er.backend.register_entity("binary_sensor.motion", device_id="dev2", device_class="motion")
        await er.refresh_registry()

        # a light has the on/off/toggle verbs and isOn/isOff props
        assert set(er.eval("return actions('device_id=dev1')").array) == {"on", "off", "toggle", "start", "kill"}
        assert "isOn" in er.eval("return props('device_id=dev1')").array
        assert "isOff" in er.eval("return props('device_id=dev1')").array
        # a motion sensor has no verbs but has the breached prop
        assert er.eval("return actions('device_id=dev2')").array == []
        assert "breached" in er.eval("return props('device_id=dev2')").array

    run(main())
