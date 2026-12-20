"""``props.py`` override tests: the user-config mapping merge."""

import asyncio
import copy

import pytest

import eventrunner.props as props

_TABLES = [
    "PROP_ATTRIBUTE",
    "ACTION_SERVICE",
    "ACTION_SERVICE_BY_DOMAIN",
    "FACET_TABLE",
    "DOMAIN_FACET",
    "FACET_PROPERTY",
    "STATE_PROPS",
    "LIST_ANY",
    "LIST_ALL",
]


@pytest.fixture(autouse=True)
def _restore_props():
    """Snapshot the module tables and restore them (in place) after each test."""
    snapshot = {name: copy.deepcopy(getattr(props, name)) for name in _TABLES}
    yield
    for name in _TABLES:
        target = getattr(props, name)
        target.clear()
        target.update(snapshot[name])


def test_load_overrides_merges_tables():
    props.load_overrides(
        {
            "prop_attribute": {"brightness": "level"},
            "action_service_by_domain": {"media_player": {"play": "start_playing"}},
            "facet_table": {"sensor_temperature": "tempC"},
            "state_props": ["isPlaying"],
        }
    )
    assert props.PROP_ATTRIBUTE["brightness"] == "level"
    assert props.ACTION_SERVICE_BY_DOMAIN["media_player"]["play"] == "start_playing"
    assert props.FACET_TABLE["sensor_temperature"] == "tempC"
    assert "isPlaying" in props.STATE_PROPS


def test_load_overrides_unknown_section_errors():
    with pytest.raises(ValueError, match="unknown props override section"):
        props.load_overrides({"nonsense": {}})


def test_load_overrides_validates_value_types():
    with pytest.raises(ValueError, match="must be strings"):
        props.load_overrides({"prop_attribute": {"brightness": 123}})


def test_override_affects_read_and_trigger_field():
    # Overriding the attribute name flows through the read and subscription
    # field (the same PROP_ATTRIBUTE table drives both).
    props.load_overrides({"prop_attribute": {"brightness": "level"}})

    from eventrunner.runtime import EventRunner

    async def main():
        er = EventRunner()
        er.backend.set_state("light.dim", "on", {"level": 90})
        er.defvars({"dim": "light.dim"})
        # 90/255*100 = 35
        assert er.eval("return dim:brightness") == 35

    asyncio.run(main())


def test_override_action_service_affects_act():
    # A custom verb maps to a custom service name via action_service_by_domain.
    props.load_overrides({"action_service_by_domain": {"media_player": {"play": "go"}}})

    from eventrunner.runtime import EventRunner

    async def main():
        er = EventRunner()
        er.backend.set_state("media_player.p", "idle")
        er.defvars({"player": "media_player.p"})
        er.triggerVars.go = 0
        calls: list[tuple[str, dict]] = []
        er.backend.register_service("media_player", "go", lambda d: calls.append(("go", d)))
        er.rule("go == 1 => player:play")

        er.triggerVars.go = 1
        for _ in range(8):
            await asyncio.sleep(0)
        assert calls == [("go", {"entity_id": "media_player.p"})]

    asyncio.run(main())
