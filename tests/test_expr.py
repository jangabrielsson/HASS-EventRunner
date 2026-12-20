"""End-to-end expression tests, ported from EventRunner7's ``test/expr`` suite.

This is a first slice: arithmetic, comparison, logical, variables, control
(if/for/while/repeat), and time arithmetic. Deferred slices (tables, built-in
functions, devices, globals, lambdas, list comprehensions, ``case``, iterator
loops) come next and are noted at the bottom.
"""

import pytest

from eventrunner.engine import Evaluator


@pytest.fixture
def er():
    return Evaluator()


# --- arithmetic -------------------------------------------------------------

def test_arithmetic_operators(er):
    assert er.eval("return 3 + 4") == 7
    assert er.eval("return 10 - 3") == 7
    assert er.eval("return 3 * 4") == 12
    assert er.eval("return 20 / 5") == 4       # float, == 4
    assert er.eval("return 10 % 3") == 1
    assert er.eval("return 2 ^ 3") == 8
    assert er.eval("return -5") == -5


def test_arithmetic_precedence(er):
    assert er.eval("return 2 + 3 * 4") == 14
    assert er.eval("return (2 + 3) * 4") == 20
    assert er.eval("return 10 / 2 + 3") == 8
    assert er.eval("return 2 ^ 3 ^ 2") == 512  # right-associative


def test_arithmetic_variables(er):
    assert er.eval("x = 5; y = 3; return x + y") == 8
    assert er.eval("x = 10; y = 4; return x - y") == 6
    assert er.eval("x = 6; y = 7; return x * y") == 42
    assert er.eval("x = 20; y = 4; return x / y") == 5
    assert er.eval("x = 17; y = 5; return x % y") == 2
    assert er.eval("x = 2; y = 3; return x ^ y") == 8
    assert er.eval("a = 2; b = 3; c = 4; return a + b * c") == 14


# --- comparison -------------------------------------------------------------

def test_comparison_operators(er):
    assert er.eval("return 5 == 5") is True
    assert er.eval("return 5 == 3") is False
    assert er.eval("return 5 ~= 3") is True
    assert er.eval("return 5 ~= 5") is False
    assert er.eval("return 5 != 3") is True
    assert er.eval("return 3 < 5") is True
    assert er.eval("return 5 < 3") is False
    assert er.eval("return 5 > 3") is True
    assert er.eval("return 3 > 5") is False
    assert er.eval("return 5 <= 5") is True
    assert er.eval("return 5 <= 3") is False
    assert er.eval("return 5 >= 5") is True
    assert er.eval("return 3 >= 5") is False


def test_comparison_strings_and_nil(er):
    assert er.eval('return "abc" == "abc"') is True
    assert er.eval('return "abc" ~= "def"') is True
    assert er.eval("return nil == nil") is True
    assert er.eval("return nil ~= false") is True


def test_comparison_variables(er):
    assert er.eval("x = 5; y = 5; return x == y") is True
    assert er.eval("x = 5; y = 3; return x == y") is False
    assert er.eval("x = 5; y = 3; return x ~= y") is True
    assert er.eval("x = 5; y = 3; return x != y") is True
    assert er.eval("x = 3; y = 7; return x < y") is True
    assert er.eval("x = 7; y = 3; return x > y") is True
    assert er.eval("x = 5; y = 5; return x <= y") is True
    assert er.eval("x = 5; y = 5; return x >= y") is True
    assert er.eval("x = 10; return x > 5") is True
    assert er.eval("x = 3; return x < 5") is True
    assert er.eval("x = 5; return x == 5") is True
    assert er.eval("x = 5; return x > 3 & x < 10") is True


# --- logical ----------------------------------------------------------------

def test_logical(er):
    assert er.eval("return true & true") is True
    assert er.eval("return true & false") is False
    assert er.eval("return false & true") is False
    assert er.eval("return false & false") is False
    assert er.eval("return true | true") is True
    assert er.eval("return true | false") is True
    assert er.eval("return false | true") is True
    assert er.eval("return false | false") is False
    assert er.eval("return !true") is False
    assert er.eval("return !false") is True
    assert er.eval("return !!true") is True
    assert er.eval("return !(5 > 3)") is False
    assert er.eval("return 5 > 3 & 2 < 4") is True
    assert er.eval("return false | 5 > 3") is True


# --- variables --------------------------------------------------------------

def test_assignment(er):
    assert er.eval("x = 42; return x") == 42
    assert er.eval("x = 10; x = x + 5; return x") == 15
    assert er.eval("x = 3; y = x * 2; return y") == 6


def test_compound_assignment(er):
    assert er.eval("x = 10; x += 5; return x") == 15
    assert er.eval("x = 10; x -= 3; return x") == 7
    assert er.eval("x = 4; x *= 3; return x") == 12
    assert er.eval("x = 20; x /= 4; return x") == 5


def test_local(er):
    assert er.eval("local x = 5; return x") == 5
    assert er.eval("x = 1; local x = 2; return x") == 2


def test_coalesce(er):
    assert er.eval("return nil ?? 42") == 42
    assert er.eval("return 7 ?? 42") == 7
    assert er.eval("x = nil; return x ?? 99") == 99


def test_multiple_return(er):
    assert er.eval("return 1, 2, 3") == 1  # first value


# --- control ----------------------------------------------------------------

def test_if(er):
    assert er.eval("if 5 > 3 then return 1 else return 2 end") == 1
    assert er.eval("if 5 < 3 then return 1 else return 2 end") == 2
    assert er.eval("if 5 < 3 then return 1 elseif 5 > 3 then return 2 else return 3 end") == 2
    assert er.eval("x = 0; if true then x = 1 end; return x") == 1


def test_for_numeric(er):
    assert er.eval("local s=0; for i=1,5 do s=s+1 end; return s") == 5
    assert er.eval("local s=0; for i=1,5,2 do s=s+i end; return s") == 9  # 1+3+5


def test_while(er):
    assert er.eval("local i=0; while i < 3 do i=i+1 end; return i") == 3


def test_repeat_until(er):
    assert er.eval("local i=0; repeat i=i+1 until i == 3; return i") == 3


# --- time arithmetic --------------------------------------------------------

def test_time_arithmetic(er):
    assert er.eval("return 10:00 + 00:30") == 37800      # 10.5h in seconds
    assert er.eval("return 5min + 30s") == 330
    assert er.eval("return 2h + 2hr + 1d") == 100800     # 28h
    assert er.eval("return 12:00 - 10:00") == 7200       # 2h
