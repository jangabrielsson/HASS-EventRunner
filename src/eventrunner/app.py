"""The EventRunner service: load config + rules, connect to HASS, run forever.

Config is TOML; rules are EventScript in ``rules.es`` (see ``read_rules`` for
the format: ``%%directives``, single- and multi-line rules, ``--`` comments).
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .clock import RealClock, VirtualClock, offset_for, parse_clock, parse_duration, real_local_epoch, tz_offset_seconds
from .compiler import parser
from .compiler.tokenizer import TokenizeError, tokenize
from .hass.fake import FakeHass
from .hass.plan import PlanBackend
from .hass.ws import WebsocketHass
from .model import Event
from .props import load_overrides
from .runtime import EventRunner

logger = logging.getLogger("eventrunner")


def load_config(path: str | Path) -> dict[str, Any]:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def _speed_scale(speed_value: Any, offline: bool) -> tuple[bool, float | None]:
    """Resolve the offline speed to ``(instant, scale)``.

    ``instant`` fast-forwards to each timer; a numeric value runs that many
    × real time; no value defaults to 1× real time offline (so a pinned
    ``%%clock`` still ticks), and no speed online (real wall clock).
    """
    instant = isinstance(speed_value, str) and speed_value.strip().lower() == "instant"
    if instant:
        return True, None
    if speed_value is not None:
        return False, float(speed_value)
    return False, 1.0 if offline else None


def _offline_clock(clock_value: str | None) -> VirtualClock:
    """The offline virtual clock: the pinned ``%%clock`` value, else now."""
    if clock_value is not None:
        return VirtualClock(start=parse_clock(str(clock_value)))
    return VirtualClock(start=real_local_epoch())


@dataclass
class RulesFile:
    """A parsed ``rules.es``: file-level settings + ``(source, opts)`` rules."""

    settings: dict[str, Any]
    rules: list[tuple[str, dict[str, Any]]]


def read_rules(path: str | Path) -> RulesFile:
    """Parse ``rules.es`` into file-level settings and ``(source, options)`` pairs.

    Format:
      - ``%%include FILE`` splices another rules file in place (see
        :func:`_expand_includes`).
      - ``%%clock VALUE`` / ``%%speed N`` / ``%%exit N`` are file-level settings
        (top-level file only).
      - ``%%directive`` lines apply to the next rule (``%%start``, ``%%disabled``,
        ``%%group NAME``, ``%%verbose`` / ``%%silent`` / ``%%normal``).
      - ``%%%directive`` sets a file-scoped **default** for a rule directive
        (``%%%silent``, ``%%%group NAME``), overridden by a per-rule ``%%``.
      - A rule begins at column 0; indented lines continue it (multi-line).
        A column-0 line also continues the rule while brackets (``{[(`) or a
        block keyword (``for`` / ``while`` / ``if`` / ``repeat`` / ``do`` /
        ``function`` / ``case``) are still open, so a closing ``}``, ``end`` or
        ``until`` may sit at column 0.
      - Blank lines and ``--`` comments are ignored.
    """
    rules: list[tuple[str, dict[str, Any]]] = []
    settings: dict[str, Any] = {}
    pending: dict[str, Any] = {}
    lines: list[str] = []
    depth = 0
    file_defaults: dict[Path, dict[str, Any]] = {}
    current_file: Path | None = None

    def emit() -> None:
        nonlocal lines, pending, depth
        if lines:
            source = "\n".join(_strip_comment(line.strip()) for line in lines)
            base = file_defaults.get(current_file, {}) if current_file else {}
            opts = dict(base)
            opts.update(pending)
            rules.append((source, opts))
            lines = []
            pending = {}
            depth = 0

    for file, raw in _expand_includes(path):
        if file != current_file:
            emit()  # flush any rule from the previous file
            current_file = file
            pending = {}
        stripped = raw.strip()
        if not stripped or stripped.startswith("--"):
            continue
        if stripped.startswith("%%%"):
            directive = stripped[3:].strip()
            directive = directive.split("--", 1)[0].rstrip()
            emit()  # a directive ends any previous rule
            for sub in _split_directives(directive):
                _apply_directive(file_defaults.setdefault(file, {}), sub, prefix="%%%")
            continue
        if stripped.startswith("%%"):
            directive = stripped[2:].strip()
            # A trailing EventScript comment is not part of the directive value.
            directive = directive.split("--", 1)[0].rstrip()
            emit()  # a directive ends any previous rule
            for sub in _split_directives(directive):
                name, _ = _split_directive(sub)
                if name in _FILE_DIRECTIVES:
                    _apply_file_directive(settings, sub)
                else:
                    _apply_directive(pending, sub)
            continue
        if raw[:1] in (" ", "\t"):
            if not lines:
                raise ValueError(f"continuation line without a rule: {stripped!r}")
            lines.append(stripped)
            depth += _continuation_delta(stripped)
        else:
            if depth > 0:
                # still inside an open bracket/block — a column-0 line continues it
                lines.append(stripped)
                depth += _continuation_delta(stripped)
            else:
                emit()  # new first-column line starts a new rule
                lines.append(stripped)
                depth = _continuation_delta(stripped)
    emit()
    return RulesFile(settings, rules)


_DIRECTIVES = {
    "start": ("start", True),
    "disabled": ("disabled", True),
    "catchup": ("catchup", True),
    "verbose": ("verbosity", "verbose"),
    "silent": ("verbosity", "silent"),
    "normal": ("verbosity", "normal"),
}

_FILE_DIRECTIVES = {"clock", "speed", "exit", "python"}

_DIRECTIVE_RE = re.compile(r"^([^\s:]+)\s*:?\s*(.*)$")


def _split_directive(directive: str) -> tuple[str, str]:
    """Split a ``%%`` directive into ``(name, value)``.

    Accepts both ``%%name value`` and ``%%name:value``; the separator is
    optional when there is no value (``%%start``, ``%%verbose``).
    """
    match = _DIRECTIVE_RE.match(directive)
    if match is None:
        return directive.strip(), ""
    return match.group(1), match.group(2).strip()


def _split_directives(directive: str) -> list[str]:
    """Split a directive line on commas into individual directives.

    ``%%python`` keeps its comma-separated bindings (its value is a distinct
    comma grammar); commas inside quotes are not separators.
    """
    if _split_directive(directive)[0] == "python":
        return [directive]
    parts: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    for ch in directive:
        if ch in "\"'" and (quote is None or quote == ch):
            quote = None if quote == ch else ch
            cur.append(ch)
        elif ch == "," and quote is None:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur).strip())
    return [p for p in parts if p]


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _strip_comment(line: str) -> str:
    """Strip a trailing ``--`` comment from a rule line (string-aware)."""
    quote: str | None = None
    for i, ch in enumerate(line):
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "-" and line[i : i + 2] == "--":
            return line[:i].rstrip()
    return line


_BLOCK_OPEN = frozenset({"lpar", "lbra", "lsqb", "for", "while", "if", "repeat", "do", "function", "case"})
_BLOCK_CLOSE = frozenset({"rpar", "rbra", "rsqb", "end", "until"})


def _continuation_delta(text: str) -> int:
    """Net unclosed-block delta for one line (openers minus closers).

    Openers are ``{([`` plus the block keywords ``for`` / ``while`` / ``if`` /
    ``repeat`` / ``do`` / ``function`` / ``case``; closers are ``})]`` plus
    ``end`` / ``until``. The tokenizer skips strings and ``--`` comments, so
    brackets and keywords inside them don't count.

    Used to tell whether a column-0 line still belongs to a multi-line
    statement: a closing ``}`` or ``end`` at column 0 continues the open
    statement instead of starting a new (unparseable) rule.
    """
    try:
        tokens = tokenize(text)
    except TokenizeError:
        return 0
    delta = 0
    skip_do = False  # a ``do`` that terminates a ``for``/``while`` header
    for tok in tokens:
        if tok.type in ("for", "while"):
            skip_do = True
            delta += 1
            continue
        if tok.type == "do" and skip_do:
            skip_do = False  # header ``do`` — not a standalone block opener
            continue
        if tok.type in _BLOCK_OPEN:
            delta += 1
        elif tok.type in _BLOCK_CLOSE:
            delta -= 1
    return delta


def _expand_includes(
    path: str | Path, seen: set[Path] | None = None, is_top: bool = True
) -> list[tuple[Path, str]]:
    """Expand ``%%include FILE`` lines into a flattened ``(file, line)`` list.

    ``%%include FILE`` splices the target file's lines in place, resolved
    relative to the including file's directory, recursively. Each file is
    expanded at most once (by resolved path), which also breaks include
    cycles. File-level directives (``%%clock`` / ``%%speed`` / ``%%exit``) in an
    *included* file are ignored — those settings belong to the top-level file
    only. Each line carries its source file so the reader can scope per-file
    directives (``%%%``) to the file that declared them.
    """
    if seen is None:
        seen = set()
    path = Path(path).resolve()
    if path in seen:
        return []  # already included (or a cycle)
    seen.add(path)

    lines: list[tuple[Path, str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if stripped.startswith("%%%"):
            lines.append((path, raw))  # file-scoped defaults — handled in read_rules
            continue
        if stripped.startswith("%%"):
            directive = stripped[2:].strip()
            directive = directive.split("--", 1)[0].rstrip()
            for sub in _split_directives(directive):
                name, value = _split_directive(sub)
                if name == "include":
                    if not value:
                        raise ValueError(f"%%include needs a file path (in {path})")
                    target = (path.parent / _strip_quotes(value)).resolve()
                    if not target.is_file():
                        raise ValueError(f"%%include file not found: {value!r} (from {path})")
                    lines.extend(_expand_includes(target, seen, is_top=False))
                elif not is_top and name in _FILE_DIRECTIVES:
                    continue  # file-level settings only apply to the top file
                else:
                    lines.append((path, "%%" + sub))
            continue
        lines.append((path, raw))
    return lines


def _apply_file_directive(settings: dict[str, Any], directive: str) -> None:
    name, value = _split_directive(directive)
    if name == "python":
        if not value:
            raise ValueError("directive %%python requires name=module.attr bindings")
        bindings = settings.setdefault("python", [])
        for item in value.split(","):
            item = item.strip()
            if not item:
                continue
            if "=" not in item:
                raise ValueError(f"%%python binding {item!r} needs 'name=module.attr'")
            es_name, path = item.split("=", 1)
            es_name, path = es_name.strip(), path.strip()
            if not es_name or not path:
                raise ValueError(f"%%python binding {item!r} needs 'name=module.attr'")
            bindings.append((es_name, path))
        return
    if not value:
        raise ValueError(f"directive %%{name} requires a value")
    settings[name] = value


def _import_callable(path: str) -> Any:
    """Import ``module.attr`` and return the attribute (for ``%%python``)."""
    module_path, _, attr = path.rpartition(".")
    if not module_path or not attr:
        raise ValueError(f"python binding {path!r} needs 'module.attr'")
    try:
        module = importlib.import_module(module_path)
    except ImportError as exc:
        raise ValueError(f"%%python cannot import {module_path!r}: {exc}") from exc
    try:
        return getattr(module, attr)
    except AttributeError as exc:
        raise ValueError(f"%%python: module {module_path!r} has no attribute {attr!r}") from exc


def _apply_directive(opts: dict[str, Any], directive: str, prefix: str = "%%") -> None:
    name, value = _split_directive(directive)
    value = _strip_quotes(value)
    if name == "group":
        if not value:
            raise ValueError(f"directive {prefix}group requires a name")
        opts["group"] = value
    elif name == "name":
        if not value:
            raise ValueError(f"directive {prefix}name requires a label")
        opts["name"] = value
    elif name == "logcolor":
        raise ValueError(f"directive {prefix}logcolor was renamed to syscolor")
    elif name == "syscolor":
        if not value:
            raise ValueError(f"directive {prefix}syscolor requires a color")
        opts["syscolor"] = value
    elif name == "color":
        if not value:
            raise ValueError(f"directive {prefix}color requires a color")
        opts["color"] = value
    elif name in _DIRECTIVES:
        key, val = _DIRECTIVES[name]
        opts[key] = val
    else:
        raise ValueError(f"unknown directive {prefix}{name}")


def _read_token(hass: dict[str, Any], base: Path) -> str:
    token = hass.get("token")
    if token:
        return token
    token_file = hass.get("token_file")
    if token_file:
        return (base / token_file).read_text(encoding="utf-8").strip()
    raise RuntimeError("config [hass] needs 'token' or 'token_file'")


def _summarize(text: str, limit: int = 80) -> str:
    """Collapse a multi-line source to one line, truncated to ``limit`` chars."""
    one_line = " ".join(text.split())
    if len(one_line) <= limit:
        return one_line
    return one_line[: limit - 3] + "..."


async def _register(er: EventRunner, source: str, opts: dict[str, Any]) -> bool:
    """Register one rule (or evaluate one bare expression); return success.

    A ``False`` return means the source neither registered as a rule nor
    evaluated as an expression, so the caller can fail the run.
    """
    verbosity = opts.get("verbosity", "normal")
    try:
        rule = er.rule(source, **opts)
    except parser.ParseError as rule_err:
        # No ``=>`` — try a bare expression/statement, evaluated in place.
        try:
            await er.eval_async(source)
        except (parser.ParseError, TokenizeError):
            # Neither a rule nor an expression: report the rule-parse error,
            # which is usually more specific than "unexpected <token>".
            logger.info("[eventrunner] ERROR in rule %r:\n%s", source, rule_err)
            return False
        except Exception as exc:  # noqa: BLE001 — report and continue
            logger.info("[eventrunner] ERROR in rule %r: %s", source, exc)
            return False
        if verbosity != "silent":
            logger.info("[eventrunner] expr: %s", _summarize(source))
        return True
    except Exception as exc:  # noqa: BLE001 — report and continue
        logger.info("[eventrunner] ERROR in rule %r: %s", source, exc)
        return False
    if verbosity != "silent":
        logger.info("[eventrunner] rule %d: %s", rule.id, _summarize(source))
    return True


@dataclass
class Prepared:
    """A connected runner + backend for read-only inspection/eval commands."""

    backend: Any
    clock_obj: Any
    er: EventRunner


def _seed_backend(backend: Any, seed_file: str | Path) -> None:
    """Register areas/devices/entities from a TOML seed into a FakeHass backend.

    Format (all sections optional):

      [[area]]     id, name
      [[device]]   id, name, area
      [[entity]]   id, device, state, device_class, attributes = { … }
    """
    data = load_config(seed_file)
    for area in data.get("area", []):
        backend.register_area(area["id"], area["name"])
    for dev in data.get("device", []):
        backend.register_device(dev["id"], name=dev.get("name"), area_id=dev.get("area"))
    for ent in data.get("entity", []):
        backend.register_entity(
            ent["id"], device_id=ent.get("device"), device_class=ent.get("device_class")
        )
        backend.set_state(ent["id"], ent.get("state", "off"), dict(ent.get("attributes") or {}))


def resolve_target(config: dict[str, Any], name: str | None) -> dict[str, Any]:
    """Return the ``[targets.NAME]`` table, or ``{}`` when no target is named.

    A target may carry ``url``, ``token``, ``token_file`` and ``offline``; it
    overrides the ``[hass]`` section (explicit CLI flags still win).
    """
    if name is None:
        return {}
    targets = config.get("targets", {})
    if not isinstance(targets, dict) or name not in targets:
        known = ", ".join(sorted(targets)) if isinstance(targets, dict) and targets else "(none)"
        raise ValueError(f"unknown target {name!r}; available targets: {known}")
    return dict(targets[name])


async def prepare_runner(
    config_path: str | Path,
    *,
    offline: bool = False,
    url: str | None = None,
    token: str | None = None,
    token_file: str | None = None,
    clock: str | None = None,
    seed_file: str | Path | None = None,
    target: str | None = None,
    plan: bool = False,
) -> Prepared:
    """Build a ready EventRunner: backend, registries, timezone, solar location.

    This is the read-only startup half of :func:`run` (no rules, no service
    loop), shared by the ``discover``/``eval``/``serve``/``test`` CLI commands.
    A named ``[targets.NAME]`` config table overrides ``[hass]`` (see
    :func:`resolve_target`).
    """
    config_path = Path(config_path)
    config = load_config(config_path)
    base = config_path.parent
    hass_cfg = dict(config.get("hass", {}))
    runner_cfg = dict(config.get("runner", {}))
    location = dict(config.get("location", {}))

    target_cfg = resolve_target(config, target)
    if target_cfg.get("offline"):
        offline = True
    for key in ("url", "token", "token_file"):
        if key in target_cfg and target_cfg[key] is not None:
            hass_cfg[key] = target_cfg[key]

    if url is not None:
        hass_cfg["url"] = url
    if token is not None:
        hass_cfg["token"] = token
    elif token_file is not None:
        hass_cfg["token_file"] = token_file  # resolved against the config dir

    props_file = runner_cfg.get("props_file")
    if props_file:
        load_overrides(load_config(base / props_file))

    if offline:
        clock_obj = _offline_clock(clock)
        backend = FakeHass(clock=clock_obj)
        backend.seed_demo_house()
        if seed_file is not None:
            seed_path = Path(seed_file)
            if not seed_path.is_absolute():
                seed_path = base / seed_path
            _seed_backend(backend, seed_path)
        vars_file = None
    else:
        ws_url = hass_cfg.get("url", "ws://localhost:8123/api/websocket")
        access_token = _read_token(hass_cfg, base)
        clock_obj = (
            RealClock(offset=offset_for(clock)) if clock is not None else RealClock()
        )
        backend = WebsocketHass(ws_url, access_token, clock=clock_obj)
        vars_file = runner_cfg.get("vars_file")
        if vars_file:
            vars_file = str(base / vars_file)

    if plan:
        backend = PlanBackend(backend)

    er = EventRunner(backend, vars_file=vars_file)

    if not offline:
        await backend.get_states()
    await er.refresh_registry()

    if not offline:
        tz = er._hass_config.get("time_zone")
        if tz:
            clock_obj.offset += tz_offset_seconds(str(tz))
            er.set_timezone(str(tz))

    lat = location.get("latitude")
    lon = location.get("longitude")
    if (lat is None or lon is None) and not offline:
        home = backend.get_state_sync("zone.home")
        if home is not None:
            lat = lat if lat is not None else home.attributes.get("latitude")
            lon = lon if lon is not None else home.attributes.get("longitude")
    if lat is not None and lon is not None:
        er.set_location(float(lat), float(lon))

    return Prepared(backend, clock_obj, er)


def _print_plan(backend: Any) -> None:
    """Print the recorded write plan (``run --plan``); nothing was sent."""
    planned = getattr(backend, "planned", None)
    if not planned:
        print("[eventrunner] plan: no service calls or state writes")
        return
    print("[eventrunner] planned actions (nothing was sent):")
    for item in planned:
        if item["op"] == "service":
            print(f"  plan: {item['domain']}.{item['service']} {item['data']}")
        else:
            print(
                f"  plan: set_state {item['entity_id']} = {item['state']!r} {item['attributes']}"
            )


async def run(
    config_path: str | Path,
    offline: bool = False,
    stop_event: asyncio.Event | None = None,
    *,
    rules: str | None = None,
    url: str | None = None,
    token: str | None = None,
    token_file: str | None = None,
    clock: str | None = None,
    speed: float | None = None,
    target: str | None = None,
    seed: str | Path | None = None,
    plan: bool = False,
) -> int:
    config_path = Path(config_path)
    config = load_config(config_path)
    base = config_path.parent
    runner_cfg = dict(config.get("runner", {}))

    # CLI flags override the config file.
    if rules is not None:
        runner_cfg["rules_file"] = rules
        rules_from_cli = True
    else:
        rules_from_cli = False

    if runner_cfg.get("props_file"):
        logger.info("[eventrunner] loaded props overrides from %s", runner_cfg["props_file"])

    # Read the rules file up front: its header may set clock/speed.
    rules_file = runner_cfg.get("rules_file", "rules.es")
    rules_path = Path(rules_file)
    # A ``--rules`` path on the command line is relative to the CWD; a
    # ``rules_file`` from the config is relative to the config directory.
    if not rules_path.is_absolute() and not rules_from_cli:
        rules_path = base / rules_path
    parsed = read_rules(rules_path)

    # clock/speed precedence: CLI > rules-file header > eventrunner.toml.
    clock_value = clock if clock is not None else (
        parsed.settings.get("clock") or runner_cfg.get("clock")
    )
    speed_value = speed if speed is not None else (
        parsed.settings.get("speed") or runner_cfg.get("speed")
    )
    exit_value = parsed.settings.get("exit") or runner_cfg.get("exit")
    instant, scale = _speed_scale(speed_value, offline)
    stop = stop_event if stop_event is not None else asyncio.Event()

    prepared = await prepare_runner(
        config_path,
        offline=offline,
        url=url,
        token=token,
        token_file=token_file,
        clock=clock_value,
        target=target,
        seed_file=seed,
        plan=plan,
    )
    er = prepared.er
    backend = prepared.backend
    clock_obj = prepared.clock_obj

    if offline:
        if exit_value is not None:
            clock_obj.call_later(parse_duration(str(exit_value)), stop.set)
        if instant:
            logger.info("[eventrunner] offline mode (FakeHass) instant")
        elif scale is not None and scale > 0:
            if speed_value is None:
                logger.info("[eventrunner] offline mode (FakeHass) real time")
            else:
                logger.info("[eventrunner] offline mode (FakeHass) x%s speed", speed_value)
        else:
            logger.info("[eventrunner] offline mode (FakeHass)")
    else:
        ws_url = url or config.get("hass", {}).get("url", "ws://localhost:8123/api/websocket")
        logger.info("[eventrunner] connecting to %s", ws_url)

    er._exit_handler = stop.set  # exit(n) stops the run with that code

    # Bind %%python FFI names (ES name -> importable Python callable).
    for name, path in parsed.settings.get("python", []):
        er.register_function(name, _import_callable(path))

    failed = False
    for source, opts in parsed.rules:
        if not await _register(er, source, opts):
            failed = True

    # Wait for live event subscriptions to settle (a real readiness signal, not
    # a fixed sleep), then evaluate ``start``-flagged rules against the current
    # state, and post a startup event so ``#startup => ...`` rules run once.
    await backend.ready()
    er.start_rules()
    er.post(Event("startup", {}))

    # Start the speed ticker only after startup rules have run, so the pinned
    # clock is still at its start time when they evaluate.
    ticker: asyncio.Task | None = None
    if offline and instant:
        ticker = asyncio.create_task(clock_obj.run_instant(stop))
    elif offline and scale is not None and scale > 0:
        ticker = asyncio.create_task(clock_obj.run_at(scale, stop))

    logger.info("[eventrunner] running (Ctrl-C to stop)")
    try:
        await stop.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        if ticker is not None:
            ticker.cancel()
        await er.shutdown()
    logger.info("[eventrunner] stopped")
    if plan:
        _print_plan(backend)
    # A failed registration/evaluation means scripted verification cannot be
    # trusted, even when the script also called ``exit(0)``.
    if failed:
        return er.exit_code or 1
    return er.exit_code
