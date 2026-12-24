"""Entity/property layer tests: obj:prop reads, actions, writes, and state triggers.

Ported in spirit from ER7's ``test/rules/device_triggers.lua`` and
``test/expr/devices.lua``, mapped to HASS entities via ``defvars``.
"""

import asyncio

import pytest

from eventrunner.runtime import EventRunner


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


def test_media_player_action_mapping():
    # player:play/:stop map to HASS media_player.media_play / media_stop
    # (media_player services are prefixed ``media_``).
    async def main():
        er = EventRunner()
        er.backend.set_state("media_player.p", "idle")
        er.defvars({"player": "media_player.p"})
        er.triggerVars.go = 0
        calls: list[tuple[str, dict]] = []
        er.backend.register_service("media_player", "media_play", lambda d: calls.append(("media_play", d)))
        er.backend.register_service("media_player", "media_stop", lambda d: calls.append(("media_stop", d)))

        er.rule("go == 1 => player:play")
        er.rule("go == 2 => player:stop")

        er.triggerVars.go = 1
        await settle(er)
        assert calls == [("media_play", {"entity_id": "media_player.p"})]

        calls.clear()
        er.triggerVars.go = 2
        await settle(er)
        assert calls == [("media_stop", {"entity_id": "media_player.p"})]

    run(main())


def test_domain_aware_positional_actions():
    # open/close/stop resolve per domain, not to a single global service.
    async def main():
        er = EventRunner()
        er.backend.set_state("cover.sh", "closed")
        er.backend.set_state("lock.door", "locked")
        er.backend.set_state("valve.water", "closed")
        er.defvars({"shade": "cover.sh", "door": "lock.door", "water": "valve.water"})
        er.triggerVars.go = 0
        calls: list[tuple[str, str]] = []
        er.backend.register_service("cover", "stop_cover", lambda d: calls.append(("cover", "stop_cover")))
        er.backend.register_service("lock", "unlock", lambda d: calls.append(("lock", "unlock")))
        er.backend.register_service("valve", "open_valve", lambda d: calls.append(("valve", "open_valve")))

        er.rule("go == 1 => shade:stop")
        er.rule("go == 2 => door:open")
        er.rule("go == 3 => water:open")

        er.triggerVars.go = 1
        await settle(er)
        assert calls == [("cover", "stop_cover")]

        calls.clear()
        er.triggerVars.go = 2
        await settle(er)
        assert calls == [("lock", "unlock")]

        calls.clear()
        er.triggerVars.go = 3
        await settle(er)
        assert calls == [("valve", "open_valve")]

    run(main())


def test_cover_position_read():
    # cover:position reads the current_position attribute (not "position").
    async def main():
        er = EventRunner()
        er.backend.set_state("cover.blind", "open", {"current_position": 40})
        er.defvars({"blind": "cover.blind"})
        assert er.eval("return blind:position") == 40

    run(main())


def test_cover_position_write():
    # cover:position = 40 calls cover.set_cover_position.
    async def main():
        er = EventRunner()
        er.backend.set_state("cover.blind", "open")
        er.defvars({"blind": "cover.blind"})
        er.triggerVars.go = 0
        calls: list[dict] = []
        er.backend.register_service("cover", "set_cover_position", lambda d: calls.append(d))
        er.rule("go == 1 => blind:position = 40")

        er.triggerVars.go = 1
        await settle(er)
        assert calls == [{"entity_id": "cover.blind", "position": 40}]

    run(main())


def test_climate_temp_read_and_write():
    # climate:temp reads current_temperature; climate:temp = 22 sets it.
    async def main():
        er = EventRunner()
        er.backend.set_state("climate.living", "heat", {"current_temperature": 21.5})
        er.defvars({"thermo": "climate.living"})
        assert er.eval("return thermo:temp") == 21.5

        er.triggerVars.go = 0
        calls: list[dict] = []
        er.backend.register_service("climate", "set_temperature", lambda d: calls.append(d))
        er.rule("go == 1 => thermo:temp = 22")

        er.triggerVars.go = 1
        await settle(er)
        assert calls == [{"entity_id": "climate.living", "temperature": 22}]

    run(main())


def test_light_color_read():
    # light:color reads rgb_color (HASS uses rgb_color, not "color").
    async def main():
        er = EventRunner()
        er.backend.set_state("light.dim", "on", {"rgb_color": [255, 0, 0]})
        er.defvars({"dim": "light.dim"})
        assert er.eval("return dim:color") == [255, 0, 0]

    run(main())


