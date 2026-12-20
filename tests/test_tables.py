"""Table tests, ported from EventRunner7's ``test/expr/tables.lua``."""

import pytest

from eventrunner.engine import Evaluator


@pytest.fixture
def er():
    return Evaluator()


def test_table_length(er):
    assert er.eval("local t = {1,2,3}; return size(t)") == 3


def test_array_indexing(er):
    assert er.eval("return {10, 20, 30}[1]") == 10
    assert er.eval("return {10, 20, 30}[2]") == 20
    assert er.eval("return {10, 20, 30}[3]") == 30


def test_dict_access(er):
    assert er.eval("return {a=1, b=2}.a") == 1
    assert er.eval("return {a=1, b=2}.b") == 2
    assert er.eval("return {a=1, b=2}['b']") == 2


def test_dict_set_then_get(er):
    assert er.eval("local t = {}; t.x = 5; return t.x") == 5


def test_nested_dot_access(er):
    assert er.eval("return {a={b=3}}.a.b") == 3


def test_update_field(er):
    assert er.eval("local t = {x=1}; t.x = 99; return t.x") == 99


def test_append_via_size(er):
    assert er.eval("local t = {1}; t[size(t)+1] = 99; return t[2]") == 99
