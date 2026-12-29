"""Round-trip tests for the EventScript code generator.

Each test builds AST nodes, generates Python source with ``generate``, then
compiles and executes that source and checks the tuple returned by
``_script(env)``.
"""

import asyncio

from eventrunner.compiler import ast
from eventrunner.compiler.codegen import generate, generate_rule
from eventrunner.model import Event
from eventrunner.builtins import table, size, concat, coalesce

NS = {
    "table": table,
    "size": size,
    "concat": concat,
    "coalesce": coalesce,
}


class _Env:
    """Variable store for codegen tests: bare names resolve here (then to NS)."""

    def __init__(self):
        object.__setattr__(self, "_v", {})

    def __setattr__(self, name, value):
        self._v[name] = value

    def __getattr__(self, name):
        value = self._v.get(name)
        if value is None:
            value = NS.get(name)
        return value


def run(stmts, env=None):
    src = generate(stmts)
    ns = dict(NS)
    exec(compile(src, "<t>", "exec"), ns)
    if env is None:
        env = _Env()
    return ns["_script"](env)


class FakeEnv:
    def __init__(self, tvars=None, props=None):
        self._tvars = tvars or {}
        self.props = props or {}
        self.slept = 0
        self.sets = []
        self.acts = []
        self.daily_calls = []
        self.interval_calls = []
        self.between_calls = []

    def __getattr__(self, name):
        # Bare names evaluate to their own name in these round-trip tests.
        return name

    def _log_fire(self, event):
        pass

    def get_trigger(self, name):
        return self._tvars.get(name)

    def daily(self, times):
        self.daily_calls.append(times)
        return True

    def interval(self, sec):
        self.interval_calls.append(sec)
        return True

    def between(self, a, b):
        self.between_calls.append((a, b))
        return True

    async def sleep(self, s):
        self.slept = self.slept + s

    def get_prop(self, obj, name):
        return self.props.get(obj)

    async def set_prop(self, obj, name, value):
        self.sets.append((obj, name, value))

    async def act(self, obj, name):
        self.acts.append((obj, name))

    def match_event(self, event, name, fields):
        if event is None or event.event_type != name:
            return None
        b = {}
        for k, p in fields:
            if not isinstance(p, str) or not p.startswith('$'):
                if event.data.get(k) != p:
                    return None
                b[k] = event.data.get(k)
            else:
                var = p[1:].lstrip('$')  # minimal: strip '$'
                var = var.split('>')[0].split('<')[0].split('=')[0]
                b[var] = event.data.get(k)
        return b


def compile_rule(rule, trigger_vars=frozenset()):
    src = generate_rule(rule, trigger_vars)
    ns = dict(NS)
    exec(compile(src, "<rule>", "exec"), ns)
    return ns["_rule"]


# --- expressions -------------------------------------------------------------


def test_arithmetic_precedence():
    stmts = [ast.Return([ast.Binary("add", ast.Num(1), ast.Binary("mul", ast.Num(2), ast.Num(3)))])]
    assert run(stmts) == (7,)


def test_division():
    stmts = [ast.Return([ast.Binary("div", ast.Num(20), ast.Num(5))])]
    assert run(stmts) == (4.0,)


def test_power_is_right_associative():
    stmts = [ast.Return([ast.Binary("pow", ast.Num(2), ast.Binary("pow", ast.Num(3), ast.Num(2)))])]
    assert run(stmts) == (512,)


def test_nilco():
    assert run([ast.Return([ast.Binary("nilco", ast.Nil(), ast.Num(42))])]) == (42,)
    assert run([ast.Return([ast.Binary("nilco", ast.Num(7), ast.Num(42))])]) == (7,)


def test_unary():
    assert run([ast.Return([ast.Unary("neg", ast.Num(5))])]) == (-5,)
    assert run([ast.Return([ast.Unary("not", ast.Bool(True))])]) == (False,)


def test_concat():
    stmts = [ast.Return([ast.Binary("concat", ast.Str("a"), ast.Str("b"))])]
    assert run(stmts) == ("ab",)


