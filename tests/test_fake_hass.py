"""Emulated Home Assistant (FakeHass) tests."""

import asyncio

from eventrunner.hass.fake import FakeHass


def run(coro):
    return asyncio.run(coro)


def test_set_state_stores_and_emits_state_changed():
    hass = FakeHass()
    events = []
    hass.subscribe("state_changed", events.append)

    hass.set_state("light.kitchen", "off")
    hass.set_state("light.kitchen", "on")

    assert hass.states["light.kitchen"].state == "on"
    assert len(events) == 2
    assert events[1].data["entity_id"] == "light.kitchen"
    assert events[1].data["old_state"].state == "off"
    assert events[1].data["new_state"].state == "on"


def test_seed_demo_house():
    hass = FakeHass()
    hass.seed_demo_house()

    assert set(hass._devices) == {
        "dev_kitchen_light", "dev_kitchen_motion",
        "dev_living_light", "dev_living_motion", "dev_thermostat",
    }
    assert set(hass._areas) == {"living_room", "kitchen"}
    assert hass.states["light.kitchen"].state == "off"
    assert hass.states["light.living"].state == "on"
    assert hass.states["climate.living"].attributes["current_temperature"] == 21.5


def test_get_config():
    async def main():
        hass = FakeHass()
        cfg = await hass.get_config()
        assert cfg["version"] == "2026.12.2"
        assert cfg["location_name"] == "Home"

        hass.register_config(version="2025.1.0")
        assert (await hass.get_config())["version"] == "2025.1.0"

    run(main())


def test_no_event_when_state_unchanged():
    hass = FakeHass()
    events = []
    hass.subscribe("state_changed", events.append)

    hass.set_state("sensor.t", "22", {"unit_of_measurement": "C"})
    hass.set_state("sensor.t", "22", {"unit_of_measurement": "C"})

    assert len(events) == 1


def test_fire_event():
    hass = FakeHass()
    got = []
    hass.subscribe("my_event", got.append)

    hass.fire_event("my_event", {"x": 42})

    assert len(got) == 1
    assert got[0].event_type == "my_event"
    assert got[0].data["x"] == 42


def test_unsubscribe():
    hass = FakeHass()
    got = []
    sub = hass.subscribe("e", got.append)

    hass.fire_event("e")
    sub.unsubscribe()
    hass.fire_event("e")

    assert len(got) == 1


def test_call_service_turn_on_off_toggle():
    hass = FakeHass()

    async def main():
        hass.set_state("light.kitchen", "off")
        await hass.call_service("light", "turn_on", {"entity_id": "light.kitchen"})
        assert hass.states["light.kitchen"].state == "on"
        await hass.call_service("light", "turn_off", {"entity_id": "light.kitchen"})
        assert hass.states["light.kitchen"].state == "off"
        await hass.call_service("light", "toggle", {"entity_id": "light.kitchen"})
        assert hass.states["light.kitchen"].state == "on"

    run(main())


def test_call_service_open_cover():
    hass = FakeHass()

    async def main():
        hass.set_state("cover.blind", "closed")
        await hass.call_service("cover", "open_cover", {"entity_id": "cover.blind"})
        assert hass.states["cover.blind"].state == "open"

    run(main())


def test_call_service_multiple_entities():
    hass = FakeHass()

    async def main():
        hass.set_state("light.a", "off")
        hass.set_state("light.b", "off")
        await hass.call_service(
            "light", "turn_on", {"entity_id": ["light.a", "light.b"]}
        )
        assert hass.states["light.a"].state == "on"
        assert hass.states["light.b"].state == "on"

    run(main())


def test_call_service_copies_extra_data_to_attributes():
    hass = FakeHass()

    async def main():
        hass.set_state("light.kitchen", "off")
        await hass.call_service(
            "light", "turn_on", {"entity_id": "light.kitchen", "brightness": 180}
        )
        assert hass.states["light.kitchen"].state == "on"
        assert hass.states["light.kitchen"].attributes["brightness"] == 180

    run(main())


def test_register_service_override():
    hass = FakeHass()
    calls = []
    hass.register_service("my_domain", "my_service", calls.append)

    async def main():
        await hass.call_service("my_domain", "my_service", {"a": 1})

    run(main())
    assert calls == [{"a": 1}]


def test_advance_fires_scheduled_event():
    hass = FakeHass()
    got = []
    hass.subscribe("later", got.append)

    async def main():
        hass.call_later(10, lambda: hass.fire_event("later"))
        await hass.advance(10)
        assert len(got) == 1

    run(main())


def test_get_state_and_get_states():
    hass = FakeHass()

    async def main():
        hass.set_state("sensor.a", "1")
        hass.set_state("sensor.b", "2")
        state = await hass.get_state("sensor.a")
        assert state is not None and state.state == "1"
        assert await hass.get_state("sensor.missing") is None
        states = await hass.get_states()
        assert set(states) == {"sensor.a", "sensor.b"}

    run(main())
