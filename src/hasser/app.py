"""The Hasser service: load config + rules, connect to HASS, run forever.

Config is TOML; rules are EventScript in ``rules.es`` (see ``read_rules`` for
the format: ``%%directives``, single- and multi-line rules, ``--`` comments).
"""

from __future__ import annotations

import asyncio
import logging
import tomllib
from pathlib import Path
from typing import Any

from .compiler import parser
from .hass.fake import FakeHass
from .hass.ws import WebsocketHass
from .model import Event
from .props import load_overrides
from .runtime import EventRunner

logger = logging.getLogger("hasser")


def load_config(path: str | Path) -> dict[str, Any]:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def read_rules(path: str | Path) -> list[tuple[str, dict[str, Any]]]:
    """Parse ``rules.es`` into ``(source, options)`` pairs.

    Format:
      - ``%%directive`` lines apply to the next rule (``%%start``,
        ``%%group NAME``, ``%%verbose`` / ``%%silent``).
      - A rule begins at column 0; indented lines continue it (multi-line).
      - Blank lines and ``--`` comments are ignored.
    """
    rules: list[tuple[str, dict[str, Any]]] = []
    pending: dict[str, Any] = {}
    lines: list[str] = []

    def emit() -> None:
        nonlocal lines, pending
        if lines:
            source = " ".join(line.strip() for line in lines)
            rules.append((source, dict(pending)))
            lines = []
            pending = {}

    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("--"):
            continue
        if stripped.startswith("%%"):
            emit()  # a directive applies to the NEXT rule
            _apply_directive(pending, stripped[2:])
            continue
        if raw[:1] in (" ", "\t"):
            if not lines:
                raise ValueError(f"continuation line without a rule: {stripped!r}")
            lines.append(stripped)
        else:
            emit()  # new first-column line starts a new rule
            lines.append(stripped)
    emit()
    return rules


_DIRECTIVES = {
    "start": ("start", True),
    "verbose": ("verbosity", "verbose"),
    "silent": ("verbosity", "silent"),
    "normal": ("verbosity", "normal"),
}


def _apply_directive(opts: dict[str, Any], directive: str) -> None:
    name, _, value = directive.strip().partition(" ")
    name = name.strip()
    value = value.strip()
    if name == "group":
        if not value:
            raise ValueError("directive %%group requires a name")
        opts["group"] = value
    elif name in _DIRECTIVES:
        key, val = _DIRECTIVES[name]
        opts[key] = val
    else:
        raise ValueError(f"unknown directive %%{name}")


def _read_token(config: dict[str, Any], base: Path) -> str:
    hass = config.get("hass", {})
    token = hass.get("token")
    if token:
        return token
    token_file = hass.get("token_file")
    if token_file:
        return (base / token_file).read_text(encoding="utf-8").strip()
    raise RuntimeError("config [hass] needs 'token' or 'token_file'")


def _register(er: EventRunner, source: str, opts: dict[str, Any]) -> None:
    try:
        er.rule(source, **opts)
        logger.info("[hasser] rule: %s", source)
    except parser.ParseError:
        # No ``=>`` — a bare expression/statement, evaluated in place.
        er.eval(source)
        logger.info("[hasser] expr: %s", source)
    except Exception as exc:  # noqa: BLE001 — report and continue
        logger.info("[hasser] ERROR in rule %r: %s", source, exc)


async def run(
    config_path: str | Path,
    offline: bool = False,
    stop_event: asyncio.Event | None = None,
) -> None:
    config_path = Path(config_path)
    config = load_config(config_path)
    base = config_path.parent

    hass_cfg = config.get("hass", {})
    runner_cfg = config.get("runner", {})
    bindings = dict(config.get("bindings", {}))
    globals_ = dict(config.get("globals", {}))

    # Optional user override of the :prop -> HASS mapping (see props.py).
    props_file = runner_cfg.get("props_file")
    if props_file:
        overrides = load_config(base / props_file)
        load_overrides(overrides)
        logger.info("[hasser] loaded props overrides from %s", props_file)

    if offline:
        backend = FakeHass()
        # Seed bound entities so rules can read them immediately.
        for entity_id in list(bindings.values()) + list(globals_.values()):
            if isinstance(entity_id, str) and backend.get_state_sync(entity_id) is None:
                backend.set_state(entity_id, "off")
        vars_file = None
        logger.info("[hasser] offline mode (FakeHass)")
    else:
        url = hass_cfg.get("url", "ws://localhost:8123/api/websocket")
        token = _read_token(config, base)
        backend = WebsocketHass(url, token)
        vars_file = runner_cfg.get("vars_file")
        if vars_file:
            vars_file = str(base / vars_file)
        logger.info("[hasser] connecting to %s", url)

    er = EventRunner(backend, vars_file=vars_file)
    er.defvars(bindings)
    er.globals(globals_)

    # Fetch initial state + registries so entity/device reads resolve first.
    if not offline:
        await backend.get_states()
    await er.refresh_registry()

    rules_file = runner_cfg.get("rules_file", "rules.es")
    for source, opts in read_rules(base / rules_file):
        _register(er, source, opts)

    # Let event subscriptions settle (live WS round-trips), then evaluate
    # ``start``-flagged rules against the current state, and post a startup
    # event so ``#startup => ...`` rules run once.
    await asyncio.sleep(0.5)
    er.start_rules()
    er.post(Event("startup", {}))

    logger.info("[hasser] running (Ctrl-C to stop)")
    stop = stop_event if stop_event is not None else asyncio.Event()
    try:
        await stop.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await er.shutdown()
    logger.info("[hasser] stopped")
