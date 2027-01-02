"""``%%directive`` rules.es format + start-flag tests."""

import asyncio
import logging

import pytest

pytest.importorskip("websockets")

import eventrunner.app as app
from eventrunner.app import _import_callable, _offline_clock, _register, _speed_scale, read_rules
from eventrunner.clock import real_local_epoch
from eventrunner.hass.fake import FakeHass
from eventrunner.runtime import EventRunner


async def drain(n: int = 5):
    for _ in range(n):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


def test_resolve_target():
    config = {
        "targets": {
            "prod": {"url": "ws://prod:8123", "token_file": ".prod_token"},
            "fake": {"offline": True},
        }
    }
    assert app.resolve_target(config, "prod") == {"url": "ws://prod:8123", "token_file": ".prod_token"}
    assert app.resolve_target(config, "fake") == {"offline": True}
    assert app.resolve_target(config, None) == {}
    with pytest.raises(ValueError, match="available targets: fake, prod"):
        app.resolve_target(config, "nope")


def test_prepare_runner_target_selects_offline(tmp_path):
    cfg = tmp_path / "eventrunner.toml"
    cfg.write_text(
        '[hass]\nurl = "ws://localhost:8123/api/websocket"\n\n'
        "[targets.fake]\noffline = true\n"
    )

    async def main():
        prepared = await app.prepare_runner(str(cfg), target="fake")
        try:
            return isinstance(prepared.backend, FakeHass)
        finally:
            await prepared.er.shutdown()

    assert run(main()) is True


def test_speed_scale():
    assert _speed_scale(None, offline=True) == (False, 1.0)   # no speed -> 1x real time
    assert _speed_scale(None, offline=False) == (False, None)  # online -> wall clock
    assert _speed_scale("instant", offline=True) == (True, None)
    assert _speed_scale("60", offline=True) == (False, 60.0)
    assert _speed_scale(60.0, offline=True) == (False, 60.0)


def test_offline_clock_defaults_to_now():
    # Without a ``%%clock`` the offline clock starts at the current local time,
    # not the Unix epoch.
    clock = _offline_clock(None)
    assert abs(clock.now() - real_local_epoch()) < 5


def test_offline_clock_pins_configured_time():
    from eventrunner.clock import parse_clock

    clock = _offline_clock("2027-12-20T07:00:00")
    assert clock.now() == parse_clock("2027-12-20T07:00:00")


