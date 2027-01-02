"""Tests for the machine-readable capability description."""

import json

from eventrunner import __version__, capabilities, cli, engine
from eventrunner.compiler import codegen
from eventrunner.runtime import Env

_ENV_METHODS = set(Env.__dict__)
_ENV_MAPPED = set(codegen._ENV_BUILTINS)


def test_capability_schema_and_version():
    c = capabilities.capabilities()
    assert c["schema"] == capabilities.SCHEMA == "eventrunner.capabilities.v1"
    assert c["version"] == __version__


def test_capability_function_names_resolve():
    builtin_names = set(engine._default_builtins())
    for fn in capabilities.FUNCTIONS:
        name, kind = fn["name"], fn["kind"]
        if kind == "builtin":
            assert name in builtin_names, name
        elif kind == "runtime":
            assert name in _ENV_MAPPED or name in _ENV_METHODS, name
        elif kind == "guard":
            assert name in _ENV_METHODS, name
        else:
            raise AssertionError(f"unknown function kind {kind!r} for {name}")


def test_reserved_not_implemented_not_available():
    builtin_names = set(engine._default_builtins())
    for name in capabilities.RESERVED_NOT_IMPLEMENTED:
        assert name not in builtin_names
        assert name not in _ENV_METHODS
        assert name not in _ENV_MAPPED


def test_cli_commands_match_parser():
    choices = set(cli.build_parser()._subparsers._group_actions[0].choices)
    assert set(capabilities.CLI_COMMANDS) == choices


def test_cli_capabilities_command(capsys):
    assert cli.main(["capabilities"]) == 0
    out, _ = capsys.readouterr()
    payload = json.loads(out)
    assert payload["schema"] == "eventrunner.capabilities.v1"
    assert "builtins" in payload
    assert "properties" in payload
    assert "cli" in payload
