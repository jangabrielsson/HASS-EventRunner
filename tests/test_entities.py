"""Entity/property layer tests: obj:prop reads, actions, writes, and state triggers.

Ported in spirit from ER7's ``test/rules/device_triggers.lua`` and
``test/expr/devices.lua``, mapped to HASS entities via ``defvars``.
"""

import asyncio

import pytest

from hasser.runtime import EventRunner


async def settle(er: EventRunner, seconds: float = 0.0):
    """Let pending rule tasks start, then fast-forward the virtual clock.

    Enough event-loop turns for chained dispatch (a rule that ``post``s an
    event that re-fires other rules).
    """
    for _ in range(8):
        await asyncio.sleep(0)
    if seconds:
        await er.backend.advance(seconds)


def run(coro):
    return asyncio.run(coro)


def test_entity_read_trigger_round_trip():
    # sw:isOn => sw:off — turning the switch on makes the rule turn it off.
    async def main():
        er = EventRunner()
        er.backend.set_state("switch.sw", "off")
        er.defvars({"sw": "switch.sw"})
        er.rule("sw:isOn => sw:off")

        await er.backend.call_service("switch", "turn_on", {"entity_id": "switch.sw"})
        await settle(er)

        assert er.backend.get_state_sync("switch.sw").state == "off"

    run(main())


def test_entity_numeric_condition():
    # dim:value > 5 fires when the numeric state crosses 5.
    async def main():
        er = EventRunner()
        er.backend.set_state("number.dim", "10")
        er.defvars({"dim": "number.dim"})
        rule = er.rule("dim:value > 5 => return dim:value")

        er.backend.set_state("number.dim", "42")
        await settle(er)

        assert rule.result == 42

    run(main())


def test_entity_binary_sensor():
    async def main():
        er = EventRunner()
        er.backend.set_state("binary_sensor.sens", "off")
        er.defvars({"sens": "binary_sensor.sens"})
        rule = er.rule("sens:breached => return 'breached'")

        er.backend.set_state("binary_sensor.sens", "on")
        await settle(er)

        assert rule.result == "breached"

    run(main())


def test_entity_set_prop_action():
    # go == 1 => dim:value = 77 — a rule action writes an entity property.
    async def main():
        er = EventRunner()
        er.backend.set_state("number.dim", "0")
        er.defvars({"dim": "number.dim"})
        er.triggerVars.go = 0
        er.rule("go == 1 => dim:value = 77")

        er.triggerVars.go = 1
        await settle(er)

        assert er.backend.get_state_sync("number.dim").state == "77"

    run(main())


def test_entity_not_bound_does_not_fire():
    # A rule on one entity must not fire when a different entity changes.
    async def main():
        er = EventRunner()
        er.backend.set_state("switch.a", "off")
        er.backend.set_state("switch.b", "off")
        er.defvars({"a": "switch.a"})
        rule = er.rule("a:isOn => return 'a on'")

        er.backend.set_state("switch.b", "on")
        await settle(er)

        assert rule.result is None

    run(main())


def test_raw_dotted_entity_id():
    # A raw entity id (light.virtual_device_2) works without defvars.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.virtual_device_2", "off")
        rule = er.rule("light.virtual_device_2:isOn => return 'on'")

        await er.backend.call_service("light", "turn_on", {"entity_id": "light.virtual_device_2"})
        await settle(er)

        assert rule.result == "on"

    run(main())


def test_quoted_entity_id():
    # A quoted string is an explicit, unambiguous raw entity id.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.virtual_device_2", "off")
        rule = er.rule("'light.virtual_device_2':isOn => return 'on'")

        await er.backend.call_service("light", "turn_on", {"entity_id": "light.virtual_device_2"})
        await settle(er)

        assert rule.result == "on"

    run(main())


def test_quoted_entity_id_action():
    # 'light.k':on acts on the quoted entity.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.triggerVars.go = 0
        er.rule("go == 1 => 'light.k':on")

        er.triggerVars.go = 1
        await settle(er)

        assert er.backend.get_state_sync("light.k").state == "on"

    run(main())