def test_read_rules_python_directive(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text(
        "%%python floor=math.floor, rand=random.randint\n"
        "%%python choice=random.choice\n"
        "floor(3.7)\n"
    )
    parsed = read_rules(f)
    assert parsed.settings["python"] == [
        ("floor", "math.floor"),
        ("rand", "random.randint"),
        ("choice", "random.choice"),
    ]


def test_import_callable():
    assert _import_callable("math.floor")(3.7) == 3
    with pytest.raises(ValueError, match="module.attr"):
        _import_callable("math")  # no attribute part


def test_read_rules_python_directive_requires_binding(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%python floor\n")
    with pytest.raises(ValueError, match="name=module.attr"):
        read_rules(f)


def test_read_rules_directives_and_multiline(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text(
        "%%start\n"
        "%%group lights\n"
        "motion:breached =>\n"
        "    light:on;\n"
        "    wait(15sec);\n"
        "    light:off\n"
        "\n"
        "door:isOpen => alarm:on\n"
    )
    rules = read_rules(f).rules
    assert rules == [
        ("motion:breached =>\nlight:on;\nwait(15sec);\nlight:off", {"start": True, "group": "lights"}),
        ("door:isOpen => alarm:on", {}),
    ]


def test_read_rules_name_directive(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%name kitchen light\nmotion:breached => light:on\n")
    rules = read_rules(f).rules
    assert rules == [("motion:breached => light:on", {"name": "kitchen light"})]


def test_read_rules_syscolor_directive(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%syscolor blue\nmotion:breached => light:on\n")
    rules = read_rules(f).rules
    assert rules == [("motion:breached => light:on", {"syscolor": "blue"})]


def test_read_rules_color_directive(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%color yellow\nmotion:breached => light:on\n")
    rules = read_rules(f).rules
    assert rules == [("motion:breached => light:on", {"color": "yellow"})]


def test_read_rules_comma_separated_directives(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%silent, name:kitchen, syscolor:blue\nmotion => light:on\n")
    rules = read_rules(f).rules
    assert rules == [
        ("motion => light:on", {"verbosity": "silent", "name": "kitchen", "syscolor": "blue"})
    ]


def test_read_rules_python_not_split_on_commas(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%python floor=math.floor, rand=random.randint\nmotion => light:on\n")
    parsed = read_rules(f)
    assert parsed.settings["python"] == [("floor", "math.floor"), ("rand", "random.randint")]


def test_read_rules_quoted_value_with_comma(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text('%%name "kitchen, dining"\nmotion => light:on\n')
    rules = read_rules(f).rules
    assert rules == [("motion => light:on", {"name": "kitchen, dining"})]


def test_read_rules_column0_closing_brace(tmp_path):
    # A closing } at column 0 continues the open table instead of starting a
    # new rule — the Python/C style is accepted, not just the indented form.
    f = tmp_path / "rules.es"
    f.write_text(
        "vardagsrum = {\n"
        "  vardagsrum = 'device_id=abc'\n"
        "}\n"
        "player = 'device_id=xyz'\n"
    )
    rules = read_rules(f).rules
    assert rules == [
        ("vardagsrum = {\nvardagsrum = 'device_id=abc'\n}", {}),
        ("player = 'device_id=xyz'", {}),
    ]


def test_read_rules_block_statements(tmp_path):
    # for/if/repeat blocks close with a column-0 end/until aligned under the
    # opener — they continue the statement just like an open bracket does.
    f = tmp_path / "rules.es"
    f.write_text(
        "for a=1,2 do\n"
        "  if a > 1 then\n"
        "    log('%s', a)\n"
        "  end\n"
        "end\n"
        "next = 1\n"
    )
    rules = read_rules(f).rules
    assert rules == [
        ("for a=1,2 do\nif a > 1 then\nlog('%s', a)\nend\nend", {}),
        ("next = 1", {}),
    ]


def test_read_rules_do_block(tmp_path):
    # A bare ``do ... end`` block also lets its closing ``end`` sit at column 0.
    f = tmp_path / "rules.es"
    f.write_text(
        "do\n"
        "  local a = 1\n"
        "  log('%s', a)\n"
        "end\n"
        "next = 1\n"
    )
    rules = read_rules(f).rules
    assert rules == [
        ("do\nlocal a = 1\nlog('%s', a)\nend", {}),
        ("next = 1", {}),
    ]


def test_read_rules_function_block(tmp_path):
    # A ``function ... end`` (named or assigned lambda) closes with a column-0
    # ``end`` aligned under the opener, like for/while/do.
    f = tmp_path / "rules.es"
    f.write_text(
        "function foo()\n"
        "  return 1\n"
        "end\n"
        "bar = function()\n"
        "  return 2\n"
        "end\n"
        "next = 1\n"
    )
    rules = read_rules(f).rules
    assert rules == [
        ("function foo()\nreturn 1\nend", {}),
        ("bar = function()\nreturn 2\nend", {}),
        ("next = 1", {}),
    ]


def test_read_rules_case_block(tmp_path):
    # A ``case ... end`` block closes with a column-0 ``end``.
    f = tmp_path / "rules.es"
    f.write_text(
        "case v\n"
        "  || 1 >> log('one')\n"
        "  || _ >> log('other')\n"
        "end\n"
        "next = 1\n"
    )
    rules = read_rules(f).rules
    assert rules == [
        ("case v\n|| 1 >> log('one')\n|| _ >> log('other')\nend", {}),
        ("next = 1", {}),
    ]


def test_read_rules_verbosity(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%verbose\nx == 1 => log('x')\n%%silent\ny == 1 => log('y')\n")
    rules = read_rules(f).rules
    assert rules[0][1] == {"verbosity": "verbose"}
    assert rules[1][1] == {"verbosity": "silent"}


def test_read_rules_disabled_directive(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%disabled\n%%group lights\nmotion:breached => light:on\n\ndoor:isOpen => alarm:on\n")
    rules = read_rules(f).rules
    assert rules == [
        ("motion:breached => light:on", {"disabled": True, "group": "lights"}),
        ("door:isOpen => alarm:on", {}),
    ]


def test_read_rules_catchup_directive(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%catchup\n@10:00 => log('x')\n")
    rules = read_rules(f).rules
    assert rules == [("@10:00 => log('x')", {"catchup": True})]


def test_read_rules_file_default_directive(tmp_path):
    # %%%silent sets a file-scoped default; a per-rule %%verbose overrides it.
    f = tmp_path / "rules.es"
    f.write_text("%%%silent\nx == 1 => log('x')\n%%verbose\ny == 1 => log('y')\n")
    rules = read_rules(f).rules
    assert rules == [
        ("x == 1 => log('x')", {"verbosity": "silent"}),
        ("y == 1 => log('y')", {"verbosity": "verbose"}),
    ]


def test_read_rules_file_default_group(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("%%%group lights\nx == 1 => log('x')\ny == 1 => log('y')\n")
    rules = read_rules(f).rules
    assert rules == [
        ("x == 1 => log('x')", {"group": "lights"}),
        ("y == 1 => log('y')", {"group": "lights"}),
    ]


def test_read_rules_multiline_table_strips_comments(tmp_path):
    # Trailing -- comments on continuation lines must not swallow the joined line.
    f = tmp_path / "rules.es"
    f.write_text(
        "HT = {\n"
        "  kitchen = {\n"
        "    light = 'device_id=dev_kitchen_light',  -- light\n"
        "    motion = 'device_id=dev_kitchen_motion',  -- motion\n"
        "  }\n"
        "  }\n"
    )
    rules = read_rules(f).rules
    assert "-- light" not in rules[0][0]
    assert "light = 'device_id=dev_kitchen_light'" in rules[0][0]
    assert "motion = 'device_id=dev_kitchen_motion'" in rules[0][0]


def test_read_rules_file_level_settings(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text(
        "%%clock 2027-12-20T07:00:00\n"
        "%%speed 60\n"
        "#startup => log('ok')\n"
    )
    parsed = read_rules(f)
    assert parsed.settings == {"clock": "2027-12-20T07:00:00", "speed": "60"}
    assert parsed.rules == [("#startup => log('ok')", {})]


def test_read_rules_directive_colon_and_comment(tmp_path):
    # %%name:value is accepted, and a trailing -- comment is ignored.
    f = tmp_path / "rules.es"
    f.write_text(
        "%%clock:2027-12-20T07:00:00   -- pin time-of-day\n"
        "%%speed:60\n"
        "#startup => log('ok')\n"
    )
    parsed = read_rules(f)
    assert parsed.settings == {"clock": "2027-12-20T07:00:00", "speed": "60"}


def test_read_rules_exit_directive(tmp_path):
    # %%exit N is a file-level duration bound (hours by default).
    f = tmp_path / "rules.es"
    f.write_text("%%speed:instant\n%%exit:42\n#startup => log('ok')\n")
    parsed = read_rules(f)
    assert parsed.settings == {"speed": "instant", "exit": "42"}


def test_start_evaluates_condition_at_load():
    async def main():
        er = EventRunner()
        er.defvars({"sw": "switch.sw", "light": "light.kitchen"})
        er.backend.set_state("switch.sw", "on")
        er.backend.set_state("light.kitchen", "off")

        rule = er.rule("sw:isOn => light:on", start=True)
        assert rule.start_at_load is True

        er.start_rules()
        await drain()
        assert er.backend.get_state_sync("light.kitchen").state == "on"

    run(main())


def test_without_start_does_not_fire_at_load():
    async def main():
        er = EventRunner()
        er.defvars({"sw": "switch.sw", "light": "light.kitchen"})
        er.backend.set_state("switch.sw", "on")
        er.backend.set_state("light.kitchen", "off")

        er.rule("sw:isOn => light:on")
        er.start_rules()
        await drain()
        assert er.backend.get_state_sync("light.kitchen").state == "off"

    run(main())


def test_register_bare_expression(caplog):
    # Expressions run top-to-bottom (log markers in order), and a post before
    # its rules still reaches them because user-event matching is deferred.
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        for source, opts in [
            ("log('before')", {}),
            ("post(#fact{n=5,v=1})", {}),  # BEFORE the rules
            ("#fact{n=0,v='$v'} => $result = v", {}),
            ("#fact{n='$n>0',v='$v'} => post(#fact{n=n-1,v=n*v})", {}),
            ("log('after')", {}),
        ]:
            await _register(er, source, opts)
        await drain(30)
        assert er.localVars.result == 120

    run(main())
    assert caplog.text.index("before") < caplog.text.index("after")


def test_register_silent_rule_logs_nothing(caplog):
    # %%silent suppresses the rule/expr declaration log (errors still logged).
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        await _register(er, "go == 1 => log('x')", {"verbosity": "silent"})
        await _register(er, "go == 2 => log('y')", {})
        await drain()

    run(main())

    messages = [r.getMessage() for r in caplog.records]
    assert not any("go == 1" in m for m in messages)
    assert any("go == 2" in m for m in messages)


def test_register_bad_source_logs_clean_error(caplog):
    # A source that is neither a rule nor an expression logs the rule-parse
    # error with line:col + caret, not a Python traceback.
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        await _register(er, "@sunset &k day('mon') => log('Monday!')", {})
        await drain()

    run(main())

    messages = [r.getMessage() for r in caplog.records]
    assert any("Expected '=>'" in m for m in messages)
    assert any("^" in m for m in messages)
    assert not any("Traceback" in m for m in messages)


def test_register_returns_false_on_bad_source():
    # _register signals success so the runner can fail the process on errors.
    async def main():
        er = EventRunner()
        ok = await _register(er, "log('ok')", {})
        bad = await _register(er, "x =", {})
        return ok, bad

    ok, bad = run(main())
    assert ok is True
    assert bad is False


def test_register_bare_action_is_awaited():
    # A bare :action statement (no =>) must actually run its async service call.
    async def main():
        er = EventRunner()
        calls = []
        orig = er.backend.call_service

        async def spy(d, s, data):
            calls.append((d, s, data))
            return await orig(d, s, data)

        er.backend.call_service = spy
        er.backend.register_device("dev1", name="Speaker")
        er.backend.register_entity("media_player.speaker", device_id="dev1")
        await er.refresh_registry()

        await _register(er, "sp = 'device_id=dev1'", {})
        await _register(er, "sp:play", {})
        assert calls == [
            ("media_player", "media_play", {"entity_id": "media_player.speaker"})
        ]

    run(main())


def test_shutdown_clears_registries():
    async def main():
        er = EventRunner()
        er.defvars({"sw": "switch.sw"})
        er.backend.set_state("switch.sw", "off")
        er.rule("sw:isOn => return 'on'")   # state_changed subscription
        er.rule("@@00:00:05 => return 1")   # interval timer
        assert er._backend_subs
        assert er._timers

        await er.shutdown()
        await er.shutdown()  # idempotent
        assert not er._timers
        assert not er._backend_subs
        assert not er._tasks

    run(main())


def test_shutdown_disconnects_backend():
    async def main():
        er = EventRunner()
        disconnected = []
        orig = er.backend.disconnect

        async def spy():
            disconnected.append(True)
            return await orig()

        er.backend.disconnect = spy  # type: ignore[method-assign]
        await er.shutdown()
        assert disconnected == [True]

    run(main())


def test_run_rules_flag_is_cwd_relative(tmp_path, monkeypatch):
    # --rules on the command line is relative to the CWD, not the config dir.
    async def main():
        (tmp_path / "conf").mkdir()
        (tmp_path / "conf" / "eventrunner.toml").write_text(
            '[hass]\nurl = "ws://localhost:8123/api/websocket"\n\n'
            '[runner]\nrules_file = "nope.es"\n'
        )
        (tmp_path / "rules.es").write_text("%%exit 0\nlog('ok')\n")
        monkeypatch.chdir(tmp_path)
        await app.run("conf/eventrunner.toml", offline=True, rules="rules.es")

    run(main())


def test_run_returns_nonzero_on_rule_error(tmp_path):
    # A failing rule/expression must fail the process even with %%exit 0.
    (tmp_path / "eventrunner.toml").write_text(
        '[hass]\nurl = "ws://localhost:8123/api/websocket"\n\n'
        '[runner]\nrules_file = "rules.es"\n'
    )
    (tmp_path / "rules.es").write_text("%%exit 0\nx =\n")

    async def main():
        return await app.run(str(tmp_path / "eventrunner.toml"), offline=True)

    assert run(main()) != 0
