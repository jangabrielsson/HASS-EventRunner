"""``%%include FILE`` — splice sub rule files / libraries into ``rules.es``."""

import pytest

from eventrunner.app import read_rules


def test_include_basic(tmp_path):
    (tmp_path / "lib.es").write_text("door:isOpen => alarm:on\n")
    main = tmp_path / "rules.es"
    main.write_text("%%include lib.es\nmotion:breached => light:on\n")

    parsed = read_rules(main)
    assert parsed.rules == [
        ("door:isOpen => alarm:on", {}),
        ("motion:breached => light:on", {}),
    ]


def test_include_nested_relative(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "inner.es").write_text("sensor:breached => log('x')\n")
    (tmp_path / "lib.es").write_text("%%include sub/inner.es\ndoor:isOpen => alarm:on\n")
    main = tmp_path / "rules.es"
    main.write_text("%%include lib.es\n")

    parsed = read_rules(main)
    assert parsed.rules == [
        ("sensor:breached => log('x')", {}),
        ("door:isOpen => alarm:on", {}),
    ]


def test_include_once(tmp_path):
    # The same file is expanded only once, even if included from several places.
    (tmp_path / "lib.es").write_text("door:isOpen => alarm:on\n")
    main = tmp_path / "rules.es"
    main.write_text("%%include lib.es\n%%include lib.es\n")

    assert read_rules(main).rules == [("door:isOpen => alarm:on", {})]


def test_include_cycle_breaks(tmp_path):
    (tmp_path / "a.es").write_text("%%include b.es\na == 1 => log('a')\n")
    (tmp_path / "b.es").write_text("%%include a.es\nb == 1 => log('b')\n")
    main = tmp_path / "rules.es"
    main.write_text("%%include a.es\n")

    assert read_rules(main).rules == [
        ("b == 1 => log('b')", {}),
        ("a == 1 => log('a')", {}),
    ]


def test_include_missing_file(tmp_path):
    main = tmp_path / "rules.es"
    main.write_text("%%include nope.es\n")
    with pytest.raises(ValueError, match="not found"):
        read_rules(main)


def test_include_missing_path(tmp_path):
    main = tmp_path / "rules.es"
    main.write_text("%%include\n")
    with pytest.raises(ValueError, match="needs a file path"):
        read_rules(main)


def test_include_ignores_file_level_directives(tmp_path):
    # %%clock/%%speed/%%exit in an included file are ignored; the top file's win.
    (tmp_path / "lib.es").write_text("%%speed instant\ndoor:isOpen => alarm:on\n")
    main = tmp_path / "rules.es"
    main.write_text("%%clock 2027-12-20T07:00:00\n%%include lib.es\n")

    parsed = read_rules(main)
    assert parsed.settings == {"clock": "2027-12-20T07:00:00"}
    assert parsed.rules == [("door:isOpen => alarm:on", {})]


def test_include_rule_level_directives(tmp_path):
    # Rule-level directives (%%group, %%start, ...) in an included file apply.
    (tmp_path / "lib.es").write_text("%%group holiday\n@sunset => lights:on\n")
    main = tmp_path / "rules.es"
    main.write_text("%%include lib.es\n")

    assert read_rules(main).rules == [("@sunset => lights:on", {"group": "holiday"})]


def test_include_file_default_is_scoped(tmp_path):
    # A %%%default in an included file applies to that file only, not the parent.
    (tmp_path / "lib.es").write_text("%%%silent\ndoor:isOpen => alarm:on\n")
    main = tmp_path / "rules.es"
    main.write_text("%%include lib.es\nmotion:breached => light:on\n")

    assert read_rules(main).rules == [
        ("door:isOpen => alarm:on", {"verbosity": "silent"}),
        ("motion:breached => light:on", {}),
    ]


def test_include_trailing_comment_and_quotes(tmp_path):
    (tmp_path / "lib.es").write_text("door:isOpen => alarm:on\n")
    main = tmp_path / "rules.es"
    main.write_text("%%include 'lib.es' -- a library\n")

    assert read_rules(main).rules == [("door:isOpen => alarm:on", {})]
