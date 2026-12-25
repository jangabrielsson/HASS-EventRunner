"""Tests for the EventScript parser."""

import pytest

from eventrunner.compiler import ast
from eventrunner.compiler.parser import ParseError, parse, parse_rule


def test_return_arithmetic_precedence():
    assert parse("return 1 + 2 * 3") == [
        ast.Return(
            [ast.Binary("add", ast.Num(1), ast.Binary("mul", ast.Num(2), ast.Num(3)))]
        )
    ]


def test_power_is_right_associative():
    assert parse("return 2 ^ 3 ^ 2") == [
        ast.Return(
            [ast.Binary("pow", ast.Num(2), ast.Binary("pow", ast.Num(3), ast.Num(2)))]
        )
    ]


def test_and_of_two_comparisons():
    assert parse("return 5 > 3 & x < 10") == [
        ast.Return(
            [
                ast.Binary(
                    "and",
                    ast.Binary("gt", ast.Num(5), ast.Num(3)),
                    ast.Binary("lt", ast.Name("x"), ast.Num(10)),
                )
            ]
        )
    ]


def test_assignment_compound_and_return():
    assert parse("x = 5; x += 3; return x") == [
        ast.Assign(ast.Name("x"), ast.Num(5)),
        ast.Compound(ast.Name("x"), "add", ast.Num(3)),
        ast.Return([ast.Name("x")]),
    ]


def test_local_with_values():
    assert parse("local a, b = 1, 2") == [
        ast.Local(["a", "b"], [ast.Num(1), ast.Num(2)])
    ]


def test_local_without_values():
    assert parse("local x") == [ast.Local(["x"], None)]


def test_trigger_var_declaration():
    assert parse("triggerVar a, b") == [ast.TriggerVar(["a", "b"])]
    assert parse("triggerVar pump") == [ast.TriggerVar(["pump"])]


def test_if_with_else_body():
    assert parse("if 5 > 3 then return 1 else return 2 end") == [
        ast.If(
            ast.Binary("gt", ast.Num(5), ast.Num(3)),
            [ast.Return([ast.Num(1)])],
            [],
            [ast.Return([ast.Num(2)])],
        )
    ]


def test_for_numeric_without_step():
    assert parse("for i=1,5 do s=s+1 end") == [
        ast.ForNumeric(
            "i",
            ast.Num(1),
            ast.Num(5),
            None,
            [ast.Assign(ast.Name("s"), ast.Binary("add", ast.Name("s"), ast.Num(1)))],
        )
    ]


def test_break_statement():
    assert parse("for i=1,5 do break end") == [
        ast.ForNumeric("i", ast.Num(1), ast.Num(5), None, [ast.Break()])
    ]


def test_case_statement():
    assert parse("case x || 1 >> return 10 || 2*3 >> return 20 || _ >> return 30 end") == [
        ast.Case(
            ast.Name("x"),
            [
                (ast.Num(1), [ast.Return([ast.Num(10)])]),
                (
                    ast.Binary("mul", ast.Num(2), ast.Num(3)),
                    [ast.Return([ast.Num(20)])],
                ),
                (ast.Name("_"), [ast.Return([ast.Num(30)])]),
            ],
        )
    ]


def test_for_numeric_with_step():
    assert parse("for i=1,5,2 do s=s+i end") == [
        ast.ForNumeric(
            "i",
            ast.Num(1),
            ast.Num(5),
            ast.Num(2),
            [ast.Assign(ast.Name("s"), ast.Binary("add", ast.Name("s"), ast.Name("i")))],
        )
    ]


def test_while_loop():
    assert parse("while i < 3 do i=i+1 end") == [
        ast.While(
            ast.Binary("lt", ast.Name("i"), ast.Num(3)),
            [ast.Assign(ast.Name("i"), ast.Binary("add", ast.Name("i"), ast.Num(1)))],
        )
    ]


def test_repeat_loop():
    assert parse("repeat i=i+1 until i == 3") == [
        ast.Repeat(
            [ast.Assign(ast.Name("i"), ast.Binary("add", ast.Name("i"), ast.Num(1)))],
            ast.Binary("eq", ast.Name("i"), ast.Num(3)),
        )
    ]


