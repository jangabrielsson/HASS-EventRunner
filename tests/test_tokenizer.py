"""Tests for the EventScript tokenizer."""

import pytest

from eventrunner.compiler.tokenizer import TokenizeError, TokenStream, tokenize


def pairs(source):
    """Return ``(type, value)`` pairs, ignoring ``pos``/``text``."""
    return [(t.type, t.value) for t in tokenize(source)]


# --- number / literal folding -------------------------------------------------


def test_time_folding():
    assert pairs("10:30") == [("number", 37800)]
    assert pairs("10:30:05") == [("number", 37805)]


def test_duration_folding():
    assert pairs("5min") == [("number", 300)]
    assert pairs("2h") == [("number", 7200)]
    assert pairs("1d") == [("number", 86400)]
    assert pairs("5sec") == [("number", 5)]


def test_plain_numbers():
    assert pairs("0.5") == [("number", 0.5)]
    assert pairs("42") == [("number", 42)]


# --- identifiers, colon, keywords --------------------------------------------


def test_colon_identifiers():
    assert pairs("motion:breached") == [
        ("identifier", "motion"),
        ("colon", "colon"),
        ("identifier", "breached"),
    ]


def test_when_rule_snippet():
    assert pairs("when motion:breached then light:on") == [
        ("identifier", "when"),
        ("identifier", "motion"),
        ("colon", "colon"),
        ("identifier", "breached"),
        ("then", "then"),
        ("identifier", "light"),
        ("colon", "colon"),
        ("identifier", "on"),
    ]


def test_unicode_identifiers():
    assert pairs("köksö") == [("identifier", "köksö")]
    assert pairs("køkken:isOn") == [
        ("identifier", "køkken"),
        ("colon", "colon"),
        ("identifier", "isOn"),
    ]


def test_identifier_is_nfkc_normalized():
    # U+FB01 LATIN SMALL LIGATURE FI normalizes to two ASCII letters.
    assert pairs("ﬁx") == [("identifier", "fix")]


# --- time triggers ------------------------------------------------------------


def test_between_window():
    assert pairs("10:00..06:00") == [
        ("number", 36000),
        ("betw", "betw"),
        ("number", 21600),
    ]


def test_interval_trigger():
    assert pairs("@@00:05") == [("interv", "interv"), ("number", 300)]


def test_daily_trigger():
    assert pairs("@07:00") == [("daily", "daily"), ("number", 25200)]


# --- events and variable sigils ---------------------------------------------


def test_event():
    assert pairs("#myEvent{x=42}") == [
        ("event", "myEvent"),
        ("lbra", "lbra"),
        ("identifier", "x"),
        ("assign", "assign"),
        ("number", 42),
        ("rbra", "rbra"),
    ]


def test_variable_sigils():
    assert pairs("$foo") == [("gv", "gv"), ("identifier", "foo")]
    assert pairs("$$qv") == [("qv", "qv"), ("identifier", "qv")]
    assert pairs("$$$pv") == [("pv", "pv"), ("identifier", "pv")]


# --- operators ----------------------------------------------------------------


def test_comparison_operators():
    assert pairs("a == b") == [
        ("identifier", "a"),
        ("op", "equal"),
        ("identifier", "b"),
    ]
    assert pairs("a != b") == [
        ("identifier", "a"),
        ("op", "not_equal"),
        ("identifier", "b"),
    ]
    assert pairs("a ~= b") == [
        ("identifier", "a"),
        ("op", "not_equal"),
        ("identifier", "b"),
    ]


def test_string_concat():
    assert pairs("s ++ ':' ++ v") == [
        ("identifier", "s"),
        ("conc", "conc"),
        ("string", ":"),
        ("conc", "conc"),
        ("identifier", "v"),
    ]


def test_incvar():
    assert pairs("x += 1") == [
        ("identifier", "x"),
        ("incvar", "plus"),
        ("number", 1),
    ]


def test_nilco():
    assert pairs("a ?? 7") == [
        ("identifier", "a"),
        ("op", "nilco"),
        ("number", 7),
    ]


def test_lambda():
    assert pairs("x -> x * 2") == [
        ("identifier", "x"),
        ("lambda_arrow", "lambda_arrow"),
        ("identifier", "x"),
        ("op", "multiply"),
        ("number", 2),
    ]


# --- comments, whitespace, strings ------------------------------------------


def test_comment_skipping():
    assert pairs("1 -- hi\n2") == [("number", 1), ("number", 2)]


def test_strings():
    assert pairs("'hello'") == [("string", "hello")]
    assert pairs('"hello"') == [("string", "hello")]


# --- positions ----------------------------------------------------------------


def test_positions():
    tokens = tokenize("a + 1")
    assert tokens[0].pos == 0
    assert tokens[1].pos == 2
    assert tokens[2].pos == 4
    assert tokens[0].text == "a"
    assert tokens[1].text == "+"


# --- errors --------------------------------------------------------------------


def test_bad_time_literal():
    with pytest.raises(TokenizeError) as excinfo:
        tokenize("1:30")
    assert "HH:MM" in excinfo.value.message


def test_daily_alone_is_fine():
    assert pairs("@") == [("daily", "daily")]


def test_unexpected_character():
    with pytest.raises(TokenizeError) as excinfo:
        tokenize("~")
    assert excinfo.value.pos == 0
    assert "Unexpected character" in excinfo.value.message


def test_tokenize_error_renders_line_col_and_caret():
    with pytest.raises(TokenizeError) as excinfo:
        tokenize("a = 1\nb = ~\n")
    text = str(excinfo.value)
    assert "2:" in text
    assert "b = ~" in text
    assert "^" in text


# --- TokenStream ----------------------------------------------------------------


def test_stream_peek_and_next():
    stream = TokenStream(tokenize("a + 1"))
    assert stream.peek() is not None
    assert stream.peek().type == "identifier"
    assert stream.peek(2).type == "op"
    assert stream.peek(3).type == "number"
    assert stream.peek(4) is None

    assert stream.next().value == "a"
    assert stream.next().value == "plus"
    assert stream.next().value == 1
    assert stream.next() is None
    assert stream.next() is None


def test_stream_match_expect_save_restore():
    stream = TokenStream(tokenize("a + 1"))
    assert stream.match("identifier").value == "a"
    snapshot = stream.save()
    assert stream.expect("op").value == "plus"
    stream.restore(snapshot)
    assert stream.match("op").value == "plus"
    assert stream.expect("number").value == 1
    assert stream.peek() is None


def test_stream_expect_mismatch():
    stream = TokenStream(tokenize("a"))
    with pytest.raises(TokenizeError) as excinfo:
        stream.expect("number")
    assert "number" in excinfo.value.message
    assert "identifier" in excinfo.value.message


def test_stream_expect_end_of_input():
    stream = TokenStream(tokenize("a"))
    stream.next()
    with pytest.raises(TokenizeError) as excinfo:
        stream.expect("op")
    assert "end of input" in excinfo.value.message