def test_call_index():
    stmts = [
        ast.Return(
            [
                ast.Index(
                    ast.Call(ast.Name("list"), [ast.Str("ab")]),
                    ast.Num(0),
                )
            ]
        )
    ]
    env = _Env()
    env.list = list
    assert run(stmts, env) == ("a",)


def test_attr():
    class Thing:
        value = 7

    env = _Env()
    env.Thing = Thing
    src = generate(
        [ast.Return([ast.Attr(ast.Name("Thing"), "value")])]
    )
    ns = dict(NS)
    exec(compile(src, "<t>", "exec"), ns)
    assert ns["_script"](env) == (7,)


# --- statements --------------------------------------------------------------


def test_assign_and_return():
    stmts = [ast.Assign(ast.Name("x"), ast.Num(5)), ast.Return([ast.Name("x")])]
    assert run(stmts) == (5,)


def test_compound_assign():
    stmts = [
        ast.Assign(ast.Name("x"), ast.Num(5)),
        ast.Compound(ast.Name("x"), "add", ast.Num(3)),
        ast.Return([ast.Name("x")]),
    ]
    assert run(stmts) == (8,)


def test_local_with_values():
    stmts = [
        ast.Local(["a", "b"], [ast.Num(1), ast.Num(2)]),
        ast.Return([ast.Binary("add", ast.Name("a"), ast.Name("b"))]),
    ]
    assert run(stmts) == (3,)


def test_local_without_values():
    stmts = [ast.Local(["a", "b"], None), ast.Return([ast.Name("a")])]
    assert run(stmts) == (None,)


def test_if_true_branch():
    stmts = [
        ast.If(
            ast.Binary("gt", ast.Num(5), ast.Num(3)),
            [ast.Return([ast.Num(1)])],
            [],
            [ast.Return([ast.Num(2)])],
        )
    ]
    assert run(stmts) == (1,)


def test_if_else_branch():
    stmts = [
        ast.If(
            ast.Binary("gt", ast.Num(3), ast.Num(5)),
            [ast.Return([ast.Num(1)])],
            [],
            [ast.Return([ast.Num(2)])],
        )
    ]
    assert run(stmts) == (2,)


def test_if_else_if_branch():
    stmts = [
        ast.If(
            ast.Binary("eq", ast.Num(1), ast.Num(2)),
            [ast.Return([ast.Num(1)])],
            [(ast.Binary("eq", ast.Num(2), ast.Num(2)), [ast.Return([ast.Num(2)])])],
            [ast.Return([ast.Num(3)])],
        )
    ]
    assert run(stmts) == (2,)


def test_for_numeric_inclusive_sum():
    stmts = [
        ast.Local(["s"], [ast.Num(0)]),
        ast.ForNumeric(
            "i",
            ast.Num(1),
            ast.Num(5),
            None,
            [ast.Compound(ast.Name("s"), "add", ast.Name("i"))],
        ),
        ast.Return([ast.Name("s")]),
    ]
    assert run(stmts) == (15,)


def test_break_exits_loop():
    stmts = [
        ast.Local(["s"], [ast.Num(0)]),
        ast.ForNumeric(
            "i",
            ast.Num(1),
            ast.Num(10),
            None,
            [
                ast.If(
                    ast.Binary("gt", ast.Name("i"), ast.Num(3)),
                    [ast.Break()],
                    [],
                    None,
                ),
                ast.Compound(ast.Name("s"), "add", ast.Name("i")),
            ],
        ),
        ast.Return([ast.Name("s")]),
    ]
    assert run(stmts) == (6,)


def test_for_numeric_with_step():
    stmts = [
        ast.Local(["s"], [ast.Num(0)]),
        ast.ForNumeric(
            "i",
            ast.Num(1),
            ast.Num(5),
            ast.Num(2),
            [ast.Compound(ast.Name("s"), "add", ast.Name("i"))],
        ),
        ast.Return([ast.Name("s")]),
    ]
    assert run(stmts) == (9,)


def test_while_loop():
    stmts = [
        ast.Local(["i"], [ast.Num(0)]),
        ast.While(
            ast.Binary("lt", ast.Name("i"), ast.Num(3)),
            [ast.Compound(ast.Name("i"), "add", ast.Num(1))],
        ),
        ast.Return([ast.Name("i")]),
    ]
    assert run(stmts) == (3,)


