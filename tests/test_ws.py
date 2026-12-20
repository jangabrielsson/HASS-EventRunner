"""WebsocketHass tests (no live connection — exercise event routing + cache)."""

import asyncio

import pytest

pytest.importorskip("websockets")

from eventrunner.hass.ws import WebsocketHass, _to_state


def _make_backend() -> WebsocketHass:
    return WebsocketHass("ws://unused", "token")


def test_on_event_dispatches_and_updates_cache():
    ws = _make_backend()
    events = []
    ws._type_subs["state_changed"] = [lambda ev: events.append(ev.event_type)]

    ws._on_event(
        "state_changed",
        {
            "data": {
                "entity_id": "light.x",
                "new_state": {"entity_id": "light.x", "state": "on", "attributes": {"brightness": 255}},
            }
        },
    )

    assert events == ["state_changed"]
    state = ws.get_state_sync("light.x")
    assert state is not None
    assert state.state == "on"
    assert state.attributes == {"brightness": 255}


def test_subscribe_ws_keys_by_request_id():
    # Regression: HASS keys event messages by the *request* id (the result of
    # subscribe_events is null), so the handler map must use the request id.
    ws = _make_backend()
    sent = {}

    async def fake_call(**message):
        sent.update(message)
        return (42, None)  # request id 42, result null

    ws._call = fake_call  # type: ignore[method-assign]

    async def run():
        await ws._subscribe_ws("state_changed")

    asyncio.run(run())

    assert sent["type"] == "subscribe_events"
    assert sent["event_type"] == "state_changed"
    assert 42 in ws._sub_handlers  # keyed by request id, not None


def test_to_state_converts_attributes():
    state = _to_state(
        {"entity_id": "sensor.t", "state": "21.5", "attributes": {"unit_of_measurement": "C"}}
    )
    assert state.entity_id == "sensor.t"
    assert state.state == "21.5"
    assert state.attributes == {"unit_of_measurement": "C"}
