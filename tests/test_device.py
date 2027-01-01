"""Device model tests: identity, type→facet, and the auto HomeTable."""

import asyncio

from eventrunner.device import device_id, entity_type, facet_for, to_identifier
from eventrunner.model import Event
from eventrunner.runtime import EventRunner
from eventrunner.table import Table


def run(coro):
    return asyncio.run(coro)


async def settle(er, seconds: float = 0.0):
    for _ in range(8):
        await asyncio.sleep(0)
    if seconds:
        await er.backend.advance(seconds)


def test_device_id():
    assert device_id("abc") == "device_id=abc"


def test_demo_house_end_to_end():
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        er.eval(er.make_hometable())  # create the room script vars

        assert er.list_devices(False) == 5
        assert er.eval("return kitchen.light:isOn") is False
        assert er.eval("return livingRoom.light:isOn") is True
        assert er.eval("return {kitchen.light, livingRoom.light}:isOn") is True
        assert er.eval("return {kitchen.motion, livingRoom.motion}:breached") is True
        assert er.eval("return livingRoom.thermostat:temp") == 21.5
        assert er.eval("return livingRoom.thermostat:bat") == 60

    run(main())


def test_device_name_not_shadowed_by_room_table():
    # A room Table (from hometable) with the same name as a device must not
    # shadow the quoted device name.
    async def main():
        er = EventRunner()
        er.backend.register_area("v", "Vardagsrum")
        er.backend.register_device("sonos_dev", name="Vardagsrum", area_id="v")
        er.backend.register_entity("media_player.vardagsrum", device_id="sonos_dev")
        er.backend.set_state("media_player.vardagsrum", "playing")
        await er.refresh_registry()
        er.eval(er.make_hometable())  # creates the 'vardagsrum' room Table

        assert er._resolve_device("vardagsrum") is not None
        assert er.eval("return 'vardagsrum':state") == "playing"

    run(main())


def test_media_player_is_primary_over_switches():
    # A Sonos device has media_player + sub-switches; the media_player is the
    # primary entity (so :stop targets media_stop, not a switch).
    async def main():
        er = EventRunner()
        er.backend.register_device("sonos", name="Vardagsrum")
        er.backend.register_entity("media_player.vardagsrum", device_id="sonos")
        er.backend.register_entity("switch.vardagsrum_status_light", device_id="sonos")
        er.backend.register_entity("switch.vardagsrum_crossfade", device_id="sonos")
        er.backend.set_state("media_player.vardagsrum", "playing")
        await er.refresh_registry()

        dev = er._resolve_device("vardagsrum")
        assert dev.primary_entity() == "media_player.vardagsrum"
        assert dev.primary_type() == "media_player"
        assert "-- media_player" in er.make_hometable()

    run(main())


def test_light_is_primary_over_generic_sensors():
    # A Shelly light exposes a light entity plus generic sensors (power, energy,
    # uptime) with no device_class; the light must be primary so :on/:off target
    # turn_on/turn_off, not the sensors.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_device("shelly", name="Shelly Vintage")
        b.register_entity("sensor.shelly_power", device_id="shelly")
        b.register_entity("sensor.shelly_energy", device_id="shelly")
        b.register_entity("sensor.shelly_uptime", device_id="shelly")
        b.register_entity("light.shelly_bulb", device_id="shelly")  # registered last
        await er.refresh_registry()

        dev = er.device("shellyVintage")
        assert dev.primary_entity() == "light.shelly_bulb"
        assert dev.primary_type() == "light"

    run(main())


def test_light_is_primary_over_scenes():
    # A scene-group device has scene + select + light entities; the light is
    # primary (a scene has turn_on but no turn_off, so verbs must not hit it).
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_device("stars", name="Stars")
        b.register_entity("scene.stars_rest", device_id="stars")
        b.register_entity("select.stars_scene", device_id="stars")
        b.register_entity("light.stars", device_id="stars")
        await er.refresh_registry()

        dev = er.device("stars")
        assert dev.primary_entity() == "light.stars"
        assert dev.primary_type() == "light"

    run(main())


