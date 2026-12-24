"""Arrow lambda tests: ``x -> body`` and ``(x, y) -> body`` (sync, expression body)."""

import asyncio

from eventrunner.runtime import EventRunner


async def settle(er, seconds=0.0):
    for _ in range(8):
        await asyncio.sleep(0)
    if seconds:
        await er.backend.advance(seconds)
    for _ in range(8):
        await asyncio.sleep(0)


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


def test_named_function_sugar():
    er = EventRunner()
    assert er.eval("function double(x) return x * 2 end; return double(21)") == 42


def test_block_lambda_assignment():
    er = EventRunner()
    assert er.eval("double = function(x) return x * 2 end; return double(21)") == 42


def test_named_function_recursion():
    er = EventRunner()
    assert er.eval(
        "function fact(n) if n <= 1 then return 1 end return n * fact(n-1) end; return fact(5)"
    ) == 120


def test_local_function_recursion():
    er = EventRunner()
    assert er.eval(
        "local f = function(n) if n == 0 then return 0 end return n + f(n-1) end; return f(3)"
    ) == 6


def test_multi_param_function():
    er = EventRunner()
    assert er.eval("function add(a, b) return a + b end; return add(3, 4)") == 7


def test_function_closes_over_local():
    er = EventRunner()
    assert er.eval("local k = 100; function g(x) return x + k end; return g(1)") == 101


def test_function_local_inside_body():
    er = EventRunner()
    assert er.eval("function h(x) local y = x * 2; return y + 1 end; return h(5)") == 11


def test_async_function_action():
    async def main():
        er = EventRunner()
        er.backend.register_device("dev1", name="Light")
        er.backend.register_entity("light.k", device_id="dev1")
        await er.refresh_registry()
        calls = []
        orig = er.backend.call_service

        async def spy(d, s, data):
            calls.append((d, s, data))
            return await orig(d, s, data)

        er.backend.call_service = spy
        er.eval("function on() 'light.k':on end")
        await er.eval_async("on()")
        assert calls == [("light", "turn_on", {"entity_id": "light.k"})]

    asyncio.run(main())


def test_async_function_wait_in_rule():
    async def main():
        er = EventRunner()
        er.triggerVars.go = 0  # register 'go' as a trigger var first
        er.eval("function tick() wait(2) done = true end")
        er.rule("go == 1 => tick()")
        er.triggerVars.go = 1
        await settle(er, 1)
        assert er.env.done is None  # wait(2) still pending
        await settle(er, 2)
        assert er.env.done is True

    asyncio.run(main())
