"""End-to-end rule tests, ported from EventRunner7's ``test/rules`` suite.

First slice: trigger variables, custom events (with params, pattern binding,
and catch-all), ``wait()``/chained waits, and ``when ... then`` sugar.
Modifiers and device/entity triggers come later.
"""

import asyncio
import logging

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


def test_color_assignment_with_rgb_namespace():
    # ``lamp:color = RGB.linen`` should map to light.turn_on with rgb_color.
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        await er.eval_async("'light.kitchen':color = RGB.linen")
        return er.backend.calls

    assert run(main()) == [
        {
            "domain": "light",
            "service": "turn_on",
            "data": {"entity_id": "light.kitchen", "rgb_color": [250, 240, 230]},
        }
    ]


def test_light_temperature_write_is_service_backed():
    # ``light:temperature = 366`` commands light.turn_on with color_temp (mireds).
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        await er.eval_async("'light.kitchen':temperature = 366")
        return er.backend.calls

    assert run(main()) == [
        {
            "domain": "light",
            "service": "turn_on",
            "data": {"entity_id": "light.kitchen", "color_temp": 366},
        }
    ]


def test_light_effect_write_is_service_backed():
    # ``light:effect = 'colorloop'`` commands light.turn_on with effect.
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        await er.eval_async("'light.kitchen':effect = 'colorloop'")
        return er.backend.calls

    assert run(main()) == [
        {
            "domain": "light",
            "service": "turn_on",
            "data": {"entity_id": "light.kitchen", "effect": "colorloop"},
        }
    ]


def test_custom_prop_action():
    # ``ER.propAction.name = fn`` overrides the ``:name = value`` write.
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()

        calls = []

        def handler(obj, value):
            calls.append((obj, value))
            return "got:" + str(value)

        async def async_handler(obj, value):
            return "async:" + str(value)

        er.eval("ER.propAction = {}")
        er.env.ER.propAction.msg = handler

        result = await er.env.set_prop("light.kitchen", "msg", "hello")
        assert result == "got:hello"
        assert calls == [("light.kitchen", "hello")]

        # override a built-in write
        er.env.ER.propAction.color = handler
        await er.env.set_prop("light.kitchen", "color", "red")
        assert calls[-1] == ("light.kitchen", "red")
        assert er.backend.calls == []  # no light.turn_on for the overridden color

        # async handlers are awaited
        er.env.ER.propAction.asyncMsg = async_handler
        assert await er.env.set_prop("light.kitchen", "asyncMsg", 5) == "async:5"

    run(main())


def test_function_dotted_table_sugar():
    # ``function t.k(...) … end`` is sugar for ``t.k = function(...) … end``.
    async def main():
        er = EventRunner()
        er.eval("ER.propAction = {}")
        er.eval("function ER.propAction.msg(obj, value)\n  return obj ++ ':' ++ value\nend")
        assert er.env.ER.propAction.msg("phone", "hello") == "phone:hello"

    run(main())


def test_service_calls_data_is_table():
    # Nested service-call payloads convert to EventScript tables, so
    # ``.data.entity_id`` works like the rest of the language.
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        await er.eval_async("'light.kitchen':on")
        return er.eval("return serviceCalls('light','turn_on')[1].data.entity_id")

    assert run(main()) == "light.kitchen"


# --- trigger variables ------------------------------------------------------

def test_trigger_var():
    async def main():
        er = EventRunner()
        er.triggerVars.t = 0
        rule = er.rule("t == 5 => return t * 2")
        er.triggerVars.t = 5
        await settle(er)
        assert rule.result == 10

    run(main())


def test_cron_guard_in_head():
    # A pure cron function is allowed in the head as a guard (scanHead whitelist).
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2024-06-21T12:00:00"))))
        er.triggerVars.go = 0
        rule = er.rule("go == 1 & wday('fri') => return 'friday'")
        er.triggerVars.go = 1
        await settle(er)
        assert rule.result == "friday"

    run(main())


def test_cron_guard_requires_string_spec():
    # wday(sun) (bare name -> nil) should raise a clear error, not silently nil.
    async def main():
        er = EventRunner()
        with pytest.raises(TypeError, match="expects a string spec"):
            er.eval("return wday(sun)")

    run(main())