def test_value_aliases_real_prop():
    # :value is the ER7 "main value": brightness (dimmable light), position
    # (cover). The real prop names read the same thing.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.dim", "on", {"brightness": 128})
        er.backend.set_state("cover.blind", "open", {"current_position": 40})
        er.defvars({"dim": "light.dim", "blind": "cover.blind"})

        assert er.eval("return dim:value") == 50
        assert er.eval("return dim:brightness") == 50
        assert er.eval("return blind:value") == 40
        assert er.eval("return blind:position") == 40

    run(main())


def test_media_player_volume():
    # player:volume is 0-100 (scaled from volume_level 0-1); writing it calls
    # media_player.volume_set with a 0-1 fraction.
    async def main():
        er = EventRunner()
        er.backend.set_state("media_player.p", "playing", {"volume_level": 0.4})
        er.defvars({"player": "media_player.p"})
        assert er.eval("return player:volume") == 40

        er.triggerVars.go = 0
        calls: list[dict] = []
        er.backend.register_service("media_player", "volume_set", lambda d: calls.append(d))
        er.rule("go == 1 => player:volume = 70")

        er.triggerVars.go = 1
        await settle(er)
        assert calls == [{"entity_id": "media_player.p", "volume_level": 0.7}]

    run(main())


def test_media_player_volume_trigger():
    # player:volume > 50 fires when the volume_level attribute crosses 50%.
    async def main():
        er = EventRunner()
        er.backend.set_state("media_player.p", "playing", {"volume_level": 0.2})
        er.defvars({"player": "media_player.p"})
        rule = er.rule("player:volume > 50 => return player:volume")

        er.backend.set_state("media_player.p", "playing", {"volume_level": 0.6})
        await settle(er)
        assert rule.result == 60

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


def test_nested_script_var_binding():
    # A bare assignment holding a nested table resolves dotted paths too.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.myLight", "off")
        er.eval("kitchen = {light = 'light.myLight'}")
        rule = er.rule("kitchen.light:isOn => return 'on'")

        er.backend.set_state("light.myLight", "on")
        await settle(er)

        assert rule.result == "on"

    run(main())


def test_list_of_script_vars():
    # {s1,s2}:isOn maps over each script-var element (any-on for :isOn).
    async def main():
        er = EventRunner()
        er.backend.set_state("mySensor1", "off")
        er.backend.set_state("mySensor2", "off")
        er.eval("s1 = 'mySensor1'")
        er.eval("s2 = 'mySensor2'")
        rule = er.rule("{s1,s2}:isOn => return 'on'")

        er.backend.set_state("mySensor2", "on")
        await settle(er)

        assert rule.result == "on"

    run(main())


def test_trigger_property_fires_on_any_change():
    # obj:prop:trigger fires on change regardless of the value (both edges).
    async def main():
        er = EventRunner()
        er.backend.set_state("light.star", "off")
        er.eval("star = 'light.star'")
        rule = er.rule("star:state:trigger => return star:state & 'on' | 'off'")

        er.backend.set_state("light.star", "on")
        await settle(er)
        assert rule.result == "on"

        er.backend.set_state("light.star", "off")
        await settle(er)
        assert rule.result == "off"

    run(main())


def test_trigger_shorthand_is_value():
    # bare obj:trigger is ER7 shorthand for obj:value:trigger.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.star", "off")
        er.eval("star = 'light.star'")
        rule = er.rule("star:trigger => return 1")

        er.backend.set_state("light.star", "on")
        await settle(er)
        assert rule.result == 1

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


def test_state_is_polymorphic():
    # :state coerces like :value — on/off -> bool, numeric -> float, else the
    # string — and unavailable/unknown stay falsy.
    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "on")
        er.backend.set_state("sensor.temp", "21.5")
        er.backend.set_state("media_player.p", "playing")
        er.backend.set_state("sensor.gone", "unavailable")

        assert er.eval("return 'light.k':state") is True
        assert er.eval("return 'sensor.temp':state") == 21.5
        assert er.eval("return 'media_player.p':state") == "playing"
        assert er.eval("return 'sensor.gone':state") is None  # falsy

        er.backend.set_state("light.k", "off")
        assert er.eval("return 'light.k':state") is False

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


def test_dotted_property_action():
    # room.device:verb as an action (HT.kitchen.light:off) resolves and acts.
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        er.eval(er.make_hometable())  # create the room script vars
        er.triggerVars.go = 0
        er.backend.set_state("light.kitchen", "on")
        er.rule("go == 1 => kitchen.light:off")

        er.triggerVars.go = 1
        await settle(er)
        assert er.backend.get_state_sync("light.kitchen").state == "off"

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
