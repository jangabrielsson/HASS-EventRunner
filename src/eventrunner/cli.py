"""eventrunner command-line interface.

``eventrunner compile FILE`` prints the generated Python for each EventScript
rule/expression in FILE. ``eventrunner run CONFIG.toml`` starts the service (connect
to HASS, register rules, run until interrupted).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import shutil
import sys
from importlib import metadata as _metadata
from pathlib import Path

from . import __version__ as _module_version
from . import app
from .compiler import codegen, parser

_logging_configured = False


def _configure_logging() -> None:
    """Route user logs (INFO) to stdout and internal problems to stderr.

    The standalone entry point owns logging: user ``log(...)`` messages are the
    service's output, so they go to stdout where piping/redirection reads
    naturally; warnings and errors go to stderr. An embedding app (HASS)
    configures its own handlers and never calls this.
    """
    global _logging_configured
    if _logging_configured:
        return
    _logging_configured = True

    logger = logging.getLogger("eventrunner")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    fmt = logging.Formatter("%(message)s")

    out = logging.StreamHandler(sys.stdout)
    out.setLevel(logging.INFO)
    out.addFilter(lambda record: record.levelno < logging.WARNING)
    out.setFormatter(fmt)

    err = logging.StreamHandler(sys.stderr)
    err.setLevel(logging.WARNING)
    err.setFormatter(fmt)

    logger.addHandler(out)
    logger.addHandler(err)


def _dist_version() -> str | None:
    """Installed ``eventrunner-cli`` version, or ``None`` when not installed."""
    try:
        return _metadata.version("eventrunner-cli")
    except _metadata.PackageNotFoundError:
        return None


def _version() -> str:
    """The version of the running code (authoritative for ``--version``).

    Prefer the module's own ``__version__`` over dist metadata, which can be
    stale when an editable checkout coexists with a pip install.
    """
    return _module_version


def cmd_doctor(args: argparse.Namespace) -> int:
    """Print version, executable, interpreter and import-path diagnostics."""
    import eventrunner

    exe = shutil.which("eventrunner-cli")
    shell_python = shutil.which("python3") or shutil.which("python")
    dist = _dist_version()

    print(f"eventrunner-cli {_version()}")
    if dist and dist != _module_version:
        print(f"installed package: {dist} (WARNING: differs from running version)")
    else:
        print(f"installed package: {dist or '<not installed>'}")
    print(f"executable: {exe or '<not on PATH>'}")
    print(f"interpreter: {sys.executable}")
    print(f"python: {sys.version.split()[0]}")
    print(f"import path: {eventrunner.__file__}")
    if shell_python:
        print(f"shell python: {shell_python}")
        if Path(shell_python).resolve() != Path(sys.executable).resolve():
            print("WARNING: shell python differs from this interpreter")
    print(f"vs code interpreter: {sys.executable}")
    return 0


def _comment_block(source: str) -> str:
    """Prefix each line of *source* with ``# `` (compile output header)."""
    return "\n".join(f"# {line}" for line in source.splitlines())


def _compile_src(source: str) -> str:
    """Compile one EventScript source string (rule or expression) to Python."""
    try:
        rule = parser.parse_rule(source)
    except parser.ParseError:
        return codegen.generate(parser.parse(source))
    return codegen.generate_rule(rule, frozenset())


def cmd_compile(args: argparse.Namespace) -> int:
    """Compile each rule/expression in a rules file to Python.

    Uses the same statement splitting as ``run`` (:func:`app.read_rules`), so
    multi-line tables/blocks and ``%%`` directives behave identically to a live
    run instead of being compiled one line at a time.
    """
    try:
        parsed = app.read_rules(args.file)
    except Exception as exc:  # noqa: BLE001 — a malformed file fails the run
        print(f"# ERROR: {exc}")
        return 1
    failed = False
    for source, _opts in parsed.rules:
        print(_comment_block(source))
        try:
            print(_compile_src(source))
        except Exception as exc:  # noqa: BLE001 — report and continue, but fail the run
            failed = True
            print(f"# ERROR: {exc}")
    return 1 if failed else 0


def cmd_run(args: argparse.Namespace) -> int:
    _configure_logging()
    return asyncio.run(
        app.run(
            args.config,
            offline=args.offline,
            rules=args.rules,
            url=args.url,
            token=args.token,
            token_file=args.token_file,
            clock=args.clock,
            speed=args.speed,
        )
    )


def cmd_setup(args: argparse.Namespace) -> int:
    from . import setup as setup_mod

    return setup_mod.run(args.dir)


def main(argv: list[str] | None = None) -> int:
    parser_obj = argparse.ArgumentParser(
        prog="eventrunner",
        description="EventRunner-style rules for Home Assistant",
    )
    parser_obj.add_argument(
        "--version", action="version", version=f"eventrunner-cli {_version()}"
    )
    sub = parser_obj.add_subparsers(dest="command", required=True)

    doctor_parser = sub.add_parser("doctor", help="show version, executable, interpreter and import path")
    doctor_parser.set_defaults(func=cmd_doctor)

    setup_parser = sub.add_parser("setup", help="scaffold a rules project (AGENTS.md, .vscode, examples)")
    setup_parser.add_argument("dir", nargs="?", default=".", help="target directory (default: current)")
    setup_parser.set_defaults(func=cmd_setup)

    compile_parser = sub.add_parser("compile", help="compile an EventScript rule file to Python")
    compile_parser.add_argument("file")
    compile_parser.set_defaults(func=cmd_compile)

    run_parser = sub.add_parser("run", help="run the EventRunner service from a TOML config")
    run_parser.add_argument("config", help="path to eventrunner.toml")
    run_parser.add_argument("--offline", action="store_true", help="use the in-process FakeHass instead of a live HASS")
    run_parser.add_argument("--rules", help="rules file (overrides [runner] rules_file)")
    run_parser.add_argument("--url", help="HASS WebSocket URL (overrides [hass] url)")
    run_parser.add_argument("--token", help="long-lived access token (overrides [hass] token)")
    run_parser.add_argument("--token-file", help="file containing the token (overrides [hass] token_file)")
    run_parser.add_argument("--clock", help="pin scheduler time (overrides [runner] clock / rules header)")
    run_parser.add_argument("--speed", type=float, help="offline speed factor (overrides [runner] speed / rules header)")
    run_parser.set_defaults(func=cmd_run)

    args = parser_obj.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
