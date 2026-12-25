"""Persistent-variable tests: ``$var`` (EventRunner file-persistent store)."""

import asyncio
import json

import pytest

from eventrunner.compiler.parser import ParseError
from eventrunner.runtime import EventRunner


async def drain(n: int = 5):
    for _ in range(n):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


def test_file_var_read():
    er = EventRunner()
    er.localVars.count = 42
    assert er.eval("return $count") == 42


def test_file_var_write():
    er = EventRunner()
    er.eval("$count = 7")
    assert er.localVars.count == 7
    assert er.eval("return $count") == 7


def test_file_var_trigger():
    async def main():
        er = EventRunner()
        rule = er.rule("$count == 5 => return 'five'")
        er.localVars.count = 5
        await drain()
        assert rule.result == "five"

    run(main())


def test_file_var_rule_write_chains():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        er.rule("go == 1 => $count = 42")
        rule2 = er.rule("$count == 42 => return 'set'")
        er.triggerVars.go = 1
        await drain()
        assert rule2.result == "set"

    run(main())


def test_file_var_persistence(tmp_path):
    vars_file = tmp_path / "vars.json"
    er = EventRunner(vars_file=str(vars_file))
    er.localVars.count = 7
    assert json.loads(vars_file.read_text()) == {"count": 7}

    er2 = EventRunner(vars_file=str(vars_file))
    assert er2.eval("return $count") == 7


def test_file_var_atomic_write(tmp_path):
    # The write goes through a temp file + os.replace, so no .tmp is left behind.
    vars_file = tmp_path / "vars.json"
    er = EventRunner(vars_file=str(vars_file))
    er.localVars.count = 7
    assert vars_file.exists()
    assert not (tmp_path / "vars.json.tmp").exists()


def test_file_var_corrupt_load_ignored(tmp_path, caplog):
    import logging

    caplog.set_level(logging.WARNING, logger="eventrunner")
    vars_file = tmp_path / "vars.json"
    vars_file.write_text("{not valid json")
    er = EventRunner(vars_file=str(vars_file))
    assert er.eval("return $count") is None  # no vars loaded
    assert any("corrupt" in r.getMessage() for r in caplog.records)


def test_double_dollar_rejected():
    # $$var / $$$var are removed; only $var (file store) is supported.
    er = EventRunner()
    with pytest.raises(ParseError):
        er.eval("$$count = 5")
    with pytest.raises(ParseError):
        er.eval("return $$count")


def test_trigger_var_declaration():
    # triggerVar x tags a bare global: a rule writing x re-fires rules reading x.
    async def main():
        er = EventRunner()
        er.eval("triggerVar pump")
        er.eval("pump = false")
        rule = er.rule("pump == true => return 'on'")

        er.eval("pump = true")
        await drain()
        assert rule.result == "on"

    run(main())


def test_trigger_var_declaration_multiple():
    async def main():
        er = EventRunner()
        er.eval("triggerVar a, b")
        assert er._trigger_var_names == {"a", "b"}

    run(main())


def test_trigger_var_is_not_persistent():
    # triggerVar lives in the script store, not the $var file store.
    er = EventRunner()
    er.eval("triggerVar pump")
    er.eval("pump = true")
    assert er._script_vars["pump"] is True
    assert er.localVars.pump is None