def test_raw_service_call():
    # service('domain.service', {…}) sends a raw HASS service call.
    async def main():
        er = EventRunner()
        calls = []
        er.backend.register_service("tts", "speak", lambda d: calls.append(d))
        er.triggerVars.go = 0
        er.rule(
            "go == 1 => service('tts.speak', "
            "{entity_id='tts.google_en_com', cache=true, message='Hello world'})"
        )

        er.triggerVars.go = 1
        await settle(er)
        assert calls == [{"entity_id": "tts.google_en_com", "cache": True, "message": "Hello world"}]

    run(main())


def test_raw_service_requires_domain_service():
    async def main():
        er = EventRunner()
        with pytest.raises(ValueError, match="domain.service"):
            await er.call_hass_service("speak")

    run(main())


def test_exit_requests_exit_code():
    async def main():
        er = EventRunner()
        fired = []
        er._exit_handler = lambda: fired.append(True)
        er.triggerVars.go = 0
        er.rule("go == 1 => exit(3)")
        er.triggerVars.go = 1
        await settle(er)
        assert er.exit_code == 3
        assert fired == [True]

    run(main())


# --- wait() ----------------------------------------------------------------

def test_wait():
    async def main():
        er = EventRunner()
        er.triggerVars.a = 0
        rule = er.rule("a == 5 => wait(5); return a * 3")
        er.triggerVars.a = 5
        await settle(er, 10)
        assert rule.result == 15

    run(main())


def test_chained_wait():
    async def main():
        er = EventRunner()
        er.triggerVars.b = 0
        rule = er.rule("b == 5 => wait(5); wait(5); return b + 10")
        er.triggerVars.b = 5
        await settle(er, 20)
        assert rule.result == 15

    run(main())


# --- custom events ----------------------------------------------------------

def test_event_simple():
    async def main():
        er = EventRunner()
        rule = er.rule("#testEvent => return 'handled'")
        er.sourceTrigger.post({"type": "testEvent"})
        await settle(er)
        assert rule.result == "handled"

    run(main())


def test_event_with_params():
    async def main():
        er = EventRunner()
        rule = er.rule("#alert{level='high'} => return level")
        er.sourceTrigger.post({"type": "alert", "level": "high"})
        await settle(er)
        assert rule.result == "high"

    run(main())


def test_event_pattern_binding():
    async def main():
        er = EventRunner()
        rule = er.rule("#doorEvent{door='$name'} => return name")
        er.sourceTrigger.post({"type": "doorEvent", "door": "front"})
        await settle(er)
        assert rule.result == "front"

    run(main())


def test_event_catch_all():
    async def main():
        er = EventRunner()
        rule = er.rule("#alert => return 'any'")
        er.sourceTrigger.post({"type": "alert", "level": "low"})
        await settle(er)
        assert rule.result == "any"

    run(main())


def test_event_wrong_type_does_not_fire():
    async def main():
        er = EventRunner()
        rule = er.rule("#alert => return 'any'")
        er.sourceTrigger.post({"type": "other"})
        await settle(er)
        assert rule.result is None

    run(main())


def test_event_from_hass_backend():
    # A #event rule also fires on HASS bus events (not just er.sourceTrigger).
    async def main():
        er = EventRunner()
        rule = er.rule("#my_button => return 'pressed'")
        er.backend.fire_event("my_button", {"row": 1})
        await settle(er)
        assert rule.result == "pressed"

    run(main())


def test_event_from_hass_backend_binds_data():
    async def main():
        er = EventRunner()
        rule = er.rule("#my_button{row='$r'} => return r")
        er.backend.fire_event("my_button", {"row": "left"})
        await settle(er)
        assert rule.result == "left"

    run(main())


def test_event_variable_bound():
    # ``event`` in the action body is the triggering event (ER7 sourceTrigger).
    async def main():
        er = EventRunner()
        rule = er.rule("#my_button{row='$r'} => return event")
        er.backend.fire_event("my_button", {"row": "left"})
        await settle(er)
        assert rule.result is not None
        assert rule.result.event_type == "my_button"
        assert rule.result.data == {"row": "left"}

    run(main())


def test_post_shorthand_event():
    # post(#type{...}) emits a sourceTrigger event another rule catches.
    async def main():
        er = EventRunner()
        result = er.rule("#alarm{level='high'} => return level")
        er.triggerVars.go = 0
        er.rule("go == 1 => post(#alarm{level='high'})")

        er.triggerVars.go = 1
        await settle(er)

        assert result.result == "high"

    run(main())


def test_post_dict_event():
    # post({type=..., ...}) is the long form of the same shorthand.
    async def main():
        er = EventRunner()
        result = er.rule("#alarm{level='$lvl'} => return lvl")
        er.triggerVars.go = 0
        er.rule("go == 1 => post({type='alarm', level='low'})")

        er.triggerVars.go = 1
        await settle(er)

        assert result.result == "low"

    run(main())