def test_repeat_until():
    stmts = [
        ast.Local(["i"], [ast.Num(0)]),
        ast.Repeat(
            [ast.Compound(ast.Name("i"), "add", ast.Num(1))],
            ast.Binary("eq", ast.Name("i"), ast.Num(3)),
        ),
        ast.Return([ast.Name("i")]),
    ]
    assert run(stmts) == (3,)


def test_do_block_shadows_outer_local():
    stmts = [
        ast.Local(["a"], [ast.Num(1)]),
        ast.Block(
            [
                ast.Local(["a"], [ast.Num(2)]),
                ast.Compound(ast.Name("a"), "add", ast.Num(10)),
            ]
        ),
        ast.Return([ast.Name("a")]),
    ]
    assert run(stmts) == (1,)


def test_do_block_body_uses_its_own_local():
    stmts = [
        ast.Local(["a"], [ast.Num(1)]),
        ast.Block(
            [
                ast.Local(["a"], [ast.Num(2)]),
                ast.Return([ast.Name("a")]),
            ]
        ),
    ]
    assert run(stmts) == (2,)


def test_case_matches_literal():
    stmts = [
        ast.Local(["v"], [ast.Num(2)]),
        ast.Case(
            ast.Name("v"),
            [
                (ast.Num(1), [ast.Return([ast.Str("one")])]),
                (ast.Num(2), [ast.Return([ast.Str("two")])]),
            ],
        ),
    ]
    assert run(stmts) == ("two",)


def test_case_folds_constant_expression():
    stmts = [
        ast.Local(["v"], [ast.Num(6)]),
        ast.Case(
            ast.Name("v"),
            [(ast.Binary("mul", ast.Num(2), ast.Num(3)), [ast.Return([ast.Str("six")])])],
        ),
    ]
    assert run(stmts) == ("six",)


def test_case_default_branch():
    stmts = [
        ast.Local(["v"], [ast.Num(99)]),
        ast.Case(
            ast.Name("v"),
            [
                (ast.Num(1), [ast.Return([ast.Str("one")])]),
                (ast.Name("_"), [ast.Return([ast.Str("other")])]),
            ],
        ),
    ]
    assert run(stmts) == ("other",)


def test_case_rejects_non_constant_label():
    import pytest

    with pytest.raises(ValueError, match="not a constant"):
        generate([ast.Case(ast.Name("x"), [(ast.Name("now"), [ast.Return([ast.Num(1)])])])])


def test_case_rejects_duplicate_label():
    import pytest

    stmts = [
        ast.Case(
            ast.Name("x"),
            [
                (ast.Num(1), [ast.Return([ast.Num(1)])]),
                (ast.Binary("add", ast.Num(0), ast.Num(1)), [ast.Return([ast.Num(2)])]),
            ],
        )
    ]
    with pytest.raises(ValueError, match="duplicate"):
        generate(stmts)


# --- return-value convention -------------------------------------------------


def test_multiple_return():
    stmts = [ast.Return([ast.Num(1), ast.Num(2), ast.Num(3)])]
    assert run(stmts) == (1, 2, 3)


def test_bare_return():
    stmts = [ast.Return([])]
    assert run(stmts) == ()


def test_table_array_round_trip():
    stmts = [ast.Return([ast.Table([(None, ast.Num(10)), (None, ast.Num(20))])])]
    result = run(stmts)
    assert result[0].array == [10, 20]


def test_table_index_round_trip():
    stmts = [
        ast.Return(
            [
                ast.Index(
                    ast.Table([(None, ast.Num(10)), (None, ast.Num(20)), (None, ast.Num(30))]),
                    ast.Num(1),
                )
            ]
        )
    ]
    assert run(stmts) == (10,)


def test_table_attr_round_trip():
    stmts = [
        ast.Return(
            [
                ast.Attr(
                    ast.Table([(ast.Str("a"), ast.Num(1)), (ast.Str("b"), ast.Num(2))]),
                    "a",
                )
            ]
        )
    ]
    assert run(stmts) == (1,)


def test_table_empty_generated_source():
    src = generate([ast.Return([ast.Table([])])])
    assert "table([], {})" in src


