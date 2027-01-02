"""Declarative offline test scenarios (ADR 0007).

A scenario file pins a virtual clock, an optional fake-house seed, the rules
under test, and an ordered list of steps (advance / eval / post / expect /
expect_not). It runs entirely offline against ``FakeHass`` and exits nonzero on
the first failure, printing expected-vs-actual per failing expression.
"""

from __future__ import annotations

import asyncio
import sys
import tomllib
from pathlib import Path
from typing import Any

from .app import _import_callable, _register, _seed_backend, read_rules
from .clock import VirtualClock, parse_clock, parse_duration
from .hass.fake import FakeHass
from .model import Event
from .runtime import EventRunner


def _resolve(base: Path, value: Any) -> Path:
    path = Path(str(value))
    if not path.is_absolute():
        path = base / path
    return path


async def _drain() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


async def _eval_expr(er: EventRunner, expr: str) -> Any:
    return await er.eval_async(f"return {expr}")


async def run_scenario(path: str | Path) -> int:
    """Run a scenario TOML; return 0 on success, 1 on any failed expectation."""
    path = Path(path).resolve()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    meta = data.get("meta", {})
    steps = data.get("step", [])

    clock_value = meta.get("clock")
    if not clock_value:
        raise ValueError("scenario [meta] requires 'clock'")
    rules_rel = meta.get("rules")
    if not rules_rel:
        raise ValueError("scenario [meta] requires 'rules'")

    rules_path = _resolve(path.parent, rules_rel)
    seed_path = _resolve(path.parent, meta["seed"]) if meta.get("seed") else None

    clock_obj = VirtualClock(start=parse_clock(str(clock_value)))
    backend = FakeHass(clock=clock_obj)
    backend.seed_demo_house()
    if seed_path is not None:
        _seed_backend(backend, seed_path)
    er = EventRunner(backend)

    await er.refresh_registry()
    if meta.get("timezone"):
        er.set_timezone(str(meta["timezone"]))
    lat = meta.get("latitude")
    lon = meta.get("longitude")
    if lat is not None and lon is not None:
        er.set_location(float(lat), float(lon))

    parsed = read_rules(rules_path)
    for name, p in parsed.settings.get("python", []):
        er.register_function(name, _import_callable(p))
    for source, opts in parsed.rules:
        await _register(er, source, opts)

    await backend.ready()
    er.start_rules()
    er.post(Event("startup", {}))
    await _drain()

    failures: list[str] = []
    for i, step in enumerate(steps, 1):
        if step.get("advance"):
            await backend.advance(parse_duration(str(step["advance"])))
        if step.get("eval"):
            await er.eval_async(str(step["eval"]))
        if step.get("post"):
            await er.eval_async(f"post({step['post']})")
        await _drain()

        for expr in step.get("expect") or []:
            value = await _eval_expr(er, str(expr))
            if not value:
                failures.append(f"step {i}: expected true but got {value!r} for: {expr}")
        for expr in step.get("expect_not") or []:
            value = await _eval_expr(er, str(expr))
            if value:
                failures.append(f"step {i}: expected false but got {value!r} for: {expr}")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        return 1
    print("ok")
    return 0