def test_post_relative_time():
    # post(event, seconds) schedules a future post.
    async def main():
        er = EventRunner()
        caught = er.rule("#alarm{} => return 'fired'")
        er.eval("post(#alarm{}, 5)")
        await er.backend.advance(4)
        await settle(er)
        assert caught.result is None
        await er.backend.advance(2)
        await settle(er)
        assert caught.result == "fired"

    run(main())


def test_post_absolute_time():
    # post(event, midnight + N) uses absolute long time (epoch).
    from eventrunner.clock import VirtualClock, parse_clock
    from eventrunner.hass.fake import FakeHass

    async def main():
        er = EventRunner(backend=FakeHass(clock=VirtualClock(start=parse_clock("2027-12-20T07:00:00"))))
        caught = er.rule("#alarm{} => return 'fired'")
        er.eval("post(#alarm{}, midnight + 60)")
        await er.backend.advance(61)
        await settle(er)
        assert caught.result == "fired"

    run(main())


def test_post_cancel():
    # cancel(ref) cancels a scheduled post.
    async def main():
        er = EventRunner()
        caught = er.rule("#alarm{} => return 'fired'")
        er.eval("local t = post(#alarm{}, 10); cancel(t)")
        await er.backend.advance(11)
        await settle(er)
        assert caught.result is None

    run(main())


def test_post_negative_time_noop():
    # A negative time means the event is never posted.
    async def main():
        er = EventRunner()
        caught = er.rule("#alarm{} => return 'fired'")
        er.eval("post(#alarm{}, -5)")
        await er.backend.advance(10)
        await settle(er)
        assert caught.result is None

    run(main())


def test_post_nested_table_value():
    # A nested table value in #device{...} matches structurally.
    async def main():
        er = EventRunner()
        result = er.rule(
            "#device{id=88, value={keyId=2, keyAttribute='Pressed'}} => return 'ok'"
        )
        er.triggerVars.go = 0
        er.rule(
            "go == 1 => post(#device{id=88, value={keyId=2, keyAttribute='Pressed'}})"
        )

        er.triggerVars.go = 1
        await settle(er)

        assert result.result == "ok"

    run(main())


def test_nested_table_binding():
    # value={keyId='$kid', keyAttr='$ka'} binds the nested $vars.
    async def main():
        er = EventRunner()
        result = er.rule(
            "#device{id='b1', property='centralSceneEvent', value={keyId='$kid', keyAttr='$ka'}} => return kid"
        )
        er.triggerVars.go = 0
        er.rule(
            "go == 1 => post(#device{id='b1', property='centralSceneEvent', value={keyId=7, keyAttr='Pressed'}})"
        )

        er.triggerVars.go = 1
        await settle(er)

        assert result.result == 7

    run(main())


def test_central_reads_last_event():
    # obj:central returns the last centralSceneEvent value (for use in actions).
    async def main():
        er = EventRunner()
        result = er.rule(
            "#device{id='b1', property='centralSceneEvent'} => return 'b1':central.keyId"
        )
        er.triggerVars.go = 0
        er.rule(
            "go == 1 => post(#device{id='b1', property='centralSceneEvent', value={keyId=7, keyAttr='Pressed'}})"
        )

        er.triggerVars.go = 1
        await settle(er)

        assert result.result == 7

    run(main())


def test_central_is_a_trigger():
    # id:central in a condition triggers on the centralSceneEvent (scanHead).
    async def main():
        er = EventRunner()
        result = er.rule("'b1':central.keyId > 0 => return 'b1':central.keyId")
        er.triggerVars.go = 0
        er.rule(
            "go == 1 => post(#device{id='b1', property='centralSceneEvent', value={keyId=9, keyAttr='Pressed'}})"
        )

        er.triggerVars.go = 1
        await settle(er)

        assert result.result == 9

    run(main())


def test_key_prop():
    # obj:key is "keyId:keyAttr" of the last centralSceneEvent (ER7 :key).
    async def main():
        er = EventRunner()
        result = er.rule("'b1':key == '9:Pressed' => return 'b1':key")
        er.triggerVars.go = 0
        er.rule(
            "go == 1 => post(#device{id='b1', property='centralSceneEvent', value={keyId=9, keyAttr='Pressed'}})"
        )

        er.triggerVars.go = 1
        await settle(er)

        assert result.result == "9:Pressed"

    run(main())


