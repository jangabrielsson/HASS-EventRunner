"""CLI command tests: exit status for ``eventrunner compile``."""

import argparse

from eventrunner import cli


def test_compile_returns_zero_on_success(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("motion:breached => light:on\n")
    assert cli.cmd_compile(argparse.Namespace(file=str(f))) == 0


def test_compile_returns_nonzero_on_error(tmp_path):
    f = tmp_path / "rules.es"
    f.write_text("x =\n")
    assert cli.cmd_compile(argparse.Namespace(file=str(f))) == 1
