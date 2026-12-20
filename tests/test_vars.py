"""Persistent-variable tests: ``$var`` (HASS-global) and ``$$var`` (EventRunner-local)."""

import asyncio
import json

import pytest

from eventrunner.runtime import EventRunner


async def drain(n: int = 5):
    for _ in range(n):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


# --- $var (HASS-global, input helper entity) --------------------------------

def test_global_var_read():
    er = EventRunner(globals={"vacationMode": "input_boolean.vacation_mode"})
    er.backend.set_state("input_boolean.vacation_mode", "off")
    assert er.eval("return $vacationMode") is False
    er.backend.set_state("input_boolean.vacation_mode", "on")
    assert er.eval("return $vacationMode") is True


def test_global_var_numeric_read():
    er = EventRunner(globals={"target": "input_number.target_temp"})
    er.backend.set_state("input_number.target_temp", "21.5")
    assert er.eval("return $target") == 21.5


def test_global_var_trigger():
    async def main():
        er = EventRunner(globals={"flag": "input_boolean.flag"})
        er.backend.set_state("input_boolean.flag", "off")
        rule = er.rule("$flag => return 'on'")
        er.backend.set_state("input_boolean.flag", "on")
        await drain()
        assert rule.result == "on"

    run(main())


# --- $$var (EventRunner-local persistent) ----------------------------------------

def test_local_var_read_write():
    er = EventRunner()
    er.localVars.count = 42
    assert er.eval("return $$count") == 42


def test_triple_dollar_is_alias():
    er = EventRunner()
    er.localVars.count = 7
    assert er.eval("return $$$count") == 7


def test_local_var_trigger():
    async def main():
        er = EventRunner()
        rule = er.rule("$$count == 5 => return 'five'")
        er.localVars.count = 5
        await drain()
        assert rule.result == "five"

    run(main())


def test_local_var_rule_write_chains():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        er.rule("go == 1 => $$count = 42")
        rule2 = er.rule("$$count == 42 => return 'set'")
        er.triggerVars.go = 1
        await drain()
        assert rule2.result == "set"

    run(main())


def test_local_var_persistence(tmp_path):
    vars_file = tmp_path / "vars.json"
    er = EventRunner(vars_file=str(vars_file))
    er.localVars.count = 7
    assert json.loads(vars_file.read_text()) == {"count": 7}

    er2 = EventRunner(vars_file=str(vars_file))
    assert er2.eval("return $$count") == 7