def test_nested_binding():
    # kitchen.sensor walks a nested HomeTable; defvars wins over a raw id.
    async def main():
        er = EventRunner()
        er.backend.set_state("binary_sensor.virtual_device_1", "off")
        er.defvars({"kitchen": {"sensor": "binary_sensor.virtual_device_1"}})
        rule = er.rule("kitchen.sensor:breached => return 'breached'")

        er.backend.set_state("binary_sensor.virtual_device_1", "on")
        await settle(er)

        assert rule.result == "breached"

    run(main())


def test_set_prop_boolean_encodes_to_on():
    # sens:value = true breaches a binary sensor (state -> "on").
    async def main():
        er = EventRunner()
        er.backend.set_state("binary_sensor.sens", "off")
        er.defvars({"sens": "binary_sensor.sens"})
        er.triggerVars.go = 0
        er.rule("go == 1 => sens:value = true")

        er.triggerVars.go = 1
        await settle(er)

        assert er.backend.get_state_sync("binary_sensor.sens").state == "on"

    run(main())


def test_light_value_reports_brightness_pct():
    # A dimmable light reports :value as brightness scaled 0-255 -> 0-100.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.dim", "on", {"brightness": 255})
        er.defvars({"dim": "light.dim"})
        rule = er.rule("dim:value > 0 => return dim:value")

        er.backend.set_state("light.dim", "on", {"brightness": 128})
        await settle(er)

        assert rule.result == 50

    run(main())


def test_binary_light_value_is_boolean():
    # A light with no brightness reports :value as true/false.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.sw", "off")
        er.defvars({"l": "light.sw"})
        rule = er.rule("l:value == true => return l:value")

        await er.backend.call_service("light", "turn_on", {"entity_id": "light.sw"})
        await settle(er)

        assert rule.result is True

    run(main())


def test_light_state_is_boolean():
    # :state is the on/off boolean, independent of brightness.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"l": "light.k"})
        rule = er.rule("l:state == true => return l:state")

        await er.backend.call_service("light", "turn_on", {"entity_id": "light.k"})
        await settle(er)

        assert rule.result is True

    run(main())


def test_light_value_write_sets_brightness():
    # light:value = 40 turns a light on at 40% brightness (40/100*255 = 102).
    async def main():
        er = EventRunner()
        er.backend.set_state("light.dim", "off")
        er.defvars({"dim": "light.dim"})
        er.triggerVars.go = 0
        er.rule("go == 1 => dim:value = 40")

        er.triggerVars.go = 1
        await settle(er)

        s = er.backend.get_state_sync("light.dim")
        assert s.state == "on"
        assert s.attributes["brightness"] == 102

    run(main())


def test_light_value_write_zero_turns_off():
    # light:value = 0 turns a dimmable light off.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.dim", "on", {"brightness": 200})
        er.defvars({"dim": "light.dim"})
        er.triggerVars.go = 0
        er.rule("go == 1 => dim:value = 0")

        er.triggerVars.go = 1
        await settle(er)

        assert er.backend.get_state_sync("light.dim").state == "off"

    run(main())


def test_light_value_write_bool_turns_on_off():
    # light:value = true/false maps to turn_on/turn_off.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.sw", "off")
        er.defvars({"l": "light.sw"})
        er.triggerVars.go = 0
        er.rule("go == 1 => l:value = true")
        er.rule("go == 2 => l:value = false")

        er.triggerVars.go = 1
        await settle(er)
        assert er.backend.get_state_sync("light.sw").state == "on"

        er.triggerVars.go = 2
        await settle(er)
        assert er.backend.get_state_sync("light.sw").state == "off"

    run(main())


def test_entity_prop_fires_only_on_that_prop_change():
    # light:value must NOT fire when only a different attribute (color) changes.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.dim", "on", {"brightness": 255, "rgb_color": (255, 0, 0)})
        er.defvars({"dim": "light.dim"})
        rule = er.rule("dim:value > 0 => return dim:value")

        # Color-only change, brightness unchanged -> no fire.
        er.backend.set_state("light.dim", "on", {"brightness": 255, "rgb_color": (0, 255, 0)})
        await settle(er)
        assert rule.result is None

        # Brightness change -> value changed -> fire.
        er.backend.set_state("light.dim", "on", {"brightness": 128, "rgb_color": (0, 255, 0)})
        await settle(er)
        assert rule.result == 50  # 128/255*100

    run(main())