def test_nilco():
    assert parse("return nil ?? 42") == [
        ast.Return([ast.Binary("nilco", ast.Nil(), ast.Num(42))])
    ]


def test_unary_not():
    assert parse("return !true") == [
        ast.Return([ast.Unary("not", ast.Bool(True))])
    ]


def test_unary_neg():
    assert parse("return -5") == [ast.Return([ast.Unary("neg", ast.Num(5))])]


def test_parenthesized_overrides_precedence():
    assert parse("return (1 + 2) * 3") == [
        ast.Return(
            [ast.Binary("mul", ast.Binary("add", ast.Num(1), ast.Num(2)), ast.Num(3))]
        )
    ]


def test_time_literals_are_folded():
    assert parse("return 10:00 + 00:30") == [
        ast.Return([ast.Binary("add", ast.Num(36000), ast.Num(1800))])
    ]


def test_string_concat():
    assert parse('return "a" ++ "b"') == [
        ast.Return([ast.Binary("concat", ast.Str("a"), ast.Str("b"))])
    ]


def test_bare_return_is_empty():
    assert parse("return") == [ast.Return([])]


def test_bare_call_statement():
    assert parse("log('hi')") == [
        ast.ExprStmt(ast.Call(ast.Name("log"), [ast.Str("hi")]))
    ]


# --- errors -------------------------------------------------------------------


def test_parse_error_renders_line_col_and_caret():
    with pytest.raises(ParseError) as excinfo:
        parse("light:on\nlight:off =\n")
    text = str(excinfo.value)
    assert "2:" in text
    assert "light:off =" in text
    assert "^" in text


def test_extra_expression_after_return_is_an_error():
    with pytest.raises(ParseError):
        parse("return 1 2")


def test_bare_identifier_is_an_error():
    with pytest.raises(ParseError):
        parse("x 5")


def test_when_rule_is_an_error():
    with pytest.raises(ParseError):
        parse("when a then b")


def test_iterator_for_loop():
    assert parse("for _,v in ipairs({1}) do end") == [
        ast.ForIn(
            ["_", "v"],
            ast.Call(ast.Name("ipairs"), [ast.Table([(None, ast.Num(1))])]),
            [],
        )
    ]


# --- rules --------------------------------------------------------------------


def test_rule_arrow_binary_condition():
    assert parse_rule("a == 5 => return a") == ast.Rule(
        ast.Binary("eq", ast.Name("a"), ast.Num(5)),
        [ast.Return([ast.Name("a")])],
    )


def test_rule_when_then_form():
    assert parse_rule("when d == 1 then return 42") == ast.Rule(
        ast.Binary("eq", ast.Name("d"), ast.Num(1)),
        [ast.Return([ast.Num(42)])],
    )


def test_rule_bare_event_condition():
    assert parse_rule("#testEvent => return 'handled'") == ast.Rule(
        ast.Event("testEvent", []),
        [ast.Return([ast.Str("handled")])],
    )


def test_rule_event_with_string_field():
    assert parse_rule("#alert{level='high'} => return level") == ast.Rule(
        ast.Event("alert", [("level", ast.Str("high"))]),
        [ast.Return([ast.Name("level")])],
    )


def test_rule_event_with_dollar_value():
    assert parse_rule("#doorEvent{door='$name'} => return name") == ast.Rule(
        ast.Event("doorEvent", [("door", ast.Str("$name"))]),
        [ast.Return([ast.Name("name")])],
    )


def test_rule_event_no_braces():
    assert parse_rule("#alert => return 1") == ast.Rule(
        ast.Event("alert", []),
        [ast.Return([ast.Num(1)])],
    )


def test_rule_action_with_call_and_return():
    assert parse_rule("#alert{level='high'} => wait(5); return level") == ast.Rule(
        ast.Event("alert", [("level", ast.Str("high"))]),
        [
            ast.ExprStmt(ast.Call(ast.Name("wait"), [ast.Num(5)])),
            ast.Return([ast.Name("level")]),
        ],
    )