def test_to_identifier():
    assert to_identifier("Outdoor sensor") == "outdoorSensor"
    assert to_identifier("Virtual Device 2") == "virtualDevice2"
    assert to_identifier("") == "_"
    assert to_identifier("Köksö") == "köksö"
    assert to_identifier("Køkken") == "køkken"
    assert to_identifier("Żarówka") == "żarówka"


def test_hometable_keeps_national_device_names():
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_device("dev1", name="Köksö")
        b.register_entity("light.kokso", device_id="dev1")
        b.set_state("light.kokso", "on")
        await er.refresh_registry()
        er.eval(er.make_hometable())
        assert er.eval("return noRoom.köksö:isOn") is True

    run(main())


def test_refresh_updates_device_names():
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_device("dev1", name="Old name")
        b.register_entity("light.kitchen", device_id="dev1")
        b.set_state("light.kitchen", "off")
        await er.refresh_registry()
        er.eval(er.make_hometable())
        assert er.eval("return noRoom.oldName:isOff") is True

        # Rename the device in HASS and re-fetch the registries.
        b.register_device("dev1", name="Köksö")
        await er.eval_async("refresh()")
        er.eval(er.make_hometable())
        assert er.eval("return noRoom.köksö:isOff") is True
        assert er.eval("return noRoom['oldName']") is None

    run(main())


def test_device_prefers_user_renamed_name():
    # HASS stores the integration name in ``name`` and a UI rename in
    # ``name_by_user``; EventRunner must use the user-renamed name.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_device("dev1", name="Default name", name_by_user="Köksö")
        b.register_entity("light.kokso", device_id="dev1")
        b.set_state("light.kokso", "on")
        await er.refresh_registry()
        er.eval(er.make_hometable())
        assert er.eval("return noRoom.köksö:isOn") is True
        assert er.eval("return noRoom['defaultName']") is None

    run(main())


def test_entity_type_and_facet():
    assert entity_type("sensor", "temperature") == "sensor_temperature"
    assert facet_for("sensor", "temperature") == "temp"
    assert facet_for("sensor", "battery") == "bat"
    assert facet_for("binary_sensor", "motion") == "breached"
    # no device_class -> domain fallback
    assert entity_type("light", None) == "light"
    assert facet_for("light", None) == "value"
    assert facet_for("binary_sensor", None) == "breached"


def test_device_table_build_and_lookup():
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("sensor.outdoor_temperature", device_id="dev1", device_class="temperature")
        b.register_entity("sensor.outdoor_battery", device_id="dev1", device_class="battery")
        b.register_entity("light.kitchen", device_id="dev2")
        b.register_device("dev1", name="Outdoor sensor")
        b.register_device("dev2", name="Kitchen light")
        await er.refresh_registry()

        sensor = er.device("outdoorSensor")
        assert sensor is not None
        assert sensor.id == "device_id=dev1"
        assert sensor.facet_entity("temp") == "sensor.outdoor_temperature"
        assert sensor.facet_entity("bat") == "sensor.outdoor_battery"

        # resolve by raw HASS name and by the literal device id
        kitchen = er.device("Kitchen light")
        assert kitchen is not None and kitchen.name == "Kitchen light"
        assert er.device("device_id=dev2") is kitchen

        assert {d.name for d in er.devices.all()} == {"Outdoor sensor", "Kitchen light"}

    run(main())


def test_device_class_and_parent():
    # deviceClass(dev) -> primary entity type; parent(entity) -> device_id (or nil).
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("light.kitchen", device_id="dev2")
        b.register_entity("sensor.outdoor_temperature", device_id="dev1", device_class="temperature")
        b.register_device("dev1", name="Outdoor sensor")
        b.register_device("dev2", name="Kitchen light")
        await er.refresh_registry()

        assert er.eval("return deviceClass('device_id=dev2')") == "light"
        assert er.eval("return deviceClass('Kitchen light')") == "light"
        assert er.eval("return deviceClass('nope')") is None

        assert er.eval("return parent('light.kitchen')") == "device_id=dev2"
        assert er.eval("return parent('sensor.orphan')") is None
        assert er.eval("return parent('device_id=dev2')") is None  # a device, not an entity

    run(main())


