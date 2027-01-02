"""eventrunner command-line interface.

``eventrunner compile FILE`` prints the generated Python for each EventScript
rule/expression in FILE. ``eventrunner run CONFIG.toml`` starts the service (connect
to HASS, register rules, run until interrupted).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import shutil
import sys
from importlib import metadata as _metadata
from pathlib import Path
from typing import Any

from . import __version__ as _module_version
from . import app
from . import capabilities
from . import guidance
from . import scenario
from . import web
from .clock import format_now, parse_duration
from .compiler import ast, codegen, parser
from .compiler.tokenizer import tokenize
from .model import Event
from .table import Table

_logging_configured = False


def _configure_logging(quiet: bool = False) -> None:
    """Route user logs (INFO) to stdout and internal problems to stderr.

    The standalone entry point owns logging: user ``log(...)`` messages are the
    service's output, so they go to stdout where piping/redirection reads
    naturally; warnings and errors go to stderr. An embedding app (HASS)
    configures its own handlers and never calls this.

    ``quiet`` suppresses INFO records entirely (startup chatter and user
    ``log(...)``), leaving warnings/errors on stderr for tests.
    """
    global _logging_configured

    logger = logging.getLogger("eventrunner")
    logger.setLevel(logging.WARNING if quiet else logging.INFO)
    logger.propagate = False

    if _logging_configured:
        return
    _logging_configured = True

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
    data = {
        "schema": "eventrunner.doctor.v1",
        "version": _version(),
        "installed_package": dist,
        "executable": exe,
        "interpreter": sys.executable,
        "python": sys.version.split()[0],
        "import_path": eventrunner.__file__,
        "shell_python": shell_python,
        "vs_code_interpreter": sys.executable,
    }
    if getattr(args, "json", False):
        print(json.dumps(data, indent=2))
        return 0

    print(f"eventrunner-cli {data['version']}")
    if dist and dist != _module_version:
        print(f"installed package: {dist} (WARNING: differs from running version)")
    else:
        print(f"installed package: {dist or '<not installed>'}")
    print(f"executable: {exe or '<not on PATH>'}")
    print(f"interpreter: {sys.executable}")
    print(f"python: {data['python']}")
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


def _looks_like_rule(source: str) -> bool:
    """True when *source* is a rule (``cond => action`` or ``when … then``).

    Used to prefer the rule-parse error (which points at the offending token)
    over a fallback expression-parse error (which would point at the leading
    ``@`` for a malformed rule head).
    """
    try:
        tokens = tokenize(source)
    except Exception:  # noqa: BLE001 — tokenize error already carries position
        return True
    for tok in tokens:
        if tok.type == "rule":  # ``=>``
            return True
        if tok.type == "identifier" and tok.value == "when":
            return True
    return False


def _compile_src(source: str) -> str:
    """Compile one EventScript source string (rule or expression) to Python."""
    try:
        rule = parser.parse_rule(source)
    except parser.ParseError:
        if _looks_like_rule(source):
            raise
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
    _configure_logging(quiet=args.quiet)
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
            target=args.target,
            seed=args.seed,
            plan=args.plan,
        )
    )


def cmd_setup(args: argparse.Namespace) -> int:
    from . import setup as setup_mod

    return setup_mod.run(args.dir)


async def _serve_snapshot(args: argparse.Namespace) -> dict[str, Any]:
    prepared = await app.prepare_runner(
        args.config,
        offline=args.offline,
        url=args.url,
        token=args.token,
        token_file=args.token_file,
        clock=args.clock,
        target=args.target,
        seed_file=args.seed,
    )
    try:
        return web.build_snapshot(prepared.er)
    finally:
        await prepared.er.shutdown()


def cmd_serve(args: argparse.Namespace) -> int:
    """Serve a local hometable editor page (read-only on HASS)."""

    def refresh() -> dict[str, Any]:
        return asyncio.run(_serve_snapshot(args))

    try:
        snapshot = refresh()
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return web.serve(args.host, args.port, snapshot, refresher=refresh)


def _plain(value: Any) -> Any:
    """Recursively convert EventScript Tables to plain dicts/lists for JSON."""
    if isinstance(value, Table):
        if value.hash:
            return {k: _plain(v) for k, v in value.hash.items()}
        return [_plain(v) for v in value.array]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _entity_info_dict(info: Table) -> dict[str, Any]:
    """Plain-dict form of ``entity_info`` (attributes stay a dict, not a list)."""
    attrs = info.hash.get("attributes")
    actions = info.hash.get("actions")
    return {
        "id": info.hash.get("id"),
        "domain": info.hash.get("domain"),
        "type": info.hash.get("type"),
        "device": info.hash.get("device"),
        "state": info.hash.get("state"),
        "attributes": dict(attrs.hash) if isinstance(attrs, Table) else (dict(attrs) if attrs else {}),
        "actions": list(actions.array) if isinstance(actions, Table) else list(actions or []),
    }


def _value_wrap(source: str) -> str:
    """Wrap a single bare value expression in ``return`` so ``eval`` prints it.

    A lone ``entityInfo('…')`` evaluates to a value but the async evaluator
    discards statement results; ``return`` yields it. Property actions and the
    ``wait``/``service`` statements are left alone (they are not value reads).
    """
    try:
        stmts = parser.parse(source)
    except parser.ParseError:
        return source
    if len(stmts) != 1 or not isinstance(stmts[0], ast.ExprStmt):
        return source
    expr = stmts[0].expr
    if isinstance(expr, ast.Property):
        return source
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.name in {"wait", "service"}
    ):
        return source
    return f"return {source}"


def _fmt_secs(secs: Any) -> str:
    """Format seconds-since-midnight as ``HH:MM:SS``, or ``unavailable``."""
    if secs is None:
        return "unavailable"
    total = int(secs)
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _parse_solar_offset(text: str) -> tuple[str, float]:
    """Parse ``sunset - 1h`` / ``sunrise+30min`` into ``(name, seconds)``."""
    s = text.strip()
    for name in ("sunrise", "sunset", "dawn", "dusk"):
        if s.startswith(name):
            rest = s[len(name):].strip()
            if not rest:
                return name, 0.0
            sign = -1.0 if rest[0] == "-" else 1.0
            if rest[0] in "+-":
                rest = rest[1:].strip()
            if not rest:
                raise ValueError(f"invalid solar offset {text!r}: missing duration after sign")
            if ":" in rest:
                hh, mm = rest.split(":", 1)
                if not hh.isdigit() or not mm.isdigit():
                    raise ValueError(f"invalid solar offset {text!r}: expected HH:MM")
                return name, sign * (int(hh) * 3600 + int(mm) * 60)
            return name, sign * parse_duration(rest)
    raise ValueError(
        f"invalid solar offset {text!r}; use sunrise/sunset/dawn/dusk with optional +/- duration"
    )


async def _open_prepared(args: argparse.Namespace) -> app.Prepared:
    return await app.prepare_runner(
        args.config,
        offline=args.offline,
        url=args.url,
        token=args.token,
        token_file=args.token_file,
        clock=args.clock,
        target=args.target,
        seed_file=args.seed,
    )


async def _discover_devices(args: argparse.Namespace) -> int:
    try:
        prepared = await _open_prepared(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        devices = prepared.er.get_devices()
        if args.json:
            print(json.dumps(_plain(devices), indent=2, default=str))
            return 0
        by_room: dict[str, list[Any]] = {}
        for dev in devices.array:
            room = dev.hash.get("room") or "-"
            by_room.setdefault(str(room), []).append(dev)
        for room in sorted(by_room):
            print(f"{room}:")
            for dev in sorted(by_room[room], key=lambda d: str(d.hash.get("name", ""))):
                print(
                    f"  {dev.hash.get('name')}  {dev.hash.get('id')}  "
                    f"[{dev.hash.get('type')}]"
                )
                for eid in dev.hash.get("entities").array:
                    print(f"    {eid}")
        return 0
    finally:
        await prepared.er.shutdown()


async def _discover_entities(args: argparse.Namespace) -> int:
    try:
        prepared = await _open_prepared(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        if args.device:
            dev = prepared.er.device(args.device)
            if dev is None:
                print(f"error: no device {args.device!r}", file=sys.stderr)
                return 1
            entity_ids = prepared.er.entities_of(dev.id).array
        else:
            entity_ids = []
            for d in prepared.er.get_devices().array:
                entity_ids.extend(d.hash.get("entities").array)

        rows = []
        for eid in entity_ids:
            info = prepared.er.entity_info(eid)
            rows.append(
                {
                    "entity": eid,
                    "type": info.hash.get("type") if info else None,
                    "device": info.hash.get("device") if info else None,
                }
            )
        if args.json:
            print(json.dumps(_plain(rows), indent=2, default=str))
            return 0
        for row in rows:
            device = row["device"] or "-"
            print(f"{row['entity']}  [{row['type'] or '-'}]  {device}")
        return 0
    finally:
        await prepared.er.shutdown()


async def _discover_entity(args: argparse.Namespace) -> int:
    try:
        prepared = await _open_prepared(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        info = prepared.er.entity_info(args.entity_id)
        if info is None:
            print(f"error: {args.entity_id!r} is not a domain.entity id", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(_entity_info_dict(info), indent=2, default=str))
        else:
            print(info)
        return 0
    finally:
        await prepared.er.shutdown()


async def _discover_hometable(args: argparse.Namespace) -> int:
    try:
        prepared = await _open_prepared(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        print(prepared.er.make_hometable())
        return 0
    finally:
        await prepared.er.shutdown()


async def _eval(args: argparse.Namespace) -> int:
    try:
        prepared = await _open_prepared(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        result = await prepared.er.eval_async(_value_wrap(args.expr))
        if result is not None:
            print(result)
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        await prepared.er.shutdown()


def cmd_discover_devices(args: argparse.Namespace) -> int:
    return asyncio.run(_discover_devices(args))


def cmd_discover_entities(args: argparse.Namespace) -> int:
    return asyncio.run(_discover_entities(args))


def cmd_discover_entity(args: argparse.Namespace) -> int:
    return asyncio.run(_discover_entity(args))


def cmd_discover_hometable(args: argparse.Namespace) -> int:
    return asyncio.run(_discover_hometable(args))


async def _discover_seed(args: argparse.Namespace) -> int:
    try:
        prepared = await _open_prepared(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        text = web.build_seed(prepared.er)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(text, end="")
        return 0
    finally:
        await prepared.er.shutdown()


def cmd_discover_seed(args: argparse.Namespace) -> int:
    return asyncio.run(_discover_seed(args))


def cmd_eval(args: argparse.Namespace) -> int:
    return asyncio.run(_eval(args))


async def _test(args: argparse.Namespace) -> int:
    config_path = Path(args.config)
    config = app.load_config(config_path)
    base = config_path.parent
    runner_cfg = dict(config.get("runner", {}))

    if args.rules is not None:
        runner_cfg["rules_file"] = args.rules
        rules_from_cli = True
    else:
        rules_from_cli = False

    rules_file = runner_cfg.get("rules_file", "rules.es")
    rules_path = Path(rules_file)
    if not rules_path.is_absolute() and not rules_from_cli:
        rules_path = base / rules_path
    parsed = app.read_rules(rules_path)

    clock_value = args.clock if args.clock is not None else (
        parsed.settings.get("clock") or runner_cfg.get("clock")
    )

    assertion_value = None
    assertion_passed = None
    error = None

    def _emit() -> int:
        if getattr(args, "json", False):
            assertion = None
            if args.assert_expr is not None:
                assertion = {
                    "expression": args.assert_expr,
                    "passed": assertion_passed,
                    "value": _plain(assertion_value),
                }
            out = {
                "schema": "eventrunner.test.v1",
                "ok": error is None and assertion_passed is not False,
                "clock": clock_value,
                "advance": args.advance,
                "assertion": assertion,
                "error": error,
            }
            print(json.dumps(out, indent=2, default=str))
            return 0 if out["ok"] else 1
        if error is not None:
            print(f"FAIL: {error}", file=sys.stderr)
            return 1
        print("ok")
        return 0

    try:
        prepared = await app.prepare_runner(
            config_path, offline=True, clock=clock_value, seed_file=args.seed
        )
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
        return _emit()
    try:
        er = prepared.er
        backend = prepared.backend

        for name, path in parsed.settings.get("python", []):
            er.register_function(name, app._import_callable(path))

        failed = False
        for source, opts in parsed.rules:
            if not await app._register(er, source, opts):
                failed = True

        await backend.ready()
        er.start_rules()
        er.post(Event("startup", {}))

        if args.advance is not None:
            await backend.advance(parse_duration(args.advance))
        # Let event-driven rule tasks settle before asserting.
        for _ in range(10):
            await asyncio.sleep(0)

        if args.assert_expr is not None:
            try:
                result = await er.eval_async(f"return {args.assert_expr}")
            except Exception as exc:  # noqa: BLE001
                assertion_passed = False
                error = f"assertion error: {exc}"
            else:
                assertion_value = result
                assertion_passed = bool(result)
                if not assertion_passed:
                    error = f"assertion returned {result!r}"

        if error is None and failed:
            error = "rule/expression registration error"

        return _emit()
    finally:
        await prepared.er.shutdown()


def cmd_test(args: argparse.Namespace) -> int:
    _configure_logging(quiet=args.quiet or getattr(args, "json", False))
    return asyncio.run(_test(args))


def cmd_scenario(args: argparse.Namespace) -> int:
    _configure_logging(quiet=True)
    try:
        return asyncio.run(scenario.run_scenario(args.file))
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


def cmd_capabilities(args: argparse.Namespace) -> int:
    print(json.dumps(capabilities.capabilities(), indent=2))
    return 0


def cmd_guidance_status(args: argparse.Namespace) -> int:
    states = guidance.classify(args.dir)
    if getattr(args, "json", False):
        payload = {
            "schema": "eventrunner.guidance.v1",
            "version": guidance.manifest()["version"],
            "managed": guidance.load_record(args.dir) is not None,
            "files": [{"path": rel, "state": state} for rel, state in states.items()],
        }
        print(json.dumps(payload, indent=2))
        return 0
    for rel, state in states.items():
        print(f"  {state:<11} {rel}")
    return 0


def cmd_guidance_diff(args: argparse.Namespace) -> int:
    for rel, text in guidance.diff(args.dir):
        print(f"--- {rel}")
        print(text, end="")
    return 0


def cmd_guidance_update(args: argparse.Namespace) -> int:
    for rel, action in guidance.update(args.dir):
        print(f"  {action:<24} {rel}")
    return 0


def cmd_guidance_init(args: argparse.Namespace) -> int:
    pristine, owned = guidance.init(args.dir)
    if not pristine and not owned:
        print("  no guidance files present; run `setup` first")
        return 0
    if pristine:
        print(f"  adopted {len(pristine)} pristine file(s) (auto-updatable)")
    if owned:
        print(f"  marked {len(owned)} customized file(s) as owned (never updated)")
        for rel in owned:
            print(f"    owned {rel}")
    return 0


def cmd_guidance_check(args: argparse.Namespace) -> int:
    states = guidance.classify(args.dir)
    bad = {rel: state for rel, state in states.items() if state in ("stale", "missing", "unmanaged")}
    if bad:
        for rel, state in bad.items():
            print(f"  {state:<11} {rel}")
        return 1
    print("  guidance up to date")
    return 0


async def _solar(args: argparse.Namespace) -> int:
    try:
        prepared = await _open_prepared(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        er = prepared.er
        config = app.load_config(args.config)
        location = config.get("location", {})
        lat, lon = location.get("latitude"), location.get("longitude")
        if lat is not None and lon is not None:
            source = "config ([location])"
        elif er._lat is not None and er._lon is not None:
            source = "zone.home"
        else:
            source = "unset"

        tz = str(er._solar_tz) if er._solar_tz is not None else "host local"
        hass_tz = er._hass_config.get("time_zone")

        if args.offset:
            try:
                name, offset = _parse_solar_offset(args.offset)
            except ValueError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            next_ts = er._next_solar(name)
            if next_ts is None:
                print(
                    f"error: no solar data for {args.offset!r} — configure [location]"
                    " (or run live to fall back to zone.home)",
                    file=sys.stderr,
                )
                return 1
            print(f"timezone: {tz}")
            print(f"location: {source}")
            print(f"next trigger ({args.offset.strip()}): {format_now(next_ts + offset)}")
            return 0

        print(f"timezone: {tz}")
        if hass_tz and hass_tz != tz:
            print(f"hass timezone: {hass_tz}")
        print(f"location: {source}")
        if er._lat is not None and er._lon is not None:
            print(f"latitude: {er._lat}")
            print(f"longitude: {er._lon}")
        print(f"sunrise: {_fmt_secs(er._solar.get('sunrise'))}")
        print(f"sunset: {_fmt_secs(er._solar.get('sunset'))}")
        print(f"dawn: {_fmt_secs(er._solar.get('dawn'))}")
        print(f"dusk: {_fmt_secs(er._solar.get('dusk'))}")
        return 0
    finally:
        await prepared.er.shutdown()


def cmd_solar(args: argparse.Namespace) -> int:
    return asyncio.run(_solar(args))


def _check_hass_target(
    label: str,
    eff: dict[str, Any],
    base: Path,
    findings: list[dict[str, Any]],
) -> None:
    """Record url/token/token_file findings for one effective HASS connection."""
    if eff.get("offline"):
        findings.append({"severity": "ok", "message": "offline (no token needed)", "target": label})
        return
    url = eff.get("url")
    if url:
        if isinstance(url, str) and url.startswith(("ws://", "wss://")):
            findings.append({"severity": "ok", "message": f"url {url}", "target": label})
        else:
            findings.append(
                {"severity": "warn", "message": f"url {url!r} should start with ws:// or wss://", "target": label}
            )
    else:
        findings.append(
            {"severity": "warn", "message": "no url (defaults to ws://localhost:8123/api/websocket)", "target": label}
        )
    token = eff.get("token")
    token_file = eff.get("token_file")
    if token:
        findings.append({"severity": "ok", "message": "token set (value hidden)", "target": label})
    elif token_file:
        tf = Path(token_file)
        if not tf.is_absolute():
            tf = base / tf
        if tf.is_file():
            findings.append({"severity": "ok", "message": f"token_file {token_file}", "target": label})
        else:
            findings.append({"severity": "warn", "message": f"token_file not found: {tf.resolve()}", "target": label})
    else:
        findings.append(
            {"severity": "warn", "message": "no token or token_file — live runs will fail", "target": label}
        )


def cmd_check(args: argparse.Namespace) -> int:
    """Validate a rules project without connecting or printing tokens."""
    target = Path(args.dir).expanduser().resolve()
    cfg_path = target / "eventrunner.toml"

    if not cfg_path.is_file():
        print(f"error: {cfg_path} not found (run `eventrunner-cli setup` to scaffold)", file=sys.stderr)
        return 1
    try:
        config = app.load_config(cfg_path)
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot parse {cfg_path}: {exc}", file=sys.stderr)
        return 1

    hass = dict(config.get("hass", {}))
    runner = dict(config.get("runner", {}))
    targets = dict(config.get("targets", {}))
    findings: list[dict[str, Any]] = []

    rules_file = runner.get("rules_file", "rules.es")
    rules_path = Path(rules_file)
    if not rules_path.is_absolute():
        rules_path = target / rules_path
    if rules_path.is_file():
        findings.append({"severity": "ok", "message": f"rules file: {rules_path.resolve()}"})
        try:
            parsed = app.read_rules(rules_path)
        except Exception as exc:  # noqa: BLE001
            findings.append({"severity": "error", "message": str(exc), "file": str(rules_path)})
        else:
            for i, (source, _opts) in enumerate(parsed.rules, 1):
                try:
                    _compile_src(source)
                except Exception as exc:  # noqa: BLE001
                    findings.append({"severity": "error", "message": str(exc), "file": str(rules_path), "rule": i})
    else:
        findings.append(
            {"severity": "error", "message": f"rules file not found: {rules_path.resolve()}", "file": str(rules_path)}
        )

    if getattr(args, "target", None):
        if args.target not in targets:
            findings.append(
                {
                    "severity": "error",
                    "message": f"unknown target {args.target!r}; available targets: "
                    + (", ".join(sorted(targets)) or "(none)"),
                }
            )
        else:
            eff = dict(hass)
            eff.update(targets[args.target])
            _check_hass_target(f"target {args.target}", eff, target, findings)
    else:
        _check_hass_target("[hass]", hass, target, findings)
        for name in sorted(targets):
            eff = dict(hass)
            eff.update(targets[name])
            _check_hass_target(f"target {name}", eff, target, findings)

    location = config.get("location", {})
    if location.get("latitude") is not None and location.get("longitude") is not None:
        findings.append({"severity": "ok", "message": "[location] set (solar available offline)"})
    else:
        findings.append({"severity": "warn", "message": "no [location] — offline solar triggers need coordinates"})

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warn"]

    if getattr(args, "json", False):
        out = {
            "schema": "eventrunner.check.v1",
            "ok": not errors,
            "errors": [
                {k: v for k, v in (("message", f["message"]), ("file", f.get("file")), ("rule", f.get("rule")), ("target", f.get("target"))) if v is not None}
                for f in errors
            ],
            "warnings": [
                {k: v for k, v in (("message", f["message"]), ("target", f.get("target"))) if v is not None}
                for f in warnings
            ],
        }
        print(json.dumps(out, indent=2))
        return 1 if errors else 0

    for f in findings:
        if f["severity"] == "ok":
            label = f"{f['target']}: " if f.get("target") else ""
            print(f"ok: {label}{f['message']}")
    for f in warnings:
        label = f"{f['target']}: " if f.get("target") else ""
        print(f"warn: {label}{f['message']}", file=sys.stderr)
    for f in errors:
        label = f"{f['target']}: " if f.get("target") else ""
        rule = f"rules[{f['rule']}]: " if f.get("rule") else ""
        print(f"error: {label}{rule}{f['message']}", file=sys.stderr)

    status = "failed" if errors else "ok"
    print(f"check: {status} ({len(errors)} error(s), {len(warnings)} warning(s))")
    return 1 if errors else 0


def _add_backend_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", default="eventrunner.toml", help="path to eventrunner.toml")
    p.add_argument("--offline", action="store_true", help="use the in-process FakeHass instead of a live HASS")
    p.add_argument("--url", help="HASS WebSocket URL (overrides [hass] url)")
    p.add_argument("--token", help="long-lived access token (overrides [hass] token)")
    p.add_argument("--token-file", help="file containing the token (overrides [hass] token_file)")
    p.add_argument("--target", help="named HASS target ([targets.NAME] in eventrunner.toml)")
    p.add_argument("--seed", help="TOML file seeding fake areas/devices/entities/states (offline)")
    p.add_argument("--clock", help="pin scheduler time (overrides [runner] clock)")


def build_parser() -> argparse.ArgumentParser:
    parser_obj = argparse.ArgumentParser(
        prog="eventrunner",
        description="EventRunner-style rules for Home Assistant",
    )
    parser_obj.add_argument(
        "--version", action="version", version=f"eventrunner-cli {_version()}"
    )
    sub = parser_obj.add_subparsers(dest="command", required=True)

    doctor_parser = sub.add_parser("doctor", help="show version, executable, interpreter and import path")
    doctor_parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    doctor_parser.set_defaults(func=cmd_doctor)

    discover_parser = sub.add_parser("discover", help="read-only device/entity discovery")
    discover_sub = discover_parser.add_subparsers(dest="discover_cmd", required=True)

    devices_p = discover_sub.add_parser("devices", help="list devices grouped by area")
    _add_backend_options(devices_p)
    devices_p.add_argument("--json", action="store_true", help="machine-readable JSON output")
    devices_p.set_defaults(func=cmd_discover_devices)

    entities_p = discover_sub.add_parser("entities", help="list entities, optionally by device")
    _add_backend_options(entities_p)
    entities_p.add_argument("--device", help="filter by device_id=... or device name")
    entities_p.add_argument("--json", action="store_true", help="machine-readable JSON output")
    entities_p.set_defaults(func=cmd_discover_entities)

    entity_p = discover_sub.add_parser("entity", help="inspect one entity")
    _add_backend_options(entity_p)
    entity_p.add_argument("entity_id", help="domain.entity id to inspect")
    entity_p.add_argument("--json", action="store_true", help="machine-readable JSON output")
    entity_p.set_defaults(func=cmd_discover_entity)

    hometable_p = discover_sub.add_parser("hometable", help="print the hometable literal")
    _add_backend_options(hometable_p)
    hometable_p.set_defaults(func=cmd_discover_hometable)

    seed_p = discover_sub.add_parser("seed", help="generate a sanitized fake-house seed.toml")
    _add_backend_options(seed_p)
    seed_p.add_argument("--out", help="write to this file instead of stdout")
    seed_p.set_defaults(func=cmd_discover_seed)

    eval_parser = sub.add_parser("eval", help="evaluate a single EventScript expression and exit")
    eval_parser.add_argument("expr", help="EventScript expression to evaluate")
    _add_backend_options(eval_parser)
    eval_parser.set_defaults(func=cmd_eval)

    solar_parser = sub.add_parser("solar", help="show solar timezone, location and today's sun times")
    solar_parser.add_argument("--offset", help="solar offset, e.g. 'sunset - 1h' or 'sunrise+30min'")
    _add_backend_options(solar_parser)
    solar_parser.set_defaults(func=cmd_solar)

    check_parser = sub.add_parser("check", help="validate a rules project without connecting or printing tokens")
    check_parser.add_argument("dir", nargs="?", default=".", help="project directory (default: current)")
    check_parser.add_argument("--target", help="only check one named HASS target ([targets.NAME])")
    check_parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    check_parser.set_defaults(func=cmd_check)

    serve_parser = sub.add_parser("serve", help="serve a local hometable editor page (read-only)")
    _add_backend_options(serve_parser)
    serve_parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    serve_parser.add_argument("--port", type=int, default=8765, help="port (default: 8765)")
    serve_parser.set_defaults(func=cmd_serve)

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
    run_parser.add_argument("--target", help="named HASS target ([targets.NAME] in eventrunner.toml)")
    run_parser.add_argument("--seed", help="TOML file seeding fake areas/devices/entities/states (offline)")
    run_parser.add_argument("--clock", help="pin scheduler time (overrides [runner] clock / rules header)")
    run_parser.add_argument("--speed", type=float, help="offline speed factor (overrides [runner] speed / rules header)")
    run_parser.add_argument("--quiet", action="store_true", help="suppress INFO logs (startup chatter and log(...))")
    run_parser.add_argument("--plan", action="store_true", help="dry-run: report intended service calls and state writes without sending them")
    run_parser.set_defaults(func=cmd_run)

    test_parser = sub.add_parser("test", help="run rules offline at a pinned time and assert an outcome")
    test_parser.add_argument("config", help="path to eventrunner.toml")
    test_parser.add_argument("--rules", help="rules file (overrides [runner] rules_file)")
    test_parser.add_argument("--clock", help="pin scheduler time")
    test_parser.add_argument("--advance", help="virtual time to advance, e.g. '2h' or '90m'")
    test_parser.add_argument("--seed", help="TOML file seeding fake areas/devices/entities/states")
    test_parser.add_argument("--assert", dest="assert_expr", help="EventScript expression that must be truthy")
    test_parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    test_parser.add_argument("--quiet", action="store_true", help="suppress INFO logs")
    test_parser.set_defaults(func=cmd_test)

    scenario_parser = sub.add_parser("scenario", help="run a declarative offline test scenario (TOML)")
    scenario_parser.add_argument("file", help="path to scenario.toml")
    scenario_parser.set_defaults(func=cmd_scenario)

    capabilities_parser = sub.add_parser(
        "capabilities", help="print the machine-readable capability description (JSON)"
    )
    capabilities_parser.set_defaults(func=cmd_capabilities)

    guidance_parser = sub.add_parser(
        "guidance", help="refresh scaffolded agent guidance without overwriting user edits"
    )
    guidance_sub = guidance_parser.add_subparsers(dest="guidance_cmd", required=True)

    g_status = guidance_sub.add_parser("status", help="classify each guidance file")
    g_status.add_argument("dir", nargs="?", default=".", help="project directory (default: current)")
    g_status.add_argument("--json", action="store_true", help="machine-readable JSON output")
    g_status.set_defaults(func=cmd_guidance_status)

    g_diff = guidance_sub.add_parser("diff", help="show diffs for stale/modified guidance files")
    g_diff.add_argument("dir", nargs="?", default=".", help="project directory (default: current)")
    g_diff.set_defaults(func=cmd_guidance_diff)

    g_update = guidance_sub.add_parser("update", help="update missing/stale guidance files only")
    g_update.add_argument("dir", nargs="?", default=".", help="project directory (default: current)")
    g_update.set_defaults(func=cmd_guidance_update)

    g_init = guidance_sub.add_parser("init", help="adopt current files as the guidance baseline")
    g_init.add_argument("dir", nargs="?", default=".", help="project directory (default: current)")
    g_init.set_defaults(func=cmd_guidance_init)

    g_check = guidance_sub.add_parser("check", help="exit nonzero if guidance is stale/missing/unmanaged")
    g_check.add_argument("dir", nargs="?", default=".", help="project directory (default: current)")
    g_check.set_defaults(func=cmd_guidance_check)

    return parser_obj


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