def test_syslog_hass_logs_received_events(caplog):
    # syslog('HASS') logs the raw events EventRunner is subscribed to receive.
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"l": "light.k"})
        er.rule("l:isOn => return 'on'")   # subscribes state_changed
        er.rule("#my_ev => return 'x'")    # subscribes the custom event
        er.eval("syslog('HASS')")

        er.backend.set_state("light.k", "on")
        er.backend.fire_event("my_ev", {"a": 1})
        await settle(er)

    run(main())
    assert "[raw:state_changed]" in caplog.text
    assert "[raw:my_ev]" in caplog.text


def test_syslog_hass_star_logs_unsubscribed_event(caplog):
    # syslog('HASS*') subscribes to '*' and logs events no rule subscribes to.
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.rule("#my_ev => return 'x'")
        er.eval("syslog('HASS*')")
        er.backend.fire_event("other_ev", {"a": 1})
        await settle(er)

    run(main())
    assert "[raw:other_ev]" in caplog.text


def test_syslog_hass_star_logs_once(caplog):
    # With HASS* the '*' delivery logs an event once (no double log).
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.rule("#my_ev => return 'x'")
        er.eval("syslog('HASS*')")
        er.backend.fire_event("my_ev", {"a": 1})
        await settle(er)

    run(main())
    assert caplog.text.count("[raw:my_ev]") == 1


