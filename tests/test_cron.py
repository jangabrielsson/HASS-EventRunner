"""Cron guard tests (port of ER7's dateTest)."""

from datetime import date

from eventrunner.cron import date_test


def _now(y: int, m: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> float:
    days = (date(y, m, d) - date(1970, 1, 1)).days
    return days * 86400 + hh * 3600 + mm * 60 + ss


def test_wday_names():
    f = date_test("* * * * fri-sat")
    assert f(_now(2024, 6, 21, 12, 0)) is True   # Friday
    assert f(_now(2024, 6, 22, 12, 0)) is True   # Saturday
    assert f(_now(2024, 6, 23, 12, 0)) is False  # Sunday
    assert f(_now(2024, 6, 20, 12, 0)) is False  # Thursday


def test_hour_range_and_list():
    f = date_test("* 8-17 * * *")
    assert f(_now(2024, 6, 21, 8, 0)) is True
    assert f(_now(2024, 6, 21, 17, 59)) is True
    assert f(_now(2024, 6, 21, 18, 0)) is False
    assert f(_now(2024, 6, 21, 7, 59)) is False

    g = date_test("0 8,12,16 * * *")
    assert g(_now(2024, 6, 21, 8, 0)) is True
    assert g(_now(2024, 6, 21, 12, 0)) is True
    assert g(_now(2024, 6, 21, 9, 0)) is False


def test_month_names_and_day():
    assert date_test("* * * jan-feb *")(_now(2024, 1, 15)) is True
    assert date_test("* * * jan-feb *")(_now(2024, 3, 15)) is False
    assert date_test("* * 1,3,5 * *")(_now(2024, 6, 5)) is True
    assert date_test("* * 1,3,5 * *")(_now(2024, 6, 2)) is False


def test_step():
    f = date_test("0-59/15 * * * *")  # minutes 0,15,30,45
    assert f(_now(2024, 6, 21, 0, 0)) is True
    assert f(_now(2024, 6, 21, 0, 15)) is True
    assert f(_now(2024, 6, 21, 0, 45)) is True
    assert f(_now(2024, 6, 21, 0, 10)) is False


def test_wrapping_range():
    f = date_test("* 22-2 * * *")  # hours 22,23,0,1,2
    assert f(_now(2024, 6, 21, 22, 0)) is True
    assert f(_now(2024, 6, 21, 23, 0)) is True
    assert f(_now(2024, 6, 21, 0, 0)) is True
    assert f(_now(2024, 6, 21, 2, 0)) is True
    assert f(_now(2024, 6, 21, 3, 0)) is False


def test_last_day():
    f = date_test("* * last * *")
    assert f(_now(2024, 1, 31)) is True    # Jan has 31 days
    assert f(_now(2024, 1, 30)) is False
    assert f(_now(2024, 2, 29)) is True    # 2024 is a leap year
    assert f(_now(2024, 2, 28)) is False


def test_last_week_range():
    # lastw-last = the last week of the month (last-6 .. last).
    f = date_test("* * lastw-last * *")
    # Feb 2024 is a leap year: 29 days -> lastw = 23, last = 29.
    assert f(_now(2024, 2, 22)) is False
    assert f(_now(2024, 2, 23)) is True
    assert f(_now(2024, 2, 29)) is True
    # Jan 2024 has 31 days -> lastw = 25, last = 31.
    assert f(_now(2024, 1, 24)) is False
    assert f(_now(2024, 1, 25)) is True
    assert f(_now(2024, 1, 31)) is True


def test_lastw_day():
    f = date_test("* * lastw * *")
    assert f(_now(2024, 2, 23)) is True    # 29 - 6
    assert f(_now(2024, 2, 24)) is False


def test_missing_fields_default_to_any():
    assert date_test("0 12")(_now(2024, 6, 21, 12, 0)) is True
    assert date_test("0 12")(_now(2024, 6, 21, 13, 0)) is False
