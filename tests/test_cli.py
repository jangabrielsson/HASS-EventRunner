"""CLI command tests: exit status for ``eventrunner compile``, logging split."""

import argparse
import json
import logging
import re
from pathlib import Path

import pytest

from eventrunner import cli


def test_compile_returns_zero_on_success(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("motion:breached => light:on\n")
    assert cli.cmd_compile(argparse.Namespace(file=str(f))) == 0


def test_compile_returns_nonzero_on_error(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("x =\n")
    assert cli.cmd_compile(argparse.Namespace(file=str(f))) == 1


def test_compile_error_points_at_offending_token(tmp_path, capsys):
    f = tmp_path / "rules.es"
    f.write_text("@17:00 => wait(\n")
    assert cli.cmd_compile(argparse.Namespace(file=str(f))) == 1
    out, _ = capsys.readouterr()
    match = re.search(r"ERROR: (\d+):(\d+):", out)
    assert match is not None, out
    assert int(match.group(1)) == 1  # line 1
    assert int(match.group(2)) > 0  # not the leading ``@`` at column 0


def test_compile_handles_multiline_table(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text(
        "home = {\n"
        "  windowLights = 'light.kitchen',\n"
        "}\n"
        "log('%s', home.windowLights)\n"
    )
    assert cli.cmd_compile(argparse.Namespace(file=str(f))) == 0


def test_doctor_reports_version(capsys):
    assert cli.cmd_doctor(argparse.Namespace()) == 0
    out, _ = capsys.readouterr()
    assert "eventrunner-cli" in out
    assert "interpreter:" in out
    assert "import path:" in out
    assert "vs code interpreter:" in out


def test_main_version_flag_exits_zero():
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0


def _write_config(tmp_path) -> str:
    cfg = tmp_path / "eventrunner.toml"
    cfg.write_text('[hass]\nurl = "ws://localhost:8123/api/websocket"\n')
    return str(cfg)


def _write_solar_config(tmp_path) -> str:
    cfg = tmp_path / "eventrunner.toml"
    cfg.write_text(
        '[hass]\nurl = "ws://localhost:8123/api/websocket"\n\n'
        "[location]\nlatitude = 59.3293\nlongitude = 18.0686\n"
    )
    return str(cfg)


def test_discover_devices_json(tmp_path, capsys):
    cfg = _write_config(tmp_path)
    code = cli.main(["discover", "devices", "--offline", "--config", cfg, "--json"])
    assert code == 0
    out, _ = capsys.readouterr()
    assert "device_id=dev_kitchen_light" in out


def test_discover_entity_json_keeps_attributes_as_dict(tmp_path, capsys):
    cfg = _write_config(tmp_path)
    code = cli.main(["discover", "entity", "light.kitchen", "--offline", "--config", cfg, "--json"])
    assert code == 0
    out, _ = capsys.readouterr()
    assert '"attributes": {}' in out
    assert '"device": "device_id=dev_kitchen_light"' in out


def test_eval_prints_value(tmp_path, capsys):
    cfg = _write_config(tmp_path)
    code = cli.main(["eval", "entityInfo('light.kitchen')", "--offline", "--config", cfg])
    assert code == 0
    out, _ = capsys.readouterr()
    assert "light.kitchen" in out


def test_eval_returns_nonzero_on_error(tmp_path):
    cfg = _write_config(tmp_path)
    assert cli.main(["eval", "x =", "--offline", "--config", cfg]) == 1


def test_solar_reports_sun_times(tmp_path, capsys):
    cfg = _write_solar_config(tmp_path)
    code = cli.main(["solar", "--offline", "--config", cfg])
    assert code == 0
    out, _ = capsys.readouterr()
    assert "timezone:" in out
    assert "sunset:" in out
    assert "location: config" in out


def test_solar_offset_reports_trigger(tmp_path, capsys):
    cfg = _write_solar_config(tmp_path)
    code = cli.main(["solar", "--offset", "sunset - 1h", "--offline", "--config", cfg])
    assert code == 0
    out, _ = capsys.readouterr()
    assert "next trigger (sunset - 1h):" in out


def test_solar_offset_without_location_fails(tmp_path):
    cfg = _write_config(tmp_path)
    assert cli.main(["solar", "--offset", "sunset - 1h", "--offline", "--config", cfg]) == 1


def test_solar_bad_offset_fails(tmp_path):
    cfg = _write_solar_config(tmp_path)
    assert cli.main(["solar", "--offset", "nonsense", "--offline", "--config", cfg]) == 1


def _write_check_project(tmp_path, *, rules=True, token=True, location=True) -> str:
    proj = tmp_path / "proj"
    proj.mkdir()
    toml = '[hass]\nurl = "ws://localhost:8123/api/websocket"\n'
    if token:
        toml += 'token = "SECRET_TOKEN"\n'
    toml += '\n[runner]\nrules_file = "rules.es"\n'
    if location:
        toml += "\n[location]\nlatitude = 59.33\nlongitude = 18.07\n"
    (proj / "eventrunner.toml").write_text(toml)
    if rules:
        (proj / "rules.es").write_text("log('ok')\n")
    return str(proj)


def test_check_ok_hides_token(tmp_path, capsys):
    proj = _write_check_project(tmp_path)
    code = cli.main(["check", proj])
    assert code == 0
    out, err = capsys.readouterr()
    assert "SECRET_TOKEN" not in out
    assert "SECRET_TOKEN" not in err
    assert "check: ok" in out


def test_check_missing_rules_fails(tmp_path):
    proj = _write_check_project(tmp_path, rules=False)
    assert cli.main(["check", proj]) == 1


def test_check_warns_without_token(tmp_path, capsys):
    proj = _write_check_project(tmp_path, token=False)
    code = cli.main(["check", proj])
    assert code == 0
    out, err = capsys.readouterr()
    assert "no token or token_file" in err


def test_check_flags_invalid_rules(tmp_path, capsys):
    proj = _write_check_project(tmp_path)
    (Path(proj) / "rules.es").write_text("@23:00 => light:on; wait(\n")
    code = cli.main(["check", proj])
    assert code == 1
    out, err = capsys.readouterr()
    assert "rules[1]:" in err


def test_check_target_aware(tmp_path, capsys):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "eventrunner.toml").write_text(
        '[hass]\nurl = "ws://localhost:8123/api/websocket"\n\n'
        "[runner]\nrules_file = \"rules.es\"\n\n"
        "[targets.fake]\noffline = true\n"
    )
    (proj / "rules.es").write_text("log('ok')\n")

    assert cli.main(["check", str(proj), "--target", "fake"]) == 0
    out, _ = capsys.readouterr()
    assert "target fake: offline" in out

    assert cli.main(["check", str(proj)]) == 0
    out, _ = capsys.readouterr()
    assert "[hass]:" in out
    assert "target fake" in out

    assert cli.main(["check", str(proj), "--target", "nope"]) == 1


def test_doctor_json(capsys):
    assert cli.main(["doctor", "--json"]) == 0
    out, _ = capsys.readouterr()
    data = json.loads(out)
    assert data["schema"] == "eventrunner.doctor.v1"
    assert data["version"]


def test_check_json(tmp_path, capsys):
    proj = _write_check_project(tmp_path)
    assert cli.main(["check", proj, "--json"]) == 0
    out, _ = capsys.readouterr()
    data = json.loads(out)
    assert data["schema"] == "eventrunner.check.v1"
    assert data["ok"] is True


def test_check_json_invalid_rules(tmp_path, capsys):
    proj = _write_check_project(tmp_path)
    (Path(proj) / "rules.es").write_text("@23:00 => light:on; wait(\n")
    assert cli.main(["check", proj, "--json"]) == 1
    out, _ = capsys.readouterr()
    data = json.loads(out)
    assert data["ok"] is False
    assert data["errors"][0]["rule"] == 1


def test_discover_seed_offline(tmp_path, capsys):
    cfg = _write_config(tmp_path)
    assert cli.main(["discover", "seed", "--offline", "--config", cfg]) == 0
    out, _ = capsys.readouterr()
    assert "[[area]]" in out
    assert "[[device]]" in out
    assert "[[entity]]" in out
    assert 'state = "off"' in out


def _write_test_project(tmp_path, rules_text: str) -> str:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "eventrunner.toml").write_text(
        '[hass]\nurl = "ws://localhost:8123/api/websocket"\n\n'
        '[runner]\nrules_file = "rules.es"\n'
    )
    (proj / "rules.es").write_text(rules_text)
    return str(proj / "eventrunner.toml")


def test_test_command_asserts_state(tmp_path, capsys):
    proj = _write_test_project(tmp_path, "@00:01:00 => 'light.kitchen':on\n")
    code = cli.main(
        [
            "test", proj, "--clock", "00:00:00", "--advance", "2min",
            "--assert", "'light.kitchen':isOn", "--quiet",
        ]
    )
    assert code == 0
    out, _ = capsys.readouterr()
    assert out.strip() == "ok"


def test_test_command_json_passing(tmp_path, capsys):
    proj = _write_test_project(tmp_path, "@00:01:00 => 'light.kitchen':on\n")
    code = cli.main(
        [
            "test", proj, "--clock", "00:00:00", "--advance", "2min",
            "--assert", "'light.kitchen':isOn", "--json",
        ]
    )
    assert code == 0
    out, _ = capsys.readouterr()
    payload = json.loads(out)
    assert payload["schema"] == "eventrunner.test.v1"
    assert payload["ok"] is True
    assert payload["clock"] == "00:00:00"
    assert payload["advance"] == "2min"
    assert payload["assertion"]["expression"] == "'light.kitchen':isOn"
    assert payload["assertion"]["passed"] is True
    assert payload["error"] is None


def test_test_command_json_failing(tmp_path, capsys):
    proj = _write_test_project(tmp_path, "@02:00:00 => 'light.kitchen':on\n")
    code = cli.main(
        [
            "test", proj, "--clock", "00:00:00", "--advance", "1min",
            "--assert", "'light.kitchen':isOn", "--json",
        ]
    )
    assert code == 1
    out, _ = capsys.readouterr()
    payload = json.loads(out)
    assert payload["ok"] is False
    assert payload["assertion"]["passed"] is False
    assert "assertion returned" in payload["error"]


def test_test_command_asserts_service_calls(tmp_path, capsys):
    proj = _write_test_project(tmp_path, "@00:01:00 => 'light.kitchen':on\n")
    code = cli.main(
        [
            "test", proj, "--clock", "00:00:00", "--advance", "2min",
            "--assert", "size(serviceCalls('light','turn_on')) == 1", "--quiet",
        ]
    )
    assert code == 0
    out, _ = capsys.readouterr()
    assert out.strip() == "ok"


def test_test_command_failing_assert(tmp_path):
    proj = _write_test_project(tmp_path, "@02:00:00 => 'light.kitchen':on\n")
    code = cli.main(
        [
            "test", proj, "--clock", "00:00:00", "--advance", "1min",
            "--assert", "'light.kitchen':isOn", "--quiet",
        ]
    )
    assert code == 1


def test_test_command_seeds_fake_entities(tmp_path, capsys):
    cfg = _write_test_project(tmp_path, "@00:01:00 => 'light.porch':on\n")
    seed = Path(cfg).parent / "seed.toml"
    seed.write_text(
        '[[device]]\nid = "dev_porch"\nname = "Porch"\n\n'
        '[[entity]]\nid = "light.porch"\ndevice = "dev_porch"\nstate = "off"\n'
    )
    code = cli.main(
        [
            "test", cfg, "--seed", str(seed), "--clock", "00:00:00",
            "--advance", "2min", "--assert", "'light.porch':isOn", "--quiet",
        ]
    )
    assert code == 0
    out, _ = capsys.readouterr()
    assert out.strip() == "ok"


def test_run_seeds_fake_house(tmp_path):
    cfg = _write_test_project(tmp_path, "%%exit 0\nassert('light.porch':isOn, 'seed failed')\n")
    seed = Path(cfg).parent / "seed.toml"
    seed.write_text('[[entity]]\nid = "light.porch"\nstate = "on"\n')
    assert cli.main(["run", cfg, "--offline", "--seed", str(seed)]) == 0


def test_log_split_stdout_stderr(capsys):
    # INFO (user `log(...)`) -> stdout; WARNING+ -> stderr.
    # Reset logging state: earlier CLI tests may have installed handlers bound
    # to a previous capsys stream.
    cli._logging_configured = False
    logger = logging.getLogger("eventrunner")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    cli._configure_logging()
    logger.info("user log")
    logger.warning("engine warning")

    out, err = capsys.readouterr()
    assert "user log" in out
    assert "user log" not in err
    assert "engine warning" in err
    assert "engine warning" not in out