def test_device_class_from_state_attributes():
    # Some integrations (Hue) put device_class on the state, not the registry.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("sensor.remote_battery", device_id="dev1")  # no registry device_class
        b.register_device("dev1", name="Remote")
        b.set_state("sensor.remote_battery", "100", {"device_class": "battery"})
        await er.refresh_registry()

        remote = er.device("remote")
        assert remote is not None
        assert remote.facet_entity("bat") == "sensor.remote_battery"
        assert er.eval("return deviceClass('device_id=dev1')") == "sensor_battery"
        assert er.eval("return 'remote':bat") == 100

    run(main())


def test_device_facet_read_and_trigger():
    # sensor:temp / sensor:bat resolve to sibling entities and fire on change.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("sensor.outdoor_temperature", device_id="dev1", device_class="temperature")
        b.register_entity("sensor.outdoor_battery", device_id="dev1", device_class="battery")
        b.register_device("dev1", name="Outdoor sensor")
        b.set_state("sensor.outdoor_temperature", "21.5")
        b.set_state("sensor.outdoor_battery", "80")
        await er.refresh_registry()
        er.defvars({"sensor": "device_id=dev1"})

        # reads
        assert er.eval("return sensor:temp") == 21.5
        assert er.eval("return sensor:bat") == 80

        # trigger on the temperature entity's value crossing a threshold
        rule = er.rule("sensor:temp > 22 => return sensor:temp")
        b.set_state("sensor.outdoor_temperature", "23.0")
        for _ in range(8):
            await asyncio.sleep(0)
        assert rule.result == 23.0

        # the battery facet must not re-fire on a temperature-only change
        bat_rule = er.rule("sensor:bat < 90 => return sensor:bat")
        b.set_state("sensor.outdoor_battery", "50")
        for _ in range(8):
            await asyncio.sleep(0)
        assert bat_rule.result == 50

    run(main())


def test_device_facet_auto_name():
    # the auto-generated device name resolves without defvars.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("sensor.outdoor_temperature", device_id="dev1", device_class="temperature")
        b.register_device("dev1", name="Outdoor sensor")
        b.set_state("sensor.outdoor_temperature", "21.5")
        await er.refresh_registry()

        assert er.eval("return 'outdoorSensor':temp") == 21.5

    run(main())


def test_file_assignment_overrides_config_binding():
    # A bare assignment in the rules file is more specific than a config
    # [bindings] entry for the same name, so it must win.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("media_player.sonos", device_id="dev1")
        b.register_device("dev1", name="Vardagsrum")
        b.register_entity("media_player.demo", device_id="dev2")
        b.register_device("dev2", name="MyPlayer")
        await er.refresh_registry()
        er.defvars({"player": "MyPlayer"})       # config [bindings]
        er.eval("player = 'device_id=dev1'")      # file assignment

        # env.player resolves the file assignment over the defvars binding
        assert er.env.player == "device_id=dev1"
        assert er._target_entities(er.env.player) == ["media_player.sonos"]

    run(main())


def test_climate_device_temp_facet():
    # a climate device's temp facet reads current_temperature, not the state
    # (the climate state is the HVAC mode, e.g. "heat").
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("climate.living", device_id="dev1")
        b.register_device("dev1", name="Living thermostat")
        b.set_state("climate.living", "heat", {"current_temperature": 21.5})
        await er.refresh_registry()

        assert er.eval("return 'livingThermostat':temp") == 21.5

    run(main())


