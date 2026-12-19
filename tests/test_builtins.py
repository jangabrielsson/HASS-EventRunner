"""Built-in function tests, ported from EventRunner7's ``test/expr/functions.lua``."""

import pytest

from hasser.engine import Evaluator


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


def test_log_line_has_timestamp(capsys):
    import re

    er = Evaluator()
    assert er.eval("return log('hello %d', 42)") == "hello 42"  # return stays clean
    out = capsys.readouterr().out
    assert re.search(r"\[\d\d-\d\d-\d\d\]\[\d\d:\d\d:\d\d\]: hello 42", out)


def test_json_encode(er):
    assert er.eval("return json.encode('hello')") == '"hello"'


def test_user_function():
    def foo(a, b):
        return (a + b, a * b)  # Lua-style multiple return values

    er = Evaluator({"foo": foo})
    assert er.eval("return foo(2,3)") == 5
    assert er.eval("local a,b = foo(2,3); return a+b") == 11
