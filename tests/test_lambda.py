"""Arrow lambda tests: ``x -> body`` and ``(x, y) -> body`` (sync, expression body)."""

from eventrunner.runtime import EventRunner


def test_single_param_lambda():
    er = EventRunner()
    assert er.eval("return (x -> x * 2)(21)") == 42


def test_bare_single_param_lambda():
    er = EventRunner()
    assert er.eval("double = x -> x * 2; return double(21)") == 42


def test_multi_param_lambda():
    er = EventRunner()
    assert er.eval("return ((x, y) -> x + y)(3, 4)") == 7


def test_lambda_captures_global():
    er = EventRunner()
    er.eval("offset = 100")
    assert er.eval("return (x -> x + offset)(1)") == 101


def test_lambda_captures_local():
    er = EventRunner()
    assert er.eval("local k = 10; f = x -> x + k; return f(5)") == 15


def test_higher_order_lambda():
    er = EventRunner()
    assert er.eval("return ((x) -> (y -> x + y))(3)(4)") == 7


def test_lambda_in_loop():
    er = EventRunner()
    assert er.eval(
        "local s = 0; for _, n in ipairs({1,2,3}) do s = s + ((x -> x * x)(n)) end; return s"
    ) == 14


def test_lambda_is_a_callable_value():
    er = EventRunner()
    f = er.eval("return x -> x + 1")
    assert callable(f)
    assert f(1) == 2
