"""Built-in function tests, ported from EventRunner7's ``test/expr/functions.lua``."""

import asyncio
import logging

import pytest

from eventrunner.builtins import maybe_await
from eventrunner.engine import Evaluator


@pytest.fixture
def er():
    return Evaluator()


def test_math_builtins(er):
    assert er.eval("return math.abs(-5)") == 5
    assert er.eval("return math.max(3, 7, 2)") == 7
    assert er.eval("return math.min(3, 7, 2)") == 2
    assert er.eval("return math.floor(3.9)") == 3


def test_rnd(er):
    value = er.eval("return rnd(1, 100)")
    assert isinstance(value, int) and 1 <= value <= 100


def test_string_concat(er):
    assert er.eval('return "hello" ++ " world"') == "hello world"


def test_log_returns_formatted_string(er):
    assert er.eval("return log('hello %d', 42)") == "hello 42"


def test_log_line_has_timestamp(caplog):
    import re

    caplog.set_level(logging.INFO, logger="eventrunner")
    er = Evaluator()
    assert er.eval("return log('hello %d', 42)") == "hello 42"  # return stays clean
    assert re.search(r"\[\d\d-\d\d-\d\d\]\[\d\d:\d\d:\d\d\]: hello 42", caplog.text)


def test_log_colored(caplog):
    caplog.set_level(logging.INFO, logger="eventrunner")
    er = Evaluator()
    assert er.eval("return log.red('hello')") == "hello"  # return stays clean
    assert "\033[31m" in caplog.records[-1].getMessage()  # red ANSI


def test_log_colored_bright(caplog):
    caplog.set_level(logging.INFO, logger="eventrunner")
    er = Evaluator()
    assert er.eval("return log.bright_green('ok')") == "ok"
    assert "\033[92m" in caplog.records[-1].getMessage()


def test_log_colored_bare_statement(caplog):
    # log.red('hi') as a bare statement (no return) parses and runs.
    caplog.set_level(logging.INFO, logger="eventrunner")
    er = Evaluator()
    er.eval("log.red('hi')")
    assert "\033[31m" in caplog.records[-1].getMessage()


def test_json_encode(er):
    assert er.eval("return json.encode('hello')") == '"hello"'


def test_user_function():
    def foo(a, b):
        return (a + b, a * b)  # Lua-style multiple return values

    er = Evaluator({"foo": foo})
    assert er.eval("return foo(2,3)") == 5
    assert er.eval("local a,b = foo(2,3); return a+b") == 11


def test_maybe_await_returns_generator_unchanged():
    # A plain generator is iterated, not awaited — asyncio.iscoroutine()
    # misclassified generators on Python 3.11 and broke ``for … in ipairs(…)``.
    def gen():
        yield 1

    g = gen()
    assert asyncio.run(maybe_await(g)) is g


def test_maybe_await_awaits_coroutine():
    async def coro():
        return 42

    assert asyncio.run(maybe_await(coro())) == 42


def test_rgb_namespace(er):
    assert er.eval("return RGB.linen") == [250, 240, 230]
    assert er.eval("return RGB.ghostWhite") == [248, 248, 255]


def test_rgb_namespace_unknown_name(er):
    with pytest.raises(AttributeError):
        er.eval("return RGB.notAColor")


def test_mireds_kelvin_conversion(er):
    assert er.eval("return mireds(2700)") == 370
    assert er.eval("return kelvin(500)") == 2000


def test_type_builtin(er):
    assert er.eval("return type(nil)") == "nil"
    assert er.eval("return type(true)") == "boolean"
    assert er.eval("return type(42)") == "number"
    assert er.eval("return type('x')") == "string"
    assert er.eval("return type({a=1})") == "table"
    assert er.eval("return type(math.abs)") == "function"


def test_assert_returns_condition(er):
    assert er.eval("return assert(true, 'ok')") is True
    assert er.eval("return assert(1 == 1)") is True


def test_assert_raises(er):
    with pytest.raises(AssertionError, match="boom"):
        er.eval("return assert(false, 'boom')")


def test_type_and_assert_argument_check(er):
    ok = (
        "function check(s)\n"
        "  assert(type(s) == 'string', 'want string')\n"
        "  return s\n"
        "end\n"
        "return check('ok')"
    )
    assert er.eval(ok) == "ok"

    bad = (
        "function check(s)\n"
        "  assert(type(s) == 'string', 'want string')\n"
        "end\n"
        "return check(42)"
    )
    with pytest.raises(AssertionError, match="want string"):
        er.eval(bad)
