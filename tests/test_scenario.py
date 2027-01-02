"""Tests for the declarative offline scenario runner (ADR 0007)."""

from pathlib import Path

from eventrunner import cli


def _write(tmp_path, rules_text: str, scenario_text: str) -> str:
    (tmp_path / "rules.es").write_text(rules_text)
    scenario = tmp_path / "scenario.toml"
    scenario.write_text(scenario_text)
    return str(scenario)


def test_scenario_weekend_schedule(tmp_path, capsys):
    rules = (
        "@17:00 & wday('fri') => 'light.kitchen':on\n"
        "@09:00 & wday('sat') => 'light.kitchen':off\n"
    )
    scenario = (
        '[meta]\n'
        'clock = "2027-01-08T16:59:00"\n'
        'rules = "rules.es"\n\n'
        "[[step]]\n"
        'advance = "2min"\n'
        'expect = ["\'light.kitchen\':isOn"]\n\n'
        "[[step]]\n"
        'advance = "16h"\n'
        'expect = ["\'light.kitchen\':isOff"]\n'
        'expect_not = ["\'light.kitchen\':isOn"]\n'
    )
    path = _write(tmp_path, rules, scenario)
    assert cli.main(["scenario", path]) == 0
    out, _ = capsys.readouterr()
    assert out.strip() == "ok"


def test_scenario_failure_reports_actual(tmp_path, capsys):
    rules = "@17:00 & wday('fri') => 'light.kitchen':on\n"
    scenario = (
        '[meta]\n'
        'clock = "2027-01-08T16:59:00"\n'
        'rules = "rules.es"\n\n'
        "[[step]]\n"
        'expect = ["\'light.kitchen\':isOn"]\n'
    )
    path = _write(tmp_path, rules, scenario)
    assert cli.main(["scenario", path]) == 1
    out, err = capsys.readouterr()
    assert "FAIL:" in err
    assert "expected true" in err


def test_scenario_event_chain(tmp_path, capsys):
    rules = (
        "#mode{value='vacation'} => $mode = 'vacation'\n"
        "@13:01 => post(#mode{value='vacation'})\n"
        "@14:00 & $mode == 'vacation' => $observed = true\n"
    )
    scenario = (
        '[meta]\n'
        'clock = "2027-01-04T13:00:00"\n'
        'rules = "rules.es"\n\n'
        "[[step]]\n"
        "post = \"#mode{value='vacation'}\"\n"
        "expect = [\"$mode == 'vacation'\"]\n\n"
        "[[step]]\n"
        'advance = "2h"\n'
        "expect = [\"$observed == true\"]\n"
    )
    path = _write(tmp_path, rules, scenario)
    assert cli.main(["scenario", path]) == 0
    out, _ = capsys.readouterr()
    assert out.strip() == "ok"


def test_scenario_timezone_solar(tmp_path, capsys):
    rules = "@sunset => $solar = true\n"
    scenario = (
        '[meta]\n'
        'clock = "2027-06-20T00:00:00"\n'
        'timezone = "Europe/Stockholm"\n'
        'rules = "rules.es"\n'
        'latitude = 59.33\n'
        'longitude = 18.06\n\n'
        "[[step]]\n"
        'advance = "24h"\n'
        'expect = ["$solar == true", "n/sunset % 86400 > 70000"]\n'
    )
    path = _write(tmp_path, rules, scenario)
    assert cli.main(["scenario", path]) == 0
    out, _ = capsys.readouterr()
    assert out.strip() == "ok"


def test_scenario_dst_boundary_shifts_sunset(tmp_path, capsys):
    # Europe/Stockholm springs forward 2027-03-28; local sunset jumps ~1h while
    # the daily seasonal drift is only a few minutes.
    rules = ""
    scenario = (
        '[meta]\n'
        'clock = "2027-03-27T12:00:00"\n'
        'timezone = "Europe/Stockholm"\n'
        'rules = "rules.es"\n'
        'latitude = 59.33\n'
        'longitude = 18.06\n\n'
        "[[step]]\n"
        'eval = "$before = n/sunset % 86400"\n\n'
        "[[step]]\n"
        'advance = "2d"\n'
        'eval = "$after = n/sunset % 86400"\n'
        'expect = ["$after > $before + 3000"]\n'
    )
    path = _write(tmp_path, rules, scenario)
    assert cli.main(["scenario", path]) == 0
    out, _ = capsys.readouterr()
    assert out.strip() == "ok"