def test_event_atom_empty_braces_and_trailing_comma():
    assert parse("return #ev{}") == [ast.Return([ast.Event("ev", [])])]
    assert parse("return #ev{a=1,}") == [
        ast.Return([ast.Event("ev", [("a", ast.Num(1))])])
    ]


def test_when_is_ordinary_identifier_in_scripts():
    assert parse("when = 5; return when") == [
        ast.Assign(ast.Name("when"), ast.Num(5)),
        ast.Return([ast.Name("when")]),
    ]


# --- rule errors ---------------------------------------------------------------


def test_rule_when_equals_is_not_a_rule():
    with pytest.raises(ParseError):
        parse_rule("when = 5")


def test_rule_then_without_when_is_an_error():
    with pytest.raises(ParseError):
        parse_rule("a == 5 then b")


def test_rule_event_field_missing_key_is_an_error():
    with pytest.raises(ParseError):
        parse_rule("#foo{=1} => x")


def test_rule_script_is_not_a_rule():
    with pytest.raises(ParseError):
        parse_rule("return 1")


# --- entity properties ---------------------------------------------------------


def test_return_property_read():
    assert parse("return sw:isOn") == [
        ast.Return([ast.Property(ast.Name("sw"), "isOn")])
    ]


def test_property_action_statement():
    assert parse("sw:on; return 1") == [
        ast.ExprStmt(ast.Property(ast.Name("sw"), "on")),
        ast.Return([ast.Num(1)]),
    ]


def test_property_assignment():
    assert parse("dim:value = 42") == [
        ast.SetProp(ast.Name("dim"), "value", ast.Num(42))
    ]


def test_property_assignment_expression_and_read():
    assert parse("dim:value = 3 + 7; return dim:value") == [
        ast.SetProp(
            ast.Name("dim"),
            "value",
            ast.Binary("add", ast.Num(3), ast.Num(7)),
        ),
        ast.Return([ast.Property(ast.Name("dim"), "value")]),
    ]


def test_property_composes_with_binary_operator():
    assert parse("return dim:value > 50") == [
        ast.Return(
            [ast.Binary("gt", ast.Property(ast.Name("dim"), "value"), ast.Num(50))]
        )
    ]


def test_rule_property_condition_and_action():
    assert parse_rule("sw:isOn => sw:off") == ast.Rule(
        ast.Property(ast.Name("sw"), "isOn"),
        [ast.ExprStmt(ast.Property(ast.Name("sw"), "off"))],
    )


def test_rule_property_binary_condition():
    assert parse_rule("dim:value > 50 => return 1") == ast.Rule(
        ast.Binary("gt", ast.Property(ast.Name("dim"), "value"), ast.Num(50)),
        [ast.Return([ast.Num(1)])],
    )


def test_rule_property_condition_return():
    assert parse_rule("sens:breached => return 1") == ast.Rule(
        ast.Property(ast.Name("sens"), "breached"),
        [ast.Return([ast.Num(1)])],
    )


def test_rule_property_assignment_action():
    assert parse_rule("go == 1 => dim:value = 77") == ast.Rule(
        ast.Binary("eq", ast.Name("go"), ast.Num(1)),
        [ast.SetProp(ast.Name("dim"), "value", ast.Num(77))],
    )


def test_rule_when_then_property():
    assert parse_rule("when motion:breached then light:on") == ast.Rule(
        ast.Property(ast.Name("motion"), "breached"),
        [ast.ExprStmt(ast.Property(ast.Name("light"), "on"))],
    )


# --- time triggers -------------------------------------------------------------


def test_daily_trigger():
    assert parse("return @07:00") == [ast.Return([ast.Daily([ast.Num(25200)])])]


def test_daily_trigger_list():
    assert parse("return @{07:00, 19:00}") == [
        ast.Return([ast.Daily([ast.Num(25200), ast.Num(68400)])])
    ]


def test_interval_trigger():
    assert parse("return @@00:05") == [ast.Return([ast.Interval(ast.Num(300))])]


def test_interval_trigger_aligned_minus():
    assert parse("return @@-00:05") == [ast.Return([ast.Interval(ast.Num(300))])]


def test_between_window():
    assert parse("return 22:00..06:00") == [
        ast.Return([ast.Between(ast.Num(79200), ast.Num(21600))])
    ]


