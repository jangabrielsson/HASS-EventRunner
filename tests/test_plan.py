"""Tests for ``run --plan`` and the read-only ``PlanBackend`` wrapper."""

import asyncio

from eventrunner import cli
from eventrunner.clock import VirtualClock
from eventrunner.hass.fake import FakeHass
from eventrunner.hass.plan import PlanBackend


def _write_project(tmp_path, rules: str) -> str:
    (tmp_path / "eventrunner.toml").write_text('[runner]\nrules_file = "rules.es"\n')
    (tmp_path / "rules.es").write_text(rules)
    return str(tmp_path / "eventrunner.toml")


def test_plan_backend_records_writes_and_delegates_reads():
    fake = FakeHass(clock=VirtualClock())
    fake.seed_demo_house()
    plan = PlanBackend(fake)

    # Reads delegate to the wrapped backend.
    assert plan.now() == fake.now()
    assert plan.clock is fake.clock

    async def run():
        await plan.call_service("light", "turn_on", {"entity_id": "light.kitchen"})
        await plan.set_state_async("sensor.temp", "21.5", {"unit": "C"})

    asyncio.run(run())

    assert plan.planned == [
        {"op": "service", "domain": "light", "service": "turn_on", "data": {"entity_id": "light.kitchen"}},
        {"op": "set_state", "entity_id": "sensor.temp", "state": "21.5", "attributes": {"unit": "C"}},
    ]
    # The wrapped backend was never touched.
    assert fake.calls == []


def test_run_plan_offline(tmp_path, capsys):
    cfg = _write_project(tmp_path, "'light.kitchen':on\nexit(0)\n")
    code = cli.main(["run", cfg, "--offline", "--plan", "--quiet"])
    assert code == 0
    out, _ = capsys.readouterr()
    assert "planned actions" in out
    assert "light.turn_on" in out
    assert "light.kitchen" in out