def test_state_prop_ignores_brightness_change():
    # light:state fires on on/off transitions, not on a brightness-only change.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"l": "light.k"})
        rule = er.rule("l:state == true => return 'on'")

        er.backend.set_state("light.k", "on", {"brightness": 100})
        await settle(er)
        assert rule.result == "on"

        # Brightness-only change while still on -> state unchanged -> no re-fire.
        rule.result = None
        er.backend.set_state("light.k", "on", {"brightness": 50})
        await settle(er)
        assert rule.result is None

    run(main())


def test_device_rule_fires_on_entity_change():
    # entity:prop and #device{...} consume the same materialized sourceTrigger.
    async def main():
        er = EventRunner()
        er.backend.register_entity("light.k", device_id="dev1")
        er.backend.register_device("dev1", name="Kitchen light")
        er.backend.set_state("light.k", "off")
        er.defvars({"l": "light.k"})
        await er.refresh_registry()

        # full form
        dev = er.rule("#device{id='device_id=dev1', property='light.k:state', value='on'} => return 'device'")
        # shortform: id by auto-name, property by facet
        dev_short = er.rule("#device{id='kitchenLight', property='value', value='on'} => return 'short'")
        native = er.rule("l:state => return 'native'")

        er.backend.set_state("light.k", "on")
        await settle(er)
        assert dev.result == "device"
        assert dev_short.result == "short"
        assert native.result == "native"

    run(main())


def test_list_property_reduce():
    # {s1,s2}:isOn is any-on; {s1,s2}:isOff is all-off.
    async def main():
        er = EventRunner()
        er.backend.set_state("sensor.sw1", "off")
        er.backend.set_state("sensor.sw2", "off")
        er.defvars({"s1": "sensor.sw1", "s2": "sensor.sw2"})

        assert er.eval("return {s1,s2}:isOn") is False
        assert er.eval("return {s1,s2}:isOff") is True

        er.backend.set_state("sensor.sw2", "on")
        assert er.eval("return {s1,s2}:isOn") is True
        assert er.eval("return {s1,s2}:isOff") is False

    run(main())


def test_list_property_triggers():
    # {s1,s2}:isOn fires when any list member changes.
    async def main():
        er = EventRunner()
        er.backend.set_state("sensor.sw1", "off")
        er.backend.set_state("sensor.sw2", "off")
        er.defvars({"s1": "sensor.sw1", "s2": "sensor.sw2"})
        rule = er.rule("{s1,s2}:isOn => return 'ok'")

        er.backend.set_state("sensor.sw2", "on")
        await settle(er)
        assert rule.result == "ok"

    run(main())


def test_list_property_maps_to_list():
    # A non-boolean property maps over the list -> a 1-based list of values.
    async def main():
        er = EventRunner()
        er.backend.set_state("sensor.sw1", "off")
        er.backend.set_state("sensor.sw2", "on")
        er.defvars({"s1": "sensor.sw1", "s2": "sensor.sw2"})

        vals = er.eval("return {s1,s2}:value")
        assert vals[1] is False
        assert vals[2] is True

    run(main())


def test_list_action():
    # {la,lb}:on acts on every member.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.a", "off")
        er.backend.set_state("light.b", "off")
        er.defvars({"la": "light.a", "lb": "light.b"})
        er.triggerVars.go = 0
        er.rule("go == 1 => {la,lb}:on")

        er.triggerVars.go = 1
        await settle(er)
        assert er.backend.get_state_sync("light.a").state == "on"
        assert er.backend.get_state_sync("light.b").state == "on"

    run(main())


def test_device_registry_association():
    # Entities on the same HASS device group together; orphans stand alone.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.bulb", "on")
        er.backend.set_state("sensor.bulb_battery", "80")
        er.backend.set_device_id("light.bulb", "dev1")
        er.backend.set_device_id("sensor.bulb_battery", "dev1")
        await er.refresh_registry()

        assert er.device_of("light.bulb") == "dev1"
        assert set(er.device_entities("light.bulb")) == {"light.bulb", "sensor.bulb_battery"}

        er.backend.set_state("sensor.orphan", "1")
        await er.refresh_registry()
        assert er.device_of("sensor.orphan") is None
        assert er.device_entities("sensor.orphan") == ["sensor.orphan"]

    run(main())