def test_syslog_source_trigger(caplog):
    # syslog('sourceTrigger') logs the materialized #device sourceTrigger.
    caplog.set_level(logging.INFO, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.backend.set_state("light.k", "off")
        er.defvars({"l": "light.k"})
        er.rule("l:state => return 'on'")
        er.eval("syslog('sourceTrigger')")

        er.backend.set_state("light.k", "on")
        await settle(er)

    run(main())
    assert "[sourceTrigger]" in caplog.text
    assert "'type': 'device'" in caplog.text
    assert "'property': 'light.k:state'" in caplog.text


# --- when ... then sugar ----------------------------------------------------

def test_when_sugar():
    async def main():
        er = EventRunner()
        er.triggerVars.d = 0
        rule = er.rule("when d == 1 then return 42")
        er.triggerVars.d = 1
        await settle(er)
        assert rule.result == 42

    run(main())


def test_when_still_a_variable():
    er = EventRunner()
    assert er.eval("when = 5; return when") == 5


def test_eval_expression_fallback():
    er = EventRunner()
    assert er.eval("return 3 + 4") == 7
    assert er.eval("x = 5; return x + 1") == 6


def test_defvar_defines_script_global():
    # defvar(name, value) binds a name from a string, so a loop can populate
    # several script globals from a table.
    er = EventRunner()
    er.eval("HT = {kitchen = 'dev1', living = 'dev2'}")
    er.eval("for k, v in pairs(HT) do defvar(k, v) end")
    assert er.env.kitchen == "dev1"
    assert er.env.living == "dev2"


def test_defvar_rejected_in_rule_head():
    # defvar is side-effecting, so it's rejected in a rule head (scanHead).
    er = EventRunner()
    with pytest.raises(ValueError, match="scanHead"):
        er.rule("defvar('x', 1) => log('x')")


def test_eval_returns_return_value():
    async def main():
        er = EventRunner()
        assert await er.env.eval("return 5+9") == 14

    run(main())


def test_eval_statement_returns_nil():
    async def main():
        er = EventRunner()
        assert await er.env.eval("x = 5") is None
        assert er.env.x == 5

    run(main())


def test_eval_registers_rule():
    async def main():
        er = EventRunner()
        before = len(er._rules)
        assert await er.env.eval("go == 1 => log('hi')") is None
        assert len(er._rules) == before + 1

    run(main())


def test_eval_syntax_error_is_wrapped():
    async def main():
        er = EventRunner()
        with pytest.raises(RuntimeError, match="error in eval"):
            await er.env.eval("5+8")

    run(main())


def test_eval_runtime_error_is_wrapped():
    async def main():
        er = EventRunner()
        with pytest.raises(RuntimeError, match=r"error in eval.*division by zero"):
            await er.env.eval("return 1/0")

    run(main())


def test_eval_rejected_in_rule_head():
    er = EventRunner()
    with pytest.raises(ValueError, match="scanHead"):
        er.rule("eval('return 1') => log('x')")


def test_register_function_host_api():
    import math

    er = EventRunner()
    er.register_function("floor", math.floor)
    assert er.eval("return floor(3.7)") == 3


def test_once_rising_edge():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        er.eval("n = 0")
        er.rule("once(go) => n = n + 1")

        er.triggerVars.go = 1
        await settle(er)
        assert er.env.n == 1

        er.triggerVars.go = 1  # still true — no new edge
        await settle(er)
        assert er.env.n == 1

        er.triggerVars.go = 0  # false resets the edge
        await settle(er)
        assert er.env.n == 1

        er.triggerVars.go = 1  # new edge
        await settle(er)
        assert er.env.n == 2

    run(main())


def test_once_duration_cooldown():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        er.eval("n = 0")
        er.rule("once(go, 10) => n = n + 1")

        er.triggerVars.go = 1
        await settle(er)
        assert er.env.n == 1

        er.triggerVars.go = 0
        await settle(er)
        er.triggerVars.go = 1  # new edge within the 10s cooldown
        await settle(er)
        assert er.env.n == 1

        await settle(er, 10)  # advance past the cooldown
        er.triggerVars.go = 0
        await settle(er)
        er.triggerVars.go = 1
        await settle(er)
        assert er.env.n == 2

    run(main())


def test_head_rejects_function_calls():
    # scanHead whitelist: a rule head must be side-effect-free (no calls).
    er = EventRunner()
    with pytest.raises(ValueError, match="scanHead"):
        er.rule("post(#x{}) => log('x')")


def test_single_rule_ignores_retrigger():
    # `single` lets one run at a time: a re-trigger while the rule is running
    # (or waiting) is ignored.
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        er.eval("n = 0")
        er.rule("single go == 1 => n = n + 1; wait(2)")

        er.triggerVars.go = 1
        er.triggerVars.go = 1
        er.triggerVars.go = 1
        await settle(er)
        assert er.env.n == 1  # one run; the other two ignored while waiting

        await settle(er, 3)  # let the wait finish
        er.triggerVars.go = 1
        await settle(er)
        assert er.env.n == 2  # a fresh run after the first completed

    run(main())


def test_async_exception_is_logged(caplog):
    # A rule that fails after an await (post-wait) must still report the error
    # with its id and source, instead of being silently discarded.
    caplog.set_level(logging.ERROR, logger="eventrunner")

    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        er.rule("go == 1 => wait(1); x = 1 / 0")
        er.triggerVars.go = 1
        await settle(er)
        await settle(er, 2)

    run(main())

    failures = [r for r in caplog.records if "rule 1 failed" in r.getMessage()]
    assert failures
    assert isinstance(failures[0].exc_info[1], ZeroDivisionError)


def test_rule_fire_logging(caplog):
    # A firing rule logs "rule N fired by <event>" at normal verbosity.
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        with caplog.at_level(logging.INFO):
            er.rule("go => log('x')")
            er.triggerVars.go = 1
            await settle(er)
        assert any("rule 1 fired by triggerVar go = 1" in r.message for r in caplog.records)

    run(main())


def test_rule_name_verbose_wait_logging(caplog):
    # %%name gives a label; %%verbose adds the source and wait() logging.
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        with caplog.at_level(logging.INFO):
            er.rule("go == 1 => wait(1); log('x')", name="myRule", verbosity="verbose")
            er.triggerVars.go = 1
            await settle(er)
        msgs = [r.message for r in caplog.records]
        assert any("rule 1 (myRule) fired by triggerVar go = 1" in m for m in msgs)
        assert any("rule 1 (myRule) waiting 1s" in m for m in msgs)

    run(main())


def test_rule_silent_no_fire_log(caplog):
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        with caplog.at_level(logging.INFO):
            er.rule("go => log('x')", verbosity="silent")
            er.triggerVars.go = 1
            await settle(er)
        assert not any("fired by" in r.message for r in caplog.records)

    run(main())


def test_rule_fire_syscolor(caplog):
    # %%syscolor wraps the firing line in the ANSI color code.
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        with caplog.at_level(logging.INFO):
            er.rule("go => log('x')", syscolor="blue")
            er.triggerVars.go = 1
            await settle(er)
        assert any("\033[34m" in r.message for r in caplog.records)

    run(main())


def test_rule_color_default(caplog):
    # %%color sets the default color for bare log(...); log.<color> overrides.
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0
        with caplog.at_level(logging.INFO):
            er.rule("go => log('plain'); log.red('red')", color="blue")
            er.triggerVars.go = 1
            await settle(er)
        assert any("\033[34mplain" in r.message for r in caplog.records)
        assert any("\033[31mred" in r.message for r in caplog.records)

    run(main())
