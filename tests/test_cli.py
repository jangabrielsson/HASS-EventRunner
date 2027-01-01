"""CLI command tests: exit status for ``eventrunner compile``, logging split."""

import argparse
import logging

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


def test_log_split_stdout_stderr(capsys):
    # INFO (user `log(...)`) -> stdout; WARNING+ -> stderr.
    cli._configure_logging()
    logger = logging.getLogger("eventrunner")
    logger.info("user log")
    logger.warning("engine warning")

    out, err = capsys.readouterr()
    assert "user log" in out
    assert "user log" not in err
    assert "engine warning" in err
    assert "engine warning" not in out