def test_table_computed_key_not_implemented():
    import pytest

    with pytest.raises(
        NotImplementedError, match="computed table keys not yet supported"
    ):
        generate([ast.Return([ast.Table([(ast.Num(1), ast.Num(2))])])])


def test_assign_attr_target_round_trip():
    stmts = [
        ast.Assign(ast.Name("t"), ast.Table([])),
        ast.Assign(ast.Attr(ast.Name("t"), "x"), ast.Num(5)),
        ast.Return([ast.Attr(ast.Name("t"), "x")]),
    ]
    assert run(stmts) == (5,)


def test_assign_index_target_round_trip():
    stmts = [
        ast.Local(["t"], [ast.Table([(None, ast.Num(1))])]),
        ast.Assign(
            ast.Index(
                ast.Name("t"),
                ast.Binary("add", ast.Call(ast.Name("size"), [ast.Name("t")]), ast.Num(1)),
            ),
            ast.Num(99),
        ),
        ast.Return([ast.Index(ast.Name("t"), ast.Num(2))]),
    ]
    assert run(stmts) == (99,)


def test_table_generated_source():
    src = generate([ast.Return([ast.Table([(None, ast.Num(1))])])])
    assert "table([1], {})" in src


def test_assign_attr_generated_source():
    src = generate([ast.Assign(ast.Attr(ast.Name("t"), "x"), ast.Num(5))])
    assert "(env.t.x) = 5" in src


# --- rules --------------------------------------------------------------------


def test_rule_trigger_var_matching():
    rule = ast.Rule(
        ast.Binary("eq", ast.Name("a"), ast.Num(5)),
        [
            ast.ExprStmt(ast.Call(ast.Name("wait"), [ast.Num(5)])),
            ast.Return([ast.Binary("mul", ast.Name("a"), ast.Num(3))]),
        ],
    )
    env = FakeEnv({"a": 5})
    func = compile_rule(rule, frozenset({"a"}))
    assert asyncio.run(func(env, None)) == (15,)
    assert env.slept == 5


def test_rule_trigger_var_false_condition():
    rule = ast.Rule(
        ast.Binary("eq", ast.Name("a"), ast.Num(5)),
        [ast.Return([ast.Num(1)])],
    )
    env = FakeEnv({"a": 0})
    func = compile_rule(rule, frozenset({"a"}))
    assert asyncio.run(func(env, None)) is None


def test_rule_event_binding():
    rule = ast.Rule(
        ast.Event("doorEvent", [("door", ast.Str("$name"))]),
        [ast.Return([ast.Name("name")])],
    )
    env = FakeEnv()
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(env, Event("doorEvent", {"door": "front"}))) == ("front",)


def test_rule_event_nonmatching_type():
    rule = ast.Rule(
        ast.Event("doorEvent", [("door", ast.Str("$name"))]),
        [ast.Return([ast.Name("name")])],
    )
    env = FakeEnv()
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(env, Event("other", {"door": "front"}))) is None


def test_rule_event_literal():
    rule = ast.Rule(
        ast.Event("alert", [("level", ast.Str("high"))]),
        [ast.Return([ast.Name("level")])],
    )
    env = FakeEnv()
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(env, Event("alert", {"level": "high"}))) == ("high",)


def test_rule_wait_maps_to_await():
    rule = ast.Rule(
        ast.Binary("eq", ast.Name("a"), ast.Num(5)),
        [ast.ExprStmt(ast.Call(ast.Name("wait"), [ast.Num(5)]))],
    )
    src = generate_rule(rule, frozenset({"a"}))
    assert "await env.sleep(5)" in src


def test_rule_when_and_arrow_forms_identical():
    from eventrunner.compiler.parser import parse_rule

    arrow = parse_rule("a == 5 => return a * 3")
    when = parse_rule("when a == 5 then return a * 3")
    assert arrow == when
    assert generate_rule(arrow, frozenset({"a"})) == generate_rule(when, frozenset({"a"}))


# --- entity properties --------------------------------------------------------


def test_script_property_read():
    stmts = [ast.Return([ast.Property(ast.Name("dim"), "value")])]
    env = FakeEnv(props={"dim": 42})
    assert run(stmts, env) == (42,)