def test_device_action_and_write():
    # light:on / motion:value = true act on the device's entities.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("light.kitchen", device_id="dev1")
        b.register_entity("binary_sensor.motion", device_id="dev2")
        b.register_device("dev1", name="Kitchen light")
        b.register_device("dev2", name="Motion sensor")
        b.set_state("light.kitchen", "off")
        b.set_state("binary_sensor.motion", "off")
        await er.refresh_registry()
        er.defvars({"light": "kitchenLight", "motion": "motionSensor"})
        er.triggerVars.go = 0
        er.rule("go == 1 => light:on")
        er.rule("go == 2 => motion:value = true")

        er.triggerVars.go = 1
        await settle(er)
        assert b.get_state_sync("light.kitchen").state == "on"

        er.triggerVars.go = 2
        await settle(er)
        assert b.get_state_sync("binary_sensor.motion").state == "on"

    run(main())


def test_facetless_button_device_triggers():
    # A button entity has no facet; device:value falls back to the primary entity.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("button.doorbell", device_id="dev1")
        b.register_device("dev1", name="Doorbell")
        b.set_state("button.doorbell", "2026-01-01T00:00:00")
        await er.refresh_registry()
        er.defvars({"bell": "doorbell"})
        rule = er.rule("bell:value => return 'pressed'")

        # a press updates the button's timestamp state
        b.set_state("button.doorbell", "2026-01-01T00:00:05")
        await settle(er)
        assert rule.result == "pressed"

    run(main())


def test_script_variable_resolves_like_binding():
    # A bare ``name = '...'`` assignment makes ``name:prop`` resolve like a binding.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_entity("light.kitchen", device_id="dev1")
        b.register_device("dev1", name="Kitchen light")
        b.set_state("light.kitchen", "on")
        await er.refresh_registry()

        # entity id via a script variable
        er.eval("k = 'light.kitchen'")
        assert er.eval("return k:isOn") is True

        # device via a script variable -> centralSceneEvent trigger
        er.eval("btn = 'device_id=dev1'")
        rule = er.rule("btn:central.keyId => return btn:central.keyId")
        er.post(
            Event(
                "device",
                {"id": "device_id=dev1", "property": "centralSceneEvent", "value": Table([], {"keyId": 2})},
            )
        )
        await settle(er)
        assert rule.result == 2

    run(main())


def test_script_globals_persist():
    # Bare top-level assignments are ER7 global variables, readable later.
    async def main():
        er = EventRunner()
        er.eval("x = 5")
        assert er.eval("return x + 1") == 6

    run(main())


def test_device_references_are_strings():
    # A bare name is a variable, not an auto-resolved device name. Device
    # references are strings: device_id=…, room/name, or a quoted name.
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_area("kitchen", "Kitchen")
        b.register_device("dev1", name="Kitchen light", area_id="kitchen")
        b.register_entity("light.kitchen", device_id="dev1")
        b.register_device("dev2", name="Motion sensor")
        b.register_entity("binary_sensor.motion", device_id="dev2", device_class="motion")
        await er.refresh_registry()

        # quoted name and room/name resolve; a bare unbound name does not
        assert er._target_entities("kitchenLight") == ["light.kitchen"]
        assert er._target_entities("kitchen/kitchenLight") == ["light.kitchen"]
        assert er._target_entities("/motionSensor") == ["binary_sensor.motion"]
        assert er._target_entities(er.env.kitchenLight) == []  # unbound -> nil

        # lookupDevice returns a device_id string
        assert er.lookup_device("kitchen", "light") == "device_id=dev1"
        assert er.lookup_device("", "binary_sensor_motion") == "device_id=dev2"

    run(main())


def test_lookup_device_binds_for_actions():
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_area("kitchen", "Kitchen")
        b.register_device("dev1", name="Kitchen light", area_id="kitchen")
        b.register_entity("light.kitchen", device_id="dev1")
        await er.refresh_registry()

        calls = []
        orig = b.call_service

        async def spy(d, s, data):
            calls.append((d, s, data))
            return await orig(d, s, data)

        b.call_service = spy
        er.eval("myLight = lookupDevice('kitchen', 'light')")
        assert er.env.myLight == "device_id=dev1"
        await er.eval_async("myLight:on")
        assert calls == [("light", "turn_on", {"entity_id": "light.kitchen"})]

    run(main())
