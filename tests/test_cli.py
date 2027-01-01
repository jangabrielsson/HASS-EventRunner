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