def test_property_non_name_object_is_evaluated():
    # A non-name object (e.g. an index expression) is evaluated in place.
    src = generate([ast.Return([ast.Property(ast.Index(ast.Name("x"), ast.Num(0)), "p")])])
    assert "env.x[0]" in src


def test_property_dotted_entity_id():
    src = generate(
        [ast.Return([ast.Property(ast.Attr(ast.Name("light"), "virtual_device_2"), "isOn")])]
    )
    assert 'env.get_prop("light.virtual_device_2", "isOn")' in src


def test_rule_property_condition_and_action():
    rule = ast.Rule(
        ast.Property(ast.Name("sw"), "isOn"),
        [ast.ExprStmt(ast.Property(ast.Name("sw"), "off"))],
    )
    env = FakeEnv(props={"sw": True})
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(env, None)) is None
    assert env.acts == [("sw", "off")]


def test_rule_property_binary_condition():
    rule = ast.Rule(
        ast.Binary("gt", ast.Property(ast.Name("dim"), "value"), ast.Num(50)),
        [ast.Return([ast.Num(1)])],
    )
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(FakeEnv(props={"dim": 60}), None)) == (1,)
    assert asyncio.run(func(FakeEnv(props={"dim": 10}), None)) is None


def test_rule_property_assignment_action():
    rule = ast.Rule(
        ast.Binary("eq", ast.Name("go"), ast.Num(1)),
        [ast.SetProp(ast.Name("dim"), "value", ast.Num(77))],
    )
    env = FakeEnv(tvars={"go": 1})
    func = compile_rule(rule, frozenset({"go"}))
    assert asyncio.run(func(env, None)) is None
    assert env.sets == [("dim", "value", 77)]


def test_setprop_generated_source():
    rule = ast.Rule(
        ast.Binary("eq", ast.Name("go"), ast.Num(1)),
        [ast.SetProp(ast.Name("dim"), "value", ast.Num(77))],
    )
    src = generate_rule(rule, frozenset({"go"}))
    assert 'env.set_prop(env.dim, "value", 77)' in src


def test_action_generated_source_await():
    rule = ast.Rule(
        ast.Property(ast.Name("sw"), "isOn"),
        [ast.ExprStmt(ast.Property(ast.Name("sw"), "off"))],
    )
    src = generate_rule(rule, frozenset())
    assert 'await env.act(env.sw, "off")' in src


# --- time triggers -----------------------------------------------------------


def test_rule_daily_trigger():
    rule = ast.Rule(
        ast.Daily([ast.Num(25200)]),
        [ast.Return([ast.Num(1)])],
    )
    env = FakeEnv()
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(env, None)) == (1,)
    assert env.daily_calls == [[25200]]


def test_rule_interval_trigger():
    rule = ast.Rule(
        ast.Interval(ast.Num(300)),
        [ast.Return([ast.Num(2)])],
    )
    env = FakeEnv()
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(env, None)) == (2,)
    assert env.interval_calls == [300]


def test_rule_between_guard():
    rule = ast.Rule(
        ast.Between(ast.Num(79200), ast.Num(21600)),
        [ast.Return([ast.Num(3)])],
    )
    env = FakeEnv()
    func = compile_rule(rule, frozenset())
    assert asyncio.run(func(env, None)) == (3,)
    assert env.between_calls == [(79200, 21600)]


def test_daily_generated_source():
    src = generate_rule(ast.Rule(ast.Daily([ast.Num(25200)]), []), frozenset())
    assert "env.daily([25200])" in src


def test_daily_multiple_times_generated_source():
    src = generate_rule(
        ast.Rule(ast.Daily([ast.Num(25200), ast.Num(28800)]), []), frozenset()
    )
    assert "env.daily([25200, 28800])" in src


def test_interval_generated_source():
    src = generate_rule(ast.Rule(ast.Interval(ast.Num(300)), []), frozenset())
    assert "env.interval(300)" in src


def test_between_generated_source():
    src = generate_rule(
        ast.Rule(ast.Between(ast.Num(79200), ast.Num(21600)), []), frozenset()
    )
    assert "env.between(79200, 21600)" in src