def test_rule_daily_trigger():
    assert parse_rule("@07:00 => return 1") == ast.Rule(
        ast.Daily([ast.Num(25200)]),
        [ast.Return([ast.Num(1)])],
    )


def test_rule_interval_trigger():
    assert parse_rule("@@00:05 => return 1") == ast.Rule(
        ast.Interval(ast.Num(300)),
        [ast.Return([ast.Num(1)])],
    )


def test_rule_between_guard_binds_tighter_than_and():
    assert parse_rule("22:00..06:00 & x == 1 => return 1") == ast.Rule(
        ast.Binary(
            "and",
            ast.Between(ast.Num(79200), ast.Num(21600)),
            ast.Binary("eq", ast.Name("x"), ast.Num(1)),
        ),
        [ast.Return([ast.Num(1)])],
    )


# --- tables, dot access, and indexing -------------------------------------------


def test_table_index_expression():
    assert parse("return {10, 20, 30}[1]") == [
        ast.Return(
            [
                ast.Index(
                    ast.Table(
                        [
                            (None, ast.Num(10)),
                            (None, ast.Num(20)),
                            (None, ast.Num(30)),
                        ]
                    ),
                    ast.Num(1),
                )
            ]
        )
    ]


def test_table_string_key_attr_access():
    assert parse("return {a=1, b=2}.a") == [
        ast.Return(
            [
                ast.Attr(
                    ast.Table(
                        [(ast.Str('a'), ast.Num(1)), (ast.Str('b'), ast.Num(2))]
                    ),
                    'a',
                )
            ]
        )
    ]


def test_table_string_key_index_access():
    assert parse("return {a=1, b=2}['b']") == [
        ast.Return(
            [
                ast.Index(
                    ast.Table(
                        [(ast.Str('a'), ast.Num(1)), (ast.Str('b'), ast.Num(2))]
                    ),
                    ast.Str('b'),
                )
            ]
        )
    ]


def test_table_field_assignment():
    assert parse("local t = {}; t.x = 5; return t.x") == [
        ast.Local(['t'], [ast.Table([])]),
        ast.Assign(ast.Attr(ast.Name('t'), 'x'), ast.Num(5)),
        ast.Return([ast.Attr(ast.Name('t'), 'x')]),
    ]


def test_nested_table_attr_access():
    assert parse("return {a={b=3}}.a.b") == [
        ast.Return(
            [
                ast.Attr(
                    ast.Attr(
                        ast.Table(
                            [
                                (
                                    ast.Str('a'),
                                    ast.Table([(ast.Str('b'), ast.Num(3))]),
                                )
                            ]
                        ),
                        'a',
                    ),
                    'b',
                )
            ]
        )
    ]


def test_index_assignment():
    stmts = parse("local t = {1}; t[size(t)+1] = 99; return t[2]")
    assert stmts[0] == ast.Local(['t'], [ast.Table([(None, ast.Num(1))])])
    assert stmts[1] == ast.Assign(
        ast.Index(
            ast.Name('t'),
            ast.Binary(
                'add',
                ast.Call(ast.Name('size'), [ast.Name('t')]),
                ast.Num(1),
            ),
        ),
        ast.Num(99),
    )
    assert stmts[2] == ast.Return([ast.Index(ast.Name('t'), ast.Num(2))])


def test_attr_call():
    assert parse("return math.floor(3.9)") == [
        ast.Return([ast.Call(ast.Attr(ast.Name('math'), 'floor'), [ast.Num(3.9)])])
    ]


def test_table_literal():
    assert parse("return {1,2,3}") == [
        ast.Return(
            [ast.Table([(None, ast.Num(1)), (None, ast.Num(2)), (None, ast.Num(3))])]
        )
    ]


def test_empty_table_literal():
    assert parse("return {}") == [ast.Return([ast.Table([])])]


def test_attr_call_with_multiple_args():
    assert parse("return math.max(3, 7, 2)") == [
        ast.Return(
            [
                ast.Call(
                    ast.Attr(ast.Name('math'), 'max'),
                    [ast.Num(3), ast.Num(7), ast.Num(2)],
                )
            ]
        )
    ]
