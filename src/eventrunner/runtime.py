"""The EventRunner runtime: rules, trigger discovery, event dispatch, async runs.

This is the ``er`` object of ER7 — ``er.rule(...)``/``er.eval(...)``, the
trigger-variable store, and the event bus (``er.sourceTrigger``). Rules compile
to async Python functions; ``wait()`` becomes ``await``, and trigger variables
and custom events re-fire rules through the event bus.
"""

from __future__ import annotations

import asyncio
import contextvars
import inspect
import json
import logging
import os
import re
import zoneinfo as _zoneinfo
from datetime import date, timedelta
from typing import Any, Callable

from . import __version__ as _VERSION
from .builtins import BREAK, _log_color as _LOG_COLOR, colorize
from .clock import VirtualClock, format_now, set_display_now
from .compiler import ast, codegen, parser
from .device import Device, DeviceTable, device_id, facet_property, to_identifier
from .engine import Evaluator, _first_value
from .hass.fake import FakeHass
from .model import Event, State
from .solar import sun_times
from .props import (
    ACTION_SERVICE as _ACTION_SERVICE,
    ACTION_SERVICE_BY_DOMAIN as _ACTION_SERVICE_BY_DOMAIN,
    CONTROLLABLE_DOMAINS as _CONTROLLABLE_DOMAINS,
    LIST_ALL as _LIST_ALL,
    LIST_ANY as _LIST_ANY,
    PROP_ATTRIBUTE as _PROP_ATTRIBUTE,
    SOLAR_NAMES as _SOLAR_NAMES,
    STATE_PROPS as _STATE_PROPS,
    as_number as _as_number,
    brightness_pct as _brightness_pct,
    coerce as _coerce,
    coerce_value as _coerce_value,
    level_pct as _level_pct,
    pct_to_255 as _pct_to_255,
    pct_to_level as _pct_to_level,
)
from .table import Table

logger = logging.getLogger("eventrunner")

_TriggerVarEvent = "__trigger_var__"

# The rule currently executing (set for the duration of ``Rule._invoke``).
# ``trueFor`` reads it to attach its per-rule timer state and to re-fire the
# rule when a window elapses.
_current_rule = contextvars.ContextVar("eventrunner_rule", default=None)

# The ``trueFor`` state that just resumed, for ``again(n)`` inside its action.
_current_truefor = contextvars.ContextVar("eventrunner_truefor", default=None)

# ``post(event, time)``: times above the local-epoch of 2026-01-01 are absolute
# (long time); times below are seconds from now.
_POST_ABS_THRESHOLD = float((date(2026, 1, 1) - date(1970, 1, 1)).days * 86400)

# Function names whose calls are side-effecting and therefore disallowed in a
# rule head (scanHead whitelist). Pure functions (date/day/month/wday, math,
# size, …) are fine as guards.
_SIDE_EFFECT_FUNCS = frozenset({"post", "post_event", "syslog", "log", "wait", "sleep", "enable", "disable", "listdevices", "hometable", "service", "defvar", "eval", "again", "refresh", "assert"})


def _call_is_side_effect(node: ast.Call) -> bool:
    func = node.func
    if isinstance(func, ast.Name):
        return func.name in _SIDE_EFFECT_FUNCS
    if isinstance(func, ast.Attr) and isinstance(func.obj, ast.Name):
        return func.obj.name in _SIDE_EFFECT_FUNCS  # e.g. log.red(...)
    return False


def _head_has_call(node: Any) -> bool:
    """Return True if a side-effecting function call appears in a head.

    ER7's ``scanHead`` whitelists the head against side effects, but pure
    boolean tests (``wday('fri-sat')``, ``math.floor(...)``) may act as guards.
    """
    if isinstance(node, ast.Call):
        return _call_is_side_effect(node)
    if isinstance(node, ast.Unary):
        return _head_has_call(node.operand)
    if isinstance(node, ast.Binary):
        return _head_has_call(node.left) or _head_has_call(node.right)
    if isinstance(node, ast.Index):
        return _head_has_call(node.obj) or _head_has_call(node.index)
    if isinstance(node, ast.Attr):
        return _head_has_call(node.obj)
    if isinstance(node, ast.Property):
        return _head_has_call(node.obj)
    if isinstance(node, ast.Event):
        return any(_head_has_call(v) for _, v in node.fields)
    if isinstance(node, ast.Table):
        for key, value in node.fields:
            if key is not None and _head_has_call(key):
                return True
            if _head_has_call(value):
                return True
        return False
    if isinstance(node, ast.Daily):
        return any(_head_has_call(t) for t in node.times)
    if isinstance(node, ast.Interval):
        return _head_has_call(node.seconds)
    if isinstance(node, ast.Between):
        return _head_has_call(node.start) or _head_has_call(node.stop)
    return False


def _rule_tag(rule: "Rule") -> str:
    """A short log label for a rule: ``rule 5`` or ``rule 5 (name)``."""
    return f"rule {rule.id}" + (f" ({rule.name})" if rule.name else "")


def _describe_event(event: Event | None) -> str:
    """A one-line description of the event that triggered a rule."""
    if event is None:
        return "(manual)"
    et = event.event_type
    if et == _TriggerVarEvent:
        return f"triggerVar {event.data.get('name')} = {event.data.get('value')!r}"
    if et == "__local_var__":
        return f"$var {event.data.get('name')} = {event.data.get('value')!r}"
    if et == "device":
        return f"{event.data.get('id')}:{event.data.get('property')}"
    if et == "startup":
        return "#startup"
    if et == "daily":
        return "@daily (catchup)" if event.data.get("catchup") else "@daily"
    if et == "interval":
        return f"@@{event.data.get('seconds')}"
    if et == "between":
        return "window"
    if et == "truefor":
        return "trueFor"
    return f"#{et}"


class _ERNamespace:
    """The ``ER`` introspection namespace (devices, entities, hass, version, …)."""

    def __init__(self, runner: "EventRunner"):
        object.__setattr__(self, "_runner", runner)

    @property
    def version(self) -> str:
        return _VERSION

    @property
    def hass(self) -> Table:
        return self._runner.hass_info()

    def devices(self) -> Table:
        return self._runner.get_devices()

    def type(self, device: Any) -> str | None:
        return self._runner._device_class(device)

    def entities(self, device: Any) -> Table:
        return self._runner.entities_of(device)

    def entityInfo(self, entity: Any) -> Table:
        return self._runner.entity_info(entity)

    def parent(self, entity: Any) -> str | None:
        return self._runner._parent(entity)

    def hasFacet(self, device: Any, facet: str) -> bool:
        return self._runner.has_facet(device, facet)

    def facets(self, device: Any) -> Table:
        return self._runner.device_facets(device)

    def actions(self, device: Any) -> Table:
        return self._runner.device_actions(device)

    def props(self, device: Any) -> Table:
        return self._runner.device_props(device)

    def lookup(self, room: Any = "", type_: Any = "", name: Any = "") -> str | None:
        return self._runner.lookup_device(room, type_, name)

    def serviceCalls(self, domain: Any = None, service: Any = None) -> Table:
        """Recorded HASS service calls (``serviceCalls('light','turn_on')``)."""
        return self._runner.service_calls(domain, service)


class Env:
    """The runtime context exposed to compiled rule functions as ``env``.

    Bare-name reads/writes go through this object, backed by the runner's ER7
    global variable store (``_script_vars``).
    """

    def __init__(self, runner: "EventRunner"):
        object.__setattr__(self, "runner", runner)
        object.__setattr__(self, "ER", _ERNamespace(runner))

    def __setattr__(self, name: str, value: Any) -> None:
        self.runner._script_vars[name] = value
        if name in self.runner._trigger_var_names:
            # A bare write to a registered trigger var re-fires its rules.
            self.runner.post(Event(_TriggerVarEvent, {"name": name, "value": value}))

    def __getattr__(self, name: str) -> Any:
        value = self.runner._script_vars.get(name)
        if value is None:
            value = self.runner._bindings.get(name)
        if value is None and name in _SOLAR_NAMES:
            value = self.runner._solar.get(name)
        if value is None and name == "now":
            value = self.runner._now_value()
        if value is None and name == "midnight":
            value = self.runner._midnight_value()
        if value is None:
            value = self.runner._evaluator.builtins.get(name)
        return value

    def get_trigger(self, name: str) -> Any:
        return self.runner._script_vars.get(name)

    def triggerVar(self, name: str) -> None:
        """Declare a bare EventScript global as a trigger variable
        (``triggerVar x, y;``)."""
        self.runner.triggerVar(name)

    def defvar(self, name: Any, value: Any) -> None:
        """Define a script global from a string name (``defvar('kitchen', v)``).

        Equivalent to ``name = value`` but with a dynamic name, so a loop can
        bind many names from a table: ``for k, v in pairs(HT) do defvar(k, v) end``.
        """
        self.__setattr__(str(name), value)

    async def eval(self, source: Any) -> Any:
        """Evaluate an EventScript string (``eval('return 5+9')`` → 14).

        A ``cond => action`` string registers a rule (returns ``nil``);
        otherwise the string is evaluated and its first ``return`` value is
        returned. Any error is re-raised wrapped with the source for context.
        """
        src = str(source)
        try:
            try:
                self.runner.rule(src)
                return None
            except parser.ParseError:
                return await self.runner.eval_async(src)
        except Exception as exc:  # noqa: BLE001 — add eval-source context, re-raise
            raise RuntimeError(f"error in eval({src!r}): {exc}") from exc

    def enable(self, name: str) -> None:
        """Enable every rule in the group ``name`` (``enable('holiday')``)."""
        self.runner.enable_group(name)

    def disable(self, name: str) -> None:
        """Disable every rule in the group ``name``, cancelling their in-flight
        runs, waits and future posts (``disable('holiday')``)."""
        self.runner.disable_group(name)

    def listdevices(self, with_entities: bool = False) -> int:
        """Log the available devices (``listdevices(true)`` adds their entities)."""
        return self.runner.list_devices(with_entities)

    def hometable(self) -> str:
        """Log a `$hometable` literal grouping devices by room; returns the text."""
        return self.runner.make_hometable()

    async def refresh(self) -> None:
        """Re-fetch the HASS device/entity/area registries (``refresh()``)."""
        await self.runner.refresh_registry()

    async def sleep(self, seconds: float) -> None:
        rule = _current_rule.get()
        if rule is not None and rule.verbosity == "verbose":
            ts = format_now(self.runner.backend.now())
            msg = colorize(rule.syscolor, f"{_rule_tag(rule)} waiting {seconds}s")
            logger.info("%s: %s", ts, msg)
        await self.runner.backend.sleep(seconds)

    def _log_fire(self, event: Event | None) -> None:
        """Log a rule firing (condition true) — gated by the rule's verbosity."""
        rule = _current_rule.get()
        if rule is None or rule.verbosity == "silent":
            return
        ts = format_now(self.runner.backend.now())
        desc = _describe_event(event)
        if rule.verbosity == "verbose":
            msg = f"{_rule_tag(rule)} fired by {desc}: {rule.source}"
        else:
            msg = f"{_rule_tag(rule)} fired by {desc}"
        logger.info("%s: %s", ts, colorize(rule.syscolor, msg))

    def match_event(self, event: Event | None, name: str, fields: list[tuple[str, str]]) -> dict[str, Any] | None:
        return self.runner._match_event(event, name, fields)

    def post_event(self, ev: Any, time: Any = None) -> Any:
        """Emit a sourceTrigger event from a rule (``post(#type{...})``).

        ``time`` schedules a future post: absolute long time (> 2026 epoch) or
        seconds-from-now. Returns a timer reference for ``cancel(ref)``.
        """
        return self.runner.post_event(ev, time)

    def syslog(self, category: str) -> None:
        """Enable raw-event logging (``syslog('HASS')``)."""
        self.runner.syslog(category)

    # -- entity / property access ----------------------------------------
    def get_prop(self, obj: str, name: str) -> Any:
        return self.runner._get_prop(obj, name)

    async def set_prop(self, obj: str, name: str, value: Any) -> Any:
        return await self.runner._set_prop(obj, name, value)

    async def act(self, obj: str, name: str) -> None:
        await self.runner._act(obj, name)

    async def service(self, name: str, data: Any = None) -> None:
        """Call a raw HASS service: ``service('tts.speak', {entity_id=…, message=…})``."""
        await self.runner.call_hass_service(name, data)

    # -- time ------------------------------------------------------------
    def daily(self, times: list[Any]) -> bool:
        if self.runner._now_secs() in times:
            return True
        return self.runner._catchup_daily(times)

    def interval(self, seconds: Any) -> bool:
        return True  # fires only when scheduled; the condition is always true

    def between(self, start: Any, stop: Any) -> bool:
        return self.runner._in_window(self.runner._now_secs(), start, stop)

    def plus_time(self, seconds: Any) -> float:
        """``+/X`` — long time X seconds from now."""
        return self.runner._long_now() + float(seconds)

    def today(self, seconds: Any) -> float:
        """``t/X`` — long time at X today (midnight + X)."""
        return self.runner._midnight(self.runner._long_now()) + float(seconds)

    def next_time(self, seconds: Any) -> float:
        """``n/X`` — long time of the next X (today, or tomorrow if passed)."""
        return self.runner._next_time_of_day(float(seconds))

    def next_solar(self, name: str) -> float | None:
        """``n/sunset`` — long time of the next solar event (today or tomorrow)."""
        return self.runner._next_solar(name)

    # -- persistent file variables ($var) --------------------------------
    def get_var(self, name: str) -> Any:
        return self.runner._get_local_var(name)

    def set_var(self, name: str, value: Any) -> None:
        self.runner._set_local_var(name, value)

    # -- device / entity introspection -----------------------------------
    def deviceClass(self, device: Any) -> str | None:
        """The device's class string (primary entity type, e.g. ``light``)."""
        return self.runner._device_class(device)

    def parent(self, entity: Any) -> str | None:
        """The ``device_id=…`` of an entity's device, or ``nil`` if orphaned."""
        return self.runner._parent(entity)

    def deviceEntities(self, device: Any) -> Table:
        """Alias for :meth:`entities` (the entity ids of a device)."""
        return self.entities(device)

    def entities(self, device: Any) -> Table:
        """The entity ids of a device as a list (``entities('device_id=…')``)."""
        return self.runner.entities_of(device)

    def entityInfo(self, entity: Any) -> Table:
        """Inspect an entity id: ``{id, domain, type, device, state, attributes,
        actions}``."""
        return self.runner.entity_info(entity)

    def serviceCalls(self, domain: Any = None, service: Any = None) -> Table:
        """Recorded HASS service calls (``serviceCalls('light','turn_on')``)."""
        return self.runner.service_calls(domain, service)

    def getDevices(self) -> Table:
        """Alias for :meth:`devices` (all devices as a list of tables)."""
        return self.devices()

    def devices(self) -> Table:
        """All devices as a list of tables: ``{id, name, room, type, entities}``."""
        return self.runner.get_devices()

    def hasFacet(self, device: Any, facet: str) -> bool:
        """True when ``device`` has an entity providing ``facet``
        (``hasFacet(dev, 'bat')`` → it has a battery)."""
        return self.runner.has_facet(device, facet)

    def facets(self, device: Any) -> Table:
        """The facet names a device supports as a list (``facets('device_id=…')``)."""
        return self.runner.device_facets(device)

    def actions(self, device: Any) -> Table:
        """The verbs a device supports (``actions('device_id=…')`` → ``['on','off',…]``)."""
        return self.runner.device_actions(device)

    def props(self, device: Any) -> Table:
        """The readable properties a device supports (``props('device_id=…')``)."""
        return self.runner.device_props(device)

    def lookupDevice(self, room: Any = "", type_: Any = "", name: Any = "") -> str | None:
        """Find a device by room / entity type / name; return its ``device_id=…``.

        ``lookupDevice('vardagsrum', 'media_player')`` → the media player in the
        Vardagsrum area. Any empty criterion is ignored (matches anything).
        """
        return self.runner.lookup_device(room, type_, name)

    def hassVersion(self) -> str | None:
        """The connected Home Assistant version string (``2026.12.2``)."""
        return self.runner._hass_config.get("version")

    def hassInfo(self) -> Table:
        """The HASS instance config as a table (see :meth:`ER.hass`)."""
        return self.runner.hass_info()

    def exit(self, code: int = 0) -> None:
        """Terminate the run with an exit code (``exit(0)`` / ``exit(1)``)."""
        self.runner.request_exit(code)

    # -- trueFor (continuously-true gate) ---------------------------------
    def trueFor(self, duration: Any, condval: Any, key: int = 0) -> bool:
        """``trueFor(duration, expr)`` — true once ``expr`` has held true for
        ``duration`` seconds (a stateful head guard)."""
        return self.runner._true_for(duration, condval, key)

    def once(self, condval: Any, duration: Any, key: int = 0) -> bool:
        """``once(expr)`` / ``once(expr, duration)`` — true on the rising edge
        of ``expr``, with an optional cooldown (a stateful head guard)."""
        return self.runner._once(condval, duration, key)

    def again(self, n: Any) -> int:
        """``again(n)`` — re-arm the enclosing ``trueFor`` gate ``n`` times,
        returning the current re-trigger count (1-based)."""
        return self.runner._again(n)


class TriggerVars:
    """Facade over the script-variable store whose writes tag the name as a
    trigger variable and post a trigger-variable event (ER7 ``er.triggerVars``).

    ``er.triggerVars.x = v`` (host side) is ER7's ``er.triggerVars.x = v``:
    it defines ``x`` as a trigger var and fires rules reading ``x``. The value
    lives in the same store as a bare EventScript global, so a rule writing
    ``x = v`` (with ``x`` registered via ``er.triggerVar('x')``) fires too.
    """

    def __init__(self, runner: "EventRunner"):
        object.__setattr__(self, "_runner", runner)

    def __setattr__(self, name: str, value: Any) -> None:
        self._runner._set_trigger_var(name, value)

    def __getattr__(self, name: str) -> Any:
        return self._runner._script_vars.get(name)

    def __setitem__(self, name: str, value: Any) -> None:
        self.__setattr__(name, value)

    def __getitem__(self, name: str) -> Any:
        return self._runner._script_vars[name]

    def get(self, name: str) -> Any:
        return self._runner._script_vars.get(name)


class LocalVars:
    """EventRunner-local persistent variables (``$$var`` / ``$$$var``).

    Writes post a ``__local_var__`` event (so rules reading ``$$name`` re-fire)
    and persist to the runner's ``vars_file`` if one is configured.
    """

    def __init__(self, runner: "EventRunner"):
        object.__setattr__(self, "_runner", runner)

    def __setattr__(self, name: str, value: Any) -> None:
        self._runner._set_local_var(name, value)

    def __getattr__(self, name: str) -> Any:
        return self._runner._get_local_var(name)

    def __setitem__(self, name: str, value: Any) -> None:
        self.__setattr__(name, value)

    def __getitem__(self, name: str) -> Any:
        return self._runner._get_local_var(name)


class SourceTrigger:
    """ER7's ``er.sourceTrigger``: post arbitrary events onto the rule bus."""

    def __init__(self, runner: "EventRunner"):
        self.runner = runner

    def post(self, ev: dict | Event, *args: Any) -> None:
        if isinstance(ev, dict):
            data = dict(ev)
            event_type = data.pop("type")
            self.runner.post(Event(event_type, data))
        else:
            self.runner.post(ev)


class Rule:
    """A compiled, registered rule — the handle returned by ``er.rule``."""

    def __init__(
        self,
        runner: "EventRunner",
        fn: Callable[..., Any],
        source: str,
        group: str | None = None,
        verbosity: str = "normal",
        name: str | None = None,
        syscolor: str | None = None,
        color: str | None = None,
        start_at_load: bool = False,
        disabled: bool = False,
        single: bool = False,
    ):
        self.runner = runner
        self.fn = fn
        self.source = source
        self.group = group
        self.verbosity = verbosity
        self.name = name
        self.syscolor = syscolor
        self.color = color
        self.start_at_load = start_at_load
        self.id = 0  # assigned at registration
        self.result: Any = None
        self.on_done: Callable[[Any], Any] | None = None
        self.disabled = disabled
        self.single = single
        self._tasks: set[asyncio.Task] = set()
        self._post_timers: set[Any] = set()  # future posts to cancel on disable

    def _start_task(self, event: Event | None) -> asyncio.Task | None:
        if self.disabled:
            return None
        if self.single and self._tasks:
            return None  # one run at a time — ignore a re-trigger while running
        task = asyncio.create_task(self._invoke(event))
        self._tasks.add(task)
        task.add_done_callback(self._task_done)
        return task

    def _task_done(self, task: asyncio.Task) -> None:
        """Retire a finished run; report an exception that surfaced after ``await``."""
        self._tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error(
                "rule %d failed: %s", self.id, self.source,
                exc_info=(type(exc), exc, exc.__traceback__),
            )

    def fire(self, event: Event | None = None) -> asyncio.Task | None:
        """Schedule a run (from the event bus)."""
        return self._start_task(event)

    def run(self, event: Event | None = None) -> asyncio.Task | None:
        """Manually fire the rule (evaluates the condition)."""
        return self._start_task(event)

    def start(self, event: Event | None = None) -> asyncio.Task | None:
        """ER7 ``start()``: fire the rule manually."""
        return self._start_task(event)

    def enable(self) -> "Rule":
        self.disabled = False
        return self

    def disable(self) -> "Rule":
        """Disable and cancel any in-flight runs, waits, and future posts."""
        self.disabled = True
        self._cancel_pending()
        return self

    def terminate(self) -> "Rule":
        """Disable and cancel any in-flight runs, waits, and future posts."""
        return self.disable()

    def _cancel_pending(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()
        for handle in list(self._post_timers):
            handle.cancel()
        self._post_timers.clear()

    def state(self) -> str:
        return "disabled" if self.disabled else "enabled"

    def info(self) -> "Rule":
        logger.info("RULE%d [%s] %s", self.id, self.state(), self.source)
        return self

    async def _invoke(self, event: Event | None) -> Any:
        token = _current_rule.set(self)
        color_token = _LOG_COLOR.set(self.color)
        try:
            result = _first_value(await self.fn(self.runner.env, event))
            self.result = result
            if self.on_done is not None:
                res = self.on_done(result)
                if asyncio.iscoroutine(res):
                    await res
            return result
        finally:
            _current_rule.reset(token)
            _LOG_COLOR.reset(color_token)


class Entity:
    """A typed handle to a HASS entity for use inside ``@er.when`` actions."""

    def __init__(self, runner: "EventRunner", entity_id: str):
        self._runner = runner
        self.id = entity_id

    # -- actions (awaitable) --------------------------------------------
    async def on(self) -> None:
        await self._runner.env.act(self.id, "on")

    async def off(self) -> None:
        await self._runner.env.act(self.id, "off")

    async def toggle(self) -> None:
        await self._runner.env.act(self.id, "toggle")

    async def open(self) -> None:
        await self._runner.env.act(self.id, "open")

    async def close(self) -> None:
        await self._runner.env.act(self.id, "close")

    async def set(self, value: Any) -> None:
        await self._runner.env.set_prop(self.id, "value", value)

    # -- property reads (current value) ---------------------------------
    @property
    def value(self) -> Any:
        return self._runner.env.get_prop(self.id, "value")

    @property
    def state(self) -> Any:
        return self._runner.env.get_prop(self.id, "state")

    @property
    def is_on(self) -> bool:
        return self._runner.env.get_prop(self.id, "isOn")

    @property
    def is_off(self) -> bool:
        return self._runner.env.get_prop(self.id, "isOff")

    @property
    def breached(self) -> bool:
        return self._runner.env.get_prop(self.id, "breached")

    @property
    def safe(self) -> bool:
        return self._runner.env.get_prop(self.id, "safe")

    def __repr__(self) -> str:
        return f"Entity({self.id!r})"


class EventRunner:
    """The ``er`` object: evaluates expressions and registers/dispatches rules."""

    def __init__(
        self,
        backend: Any = None,
        builtins: dict[str, Any] | None = None,
        vars_file: str | None = None,
        location: tuple[float, float] | None = None,
    ):
        self.backend = backend if backend is not None else FakeHass()
        set_display_now(self.backend.now)  # log timestamps follow this clock
        self.triggerVars = TriggerVars(self)
        self.localVars = LocalVars(self)
        self.env = Env(self)
        self.sourceTrigger = SourceTrigger(self)
        self.source_trigger = self.sourceTrigger
        self._rules: list[Rule] = []
        self._groups: dict[str, list[Rule]] = {}
        self._event_subs: dict[str, list[Rule]] = {}
        self._tvar_subs: dict[str, list[Rule]] = {}
        self._entity_subs: dict[tuple[str, str], list[Rule]] = {}
        self._entity_props: dict[str, set[str]] = {}
        self._central_subs: dict[tuple[str, str], list[Rule]] = {}
        self._localvar_subs: dict[str, list[Rule]] = {}
        self._bindings: dict[str, Any] = {}
        self._local_vars: dict[str, Any] = {}
        self._script_vars: dict[str, Any] = {}  # ER7 "global EventScript variable" store
        self._trigger_var_names: set[str] = set()  # bare globals tagged as trigger vars
        self._entity_device: dict[str, str | None] = {}
        self._device_entities: dict[str, list[str]] = {}
        self._devices: dict[str, dict[str, Any]] = {}
        self._areas: dict[str, dict[str, Any]] = {}
        self._hass_config: dict[str, Any] = {}
        self._device_table = DeviceTable([], {})
        self._last_event: dict[tuple[str, str], Any] = {}
        self._truefor_states: dict[tuple[int, int], dict[str, Any]] = {}
        self._once_states: dict[tuple[int, int], dict[str, Any]] = {}
        self._catchup_rules: set[int] = set()  # rule ids with a pending %%catchup fire
        self._state_changed_sub = None
        self._event_backend_subs: set[str] = set()
        self._raw_log = False
        self._star_log = False
        self._log_source = False
        self._vars_file = vars_file
        self._tasks: set[asyncio.Task] = set()
        self._timers: list[Any] = []
        self._backend_subs: list[Any] = []
        self._evaluator = Evaluator(builtins)
        self._lat: float | None = None
        self._lon: float | None = None
        self._solar: dict[str, int] = {}
        self._solar_tz: Any = None  # zoneinfo.ZoneInfo for HASS timezone
        self._exit_code: int = 0
        self._exit_handler: Callable[[], None] | None = None
        if location is not None:
            self.set_location(*location)
        if self._vars_file is not None:
            self._load_vars()

    # -- evaluation ------------------------------------------------------
    def eval(self, source: str) -> Any:
        """Register a rule (``cond => action``) or evaluate an expression.

        Top-level ``name = value`` assignments write through ``env`` into the
        script-variable store, so later ``:prop`` objects can resolve to them.
        """
        try:
            return self.rule(source)
        except parser.ParseError:
            return self._evaluator.eval(source, self.env)

    async def eval_async(self, source: str) -> Any:
        """Evaluate a bare expression/statement, awaiting async actions.

        Used for top-level ``:prop`` actions, ``service(...)`` and ``wait(...)``
        statements, which are async and must be awaited to run.
        """
        return await self._evaluator.eval_async(source, self.env)

    def rule(self, source: str, **opts: Any) -> Rule:
        rule_ast = parser.parse_rule(source)
        if _head_has_call(rule_ast.cond):
            raise ValueError(
                "function calls are not allowed in a rule head (scanHead whitelist)"
            )
        rule_ast = ast.Rule(self._freeze_daily_cond(rule_ast.cond), rule_ast.action, single=rule_ast.single)
        trigger_vars = frozenset(self._trigger_var_names)
        fn = self._compile(codegen.generate_rule(rule_ast, trigger_vars))
        return self._add_rule(source, rule_ast.cond, fn, opts, start=opts.get("start", False), single=rule_ast.single)

    def when(self, trigger: str, **opts: Any):
        """Decorator form: register the decorated async function as a rule action.

        ``trigger`` is an EventScript condition; the function is plain Python
        (``async def fn(env[, event])``), giving editor support for the action.
        """

        def decorator(fn: Callable[..., Any]) -> Rule:
            return self._register_python_rule(trigger, fn, opts)

        return decorator

    def _register_python_rule(self, trigger: str, fn: Callable[..., Any], opts: dict[str, Any]) -> Rule:
        cond = self._parse_condition(trigger)
        trigger_vars = frozenset(self._trigger_var_names)
        py_src = codegen.generate_python_action_rule(cond, trigger_vars)
        namespace = dict(self._evaluator.builtins)
        namespace["_action"] = _make_action(fn)
        exec(compile(py_src, "<rule>", "exec"), namespace)
        return self._add_rule(trigger, cond, namespace["_rule"], opts, start=opts.get("start", False))

    def _parse_condition(self, source: str) -> ast.Expr:
        stmts = parser.parse(f"return {source}")
        return stmts[0].values[0]

    def _add_rule(self, source: str, cond: ast.Expr, fn: Callable[..., Any], opts: dict[str, Any], start: bool = False, single: bool = False) -> Rule:
        rule = Rule(
            self, fn, source,
            group=opts.get("group"),
            verbosity=opts.get("verbosity", "normal"),
            name=opts.get("name"),
            syscolor=opts.get("syscolor"),
            color=opts.get("color"),
            start_at_load=start,
            disabled=opts.get("disabled", False),
            single=single,
        )
        rule.id = len(self._rules) + 1
        self._rules.append(rule)
        if rule.group is not None:
            self._groups.setdefault(rule.group, []).append(rule)
        trigger_vars = frozenset(self._trigger_var_names)
        for kind, name in self._scan(cond, trigger_vars):
            if kind == "event":
                self._event_subs.setdefault(name, []).append(rule)
                self._subscribe_event(name)
            elif kind == "tvar":
                self._tvar_subs.setdefault(name, []).append(rule)
            elif kind == "entity_prop":
                self._subscribe_entity_prop(rule, name[0], name[1])
            elif kind == "localvar":
                self._localvar_subs.setdefault(name, []).append(rule)
            elif kind == "central":
                event_id = self._event_id(name)
                self._central_subs.setdefault((event_id, "centralSceneEvent"), []).append(rule)
            elif kind == "daily":
                for t in name:
                    self._schedule_daily_expr(rule, t)
                if opts.get("catchup") and any(self._daily_passed(t) for t in name):
                    self._catchup_rules.add(rule.id)
                    rule.fire(Event("daily", {"catchup": True}))  # catch up a missed firing
            elif kind == "interval":
                seconds = self._const(name)
                if seconds is not None:
                    self._schedule_interval(rule, seconds)
            elif kind == "between":
                start, stop = self._const(name[0]), self._const(name[1])
                if start is not None and stop is not None:
                    self._schedule_between(rule, start, stop)
        return rule

    def get_group(self, name: str) -> list[Rule]:
        return list(self._groups.get(name, ()))

    def start_rules(self) -> None:
        """Evaluate all ``start``-flagged rules once (the ER7 ``.start()`` pattern)."""
        for rule in self._rules:
            if rule.start_at_load:
                rule.start(Event("startup", {}))

    def enable_group(self, name: str) -> None:
        for rule in self.get_group(name):
            rule.enable()

    def disable_group(self, name: str) -> None:
        for rule in self.get_group(name):
            rule.disable()

    def _compile(self, py_src: str) -> Callable[..., Any]:
        namespace = dict(self._evaluator.builtins)
        exec(compile(py_src, "<rule>", "exec"), namespace)
        return namespace["_rule"]

    # -- trigger discovery ----------------------------------------------
    def _scan(self, expr: ast.Expr, trigger_vars: frozenset[str]):
        if isinstance(expr, ast.Daily):
            yield ("daily", expr.times)
        elif isinstance(expr, ast.Interval):
            yield ("interval", expr.seconds)
        elif isinstance(expr, ast.Between):
            yield ("between", (expr.start, expr.stop))
        elif isinstance(expr, ast.Event):
            yield ("event", expr.name)
        elif isinstance(expr, ast.Property):
            if expr.name == "trigger":
                # ``obj:prop:trigger`` — subscribe to ``prop``, fire on any value.
                inner = expr.obj
                if isinstance(inner, ast.Property):
                    yield from self._scan(inner, trigger_vars)
                else:
                    name = _entity_name(inner)
                    if name is not None:
                        yield ("entity_prop", (name, "value"))
            elif isinstance(expr.obj, ast.Table):
                for key, value in expr.obj.fields:
                    if key is None:
                        sub = _entity_name(value)
                        if sub is not None:
                            yield ("entity_prop", (sub, expr.name))
            else:
                name = _entity_name(expr.obj)
                if name is not None:
                    if expr.name in ("central", "centralSceneEvent", "key"):
                        yield ("central", name)
                    else:
                        yield ("entity_prop", (name, expr.name))
        elif isinstance(expr, ast.GlobalVar):
            yield ("localvar", expr.name)
        elif isinstance(expr, ast.Name) and expr.name in trigger_vars:
            yield ("tvar", expr.name)
        elif isinstance(expr, ast.Binary):
            yield from self._scan(expr.left, trigger_vars)
            yield from self._scan(expr.right, trigger_vars)
        elif isinstance(expr, ast.Unary):
            yield from self._scan(expr.operand, trigger_vars)
        elif isinstance(expr, ast.Call):
            for arg in expr.args:
                yield from self._scan(arg, trigger_vars)
        elif isinstance(expr, ast.Attr):
            yield from self._scan(expr.obj, trigger_vars)
        elif isinstance(expr, ast.Index):
            yield from self._scan(expr.obj, trigger_vars)
            yield from self._scan(expr.index, trigger_vars)
        elif isinstance(expr, ast.Table):
            for key, value in expr.fields:
                if key is not None:
                    yield from self._scan(key, trigger_vars)
                yield from self._scan(value, trigger_vars)

    # -- entity bindings and property access -----------------------------
    def defvars(self, bindings: dict[str, Any]) -> None:
        """Bind names to entity ids (or lists of entity ids), ER7's HomeTable."""
        self._bindings.update(bindings)

    def register_function(self, name: str, fn: Any) -> "EventRunner":
        """Bind a Python callable as a bare EventScript global (the FFI).

        ``er.register_function('floor', math.floor)`` makes ``floor(...)``
        available in rules. The ES-side equivalent is the ``%%python``
        directive (``%%python floor=math.floor``).
        """
        self._evaluator.builtins[name] = fn
        return self

    def triggerVar(self, name: str, init: Any = None) -> "EventRunner":
        """Register a bare EventScript global ``name`` as a trigger variable
        (ER7 ``er.triggerVar``): writes to ``name`` from a rule post an internal
        event, so ``name`` can be used as a trigger.

        Unlike ``$var`` (the persistent file store), trigger vars are plain
        in-memory globals. Optional ``init`` sets the initial value without
        firing rules.
        """
        self._trigger_var_names.add(name)
        if init is not None:
            self._script_vars[name] = init
        return self

    def _set_trigger_var(self, name: str, value: Any) -> None:
        """Set a trigger var from the host (``er.triggerVars.x = v``): tag the
        name, store the value, and fire rules reading ``name``."""
        self._trigger_var_names.add(name)
        self._script_vars[name] = value
        self.post(Event(_TriggerVarEvent, {"name": name, "value": value}))

    def entity(self, entity_id: str) -> "Entity":
        """Return a typed handle to an entity, for use inside ``@er.when`` actions."""
        return Entity(self, entity_id)

    # -- device association (HASS registries) ---------------------------
    async def refresh_registry(self) -> None:
        """Fetch the HASS entity/device registries and build association maps.

        Entity -> device is a startup snapshot; new devices/entities added to
        HASS after startup appear after the next call (or a restart).
        """
        entries = await self.backend.get_entity_registry()
        self._entity_device = {eid: e.get("device_id") for eid, e in entries.items()}
        inverted: dict[str, list[str]] = {}
        for entity_id, device_id in self._entity_device.items():
            if device_id is not None:
                inverted.setdefault(device_id, []).append(entity_id)
        self._device_entities = inverted
        self._devices = await self.backend.get_device_registry()
        self._areas = await self.backend.get_area_registry()
        self._hass_config = await self.backend.get_config()
        # Some integrations (Hue) put ``device_class`` on the state attributes
        # rather than the registry entry; fall back so facets classify correctly.
        fallback: dict[str, str] = {}
        for entity_id in entries:
            state = self.backend.get_state_sync(entity_id)
            dc = state.attributes.get("device_class") if state else None
            if dc:
                fallback[entity_id] = dc
        self._device_table = DeviceTable.from_registries(entries, self._devices, fallback)

    def device_of(self, entity_id: str) -> str | None:
        """Return the ``device_id`` an entity belongs to, or ``None``."""
        return self._entity_device.get(entity_id)

    def device_entities(self, entity_id: str) -> list[str]:
        """Return every entity id on the same device as ``entity_id``.

        Orphaned entities yield just themselves.
        """
        device_id = self._entity_device.get(entity_id)
        if device_id is None:
            return [entity_id]
        return list(self._device_entities.get(device_id, ()))

    def entities_of(self, device: Any) -> Table:
        """Every entity id on ``device`` as a list (``device_id=…`` / auto-name / binding)."""
        dev = self._resolve_device(device) if isinstance(device, str) else None
        if dev is None:
            return Table()
        return Table([e.entity_id for e in dev.entities])

    def has_facet(self, device: Any, facet: str) -> bool:
        """True when ``device`` has an entity providing ``facet``
        (``hasFacet(dev, 'bat')`` → it has a battery)."""
        dev = self._resolve_device(device) if isinstance(device, str) else None
        return dev is not None and dev.facet_entity(facet) is not None

    def hass_info(self) -> Table:
        """The HASS instance config as a table (``version``, ``name``, ``timezone``,
        ``latitude``/``longitude``/``elevation``, ``currency``)."""
        cfg = self._hass_config
        return Table(
            [],
            {
                "version": cfg.get("version"),
                "name": cfg.get("location_name"),
                "timezone": cfg.get("time_zone"),
                "latitude": cfg.get("latitude"),
                "longitude": cfg.get("longitude"),
                "elevation": cfg.get("elevation"),
                "currency": cfg.get("currency"),
            },
        )

    def get_devices(self) -> Table:
        """All devices as a list of tables: ``{id, name, room, type, entities, facets, actions, props}``."""
        result = Table()
        for dev in self._device_table.all():
            primary = dev.primary_entity()
            domain = primary.split(".", 1)[0] if primary else ""
            result.array.append(
                Table(
                    [],
                    {
                        "id": dev.id,
                        "name": dev.name,
                        "room": self._area_name(dev.area_id),
                        "type": dev.primary_type(),
                        "entities": Table([e.entity_id for e in dev.entities]),
                        "facets": Table(dev.facets()),
                        "actions": self._entity_actions(domain) if domain else Table(),
                        "props": Table(sorted({"value", "state", "isOn", "isOff"} | set(dev.facets()))),
                    },
                )
            )
        return result

    def service_calls(self, domain: Any = None, service: Any = None) -> Table:
        """Recorded service calls as tables ``{domain, service, data}``.

        ``serviceCalls('light', 'turn_on')`` filters by domain/service; used by
        offline tests to assert which HASS services a rule invoked. Nested
        dicts/lists (e.g. ``data``) are converted to EventScript tables, so
        ``.data.entity_id`` works.
        """

        def deep(value: Any) -> Any:
            if isinstance(value, dict):
                return Table([], {k: deep(v) for k, v in value.items()})
            if isinstance(value, (list, tuple)):
                return Table([deep(v) for v in value])
            return value

        rows = []
        for call in getattr(self.backend, "calls", ()):
            if domain is not None and call.get("domain") != domain:
                continue
            if service is not None and call.get("service") != service:
                continue
            rows.append(deep(call))
        return Table(rows)

    def device_facets(self, device: Any) -> Table:
        """The facet names a device supports as a list (``facets(dev)``)."""
        dev = self._resolve_device(device) if isinstance(device, str) else None
        if dev is None:
            return Table()
        return Table(dev.facets())

    def device_actions(self, device: Any) -> Table:
        """The verbs a device supports as a list (``actions(dev)``) — from its
        primary entity's domain (``:on``/``:off``/``:play``/…)."""
        dev = self._resolve_device(device) if isinstance(device, str) else None
        if dev is None or dev.primary_entity() is None:
            return Table()
        return self._entity_actions(dev.primary_entity().split(".", 1)[0])

    def device_props(self, device: Any) -> Table:
        """The readable properties a device supports (``props(dev)``): the generic
        ``value``/``state``/``isOn``/``isOff`` tests plus its facet names."""
        dev = self._resolve_device(device) if isinstance(device, str) else None
        if dev is None:
            return Table()
        return Table(sorted({"value", "state", "isOn", "isOff"} | set(dev.facets())))

    def lookup_device(self, room: Any = "", type_: Any = "", name: Any = "") -> str | None:
        """Return the ``device_id=…`` of the first device matching the criteria.

        ``room`` matches the area name (or its auto-name), ``type`` matches an
        entity's ``<domain>_<device_class>`` type or its bare domain, and
        ``name`` matches the device name (or auto-name). Empty criteria match
        anything.
        """
        room = "" if room is None else str(room)
        type_ = "" if type_ is None else str(type_)
        name = "" if name is None else str(name)
        for dev in self._device_table.all():
            if name and dev.name != name and to_identifier(dev.name) != name:
                continue
            if room:
                area = self._area_name(dev.area_id)
                if area != room and to_identifier(area or "") != room:
                    continue
            if type_ and not any(e.type == type_ or e.domain == type_ for e in dev.entities):
                continue
            return dev.id
        return None

    def entity_info(self, entity: Any) -> Table | None:
        """Inspect an entity id: id / domain / type / device / state / attributes / actions.

        Returns ``nil`` when ``entity`` is not a ``domain.entity`` id.
        """
        if not isinstance(entity, str) or "." not in entity:
            return None
        domain = entity.split(".", 1)[0]
        state = self.backend.get_state_sync(entity)
        raw_device = self._entity_device.get(entity)
        return Table(
            [],
            {
                "id": entity,
                "domain": domain,
                "type": self._entity_type(entity),
                "device": device_id(raw_device) if raw_device else None,
                "state": state.state if state else None,
                "attributes": (
                    Table([], dict(state.attributes)) if state else Table([], {})
                ),
                "actions": self._entity_actions(domain),
            },
        )

    def _entity_type(self, entity_id: str) -> str | None:
        """The entity's ``<domain>_<device_class>`` type string, or ``None``."""
        raw = self._entity_device.get(entity_id)
        if raw is None:
            return None
        dev = self._device_table.by_id(device_id(raw))
        if dev is None:
            return None
        for e in dev.entities:
            if e.entity_id == entity_id:
                return e.type
        return None

    def _entity_actions(self, domain: str) -> Table:
        """The EventScript verbs available on ``domain`` (sorted list).

        The generic ``on``/``off``/``toggle``/``start``/``kill`` verbs only apply
        to controllable domains; sensors/binary sensors have none.
        """
        actions = set(_ACTION_SERVICE_BY_DOMAIN.get(domain, {}))
        if domain in _CONTROLLABLE_DOMAINS:
            actions.update(_ACTION_SERVICE)
        return Table(sorted(actions))

    @property
    def devices(self) -> DeviceTable:
        """The auto-generated device table (HomeTable)."""
        return self._device_table

    def device(self, name_or_id: str) -> Device | None:
        """Resolve a device by auto-name, HASS name, or ``device_id=…`` id."""
        return self._device_table.by_name(name_or_id) or self._device_table.by_id(name_or_id)

    def _area_name(self, area_id: str | None) -> str | None:
        """Resolve an ``area_id`` to its area name, or ``None``."""
        if not area_id:
            return None
        return (self._areas.get(area_id) or {}).get("name")

    def list_devices(self, with_entities: bool = False) -> int:
        """Log the device table (optionally with each device's entities).

        Returns the number of devices logged.
        """
        devices = self._device_table.all()
        for dev in devices:
            room = self._area_name(dev.area_id) or dev.area_id or "-"
            logger.info("%s  %s  %s", dev.name, dev.id, room)
            if with_entities:
                for entity in dev.entities:
                    logger.info(
                        "    %s  %s [%s]",
                        entity.entity_id,
                        entity.type,
                        entity.facet or "-",
                    )
        return len(devices)

    def make_hometable(self) -> str:
        """Log (and return) a hometable grouping devices by room.

        Each room becomes a top-level assignment (``livingRoom = { … }``) whose
        keys are the device names (sanitized, deduped **within the room**) and
        whose values are the ``device_id=…`` strings, so ``kitchen.light:isOn``
        resolves as a dotted path. Rooms without an area use ``noRoom``.
        """
        by_room: dict[str, list[Device]] = {}
        for dev in self._device_table.all():
            room = self._area_name(dev.area_id) or "No room"
            by_room.setdefault(room, []).append(dev)

        lines = ["-- hometable (grouped by room)"]
        used_rooms: set[str] = set()
        for room in sorted(by_room):
            room_id = to_identifier(room)
            base = room_id
            i = 2
            while room_id in used_rooms:
                room_id = f"{base}_{i}"
                i += 1
            used_rooms.add(room_id)
            lines.append(f"{room_id} = {{")
            used_devices: set[str] = set()
            for dev in sorted(by_room[room], key=lambda d: d.name):
                dev_id = to_identifier(dev.name)
                base = dev_id
                i = 2
                while dev_id in used_devices:
                    dev_id = f"{base}_{i}"
                    i += 1
                used_devices.add(dev_id)
                dev_type = dev.primary_type()
                comment = f"  -- {dev_type}" if dev_type else ""
                lines.append(f"  {dev_id} = {dev.id!r},{comment}")
            lines.append("}")

        text = "\n".join(lines)
        for line in lines:
            logger.info("%s", line)
        return text

    # -- persistent file variables ($var) -------------------------------
    def _get_local_var(self, name: str) -> Any:
        return self._local_vars.get(name)

    def _set_local_var(self, name: str, value: Any) -> None:
        self._local_vars[name] = value
        self._save_vars()
        self.post(Event("__local_var__", {"name": name, "value": value}))

    def _load_vars(self) -> None:
        try:
            with open(self._vars_file, encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            return  # first run — no file yet
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("vars file %s is corrupt (%s); ignoring it", self._vars_file, exc)
            return
        if isinstance(data, dict):
            self._local_vars.update(data)

    def _save_vars(self) -> None:
        if self._vars_file is None:
            return
        # Atomic replace so an interrupted write can't leave a corrupt file.
        tmp = self._vars_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._local_vars, fh, indent=2)
        os.replace(tmp, self._vars_file)

    def _resolve_entities(self, name: Any) -> list[str]:
        if name is None:
            return []
        if isinstance(name, (list, tuple)):
            return list(name)
        if isinstance(name, str):
            if "." in name:
                value = self._lookup_binding(name.split("."))
                if isinstance(value, str):
                    return [value]
                if isinstance(value, (list, tuple)):
                    return list(value)
            return [name]  # raw entity id (e.g. 'light.kitchen')
        return []  # a Table (e.g. hometable room) is not an entity id

    def _lookup_binding(self, parts: list[str]) -> Any:
        """Walk a dotted path (``kitchen.sensor``) through nested tables.

        The head may be a bare-assigned script var (the primary binding) or a
        ``defvars`` (Python API) entry holding a dict/Table. Returns ``None``
        when the head is undefined, so the caller falls back to treating the
        dotted path as a raw entity id.
        """
        value = self._script_vars.get(parts[0])  # file assignment overrides config
        if value is None:
            value = self._bindings.get(parts[0])
        for part in parts[1:]:
            if isinstance(value, dict):
                value = value.get(part)
            elif isinstance(value, Table):
                value = value.hash.get(part)
            else:
                return None
        return value

    def _resolve_device(self, name: Any) -> Device | None:
        """Resolve a device reference (a string value) to a Device, or None.

        Accepted strings: ``device_id=…``, ``room/name`` (a device in that
        area), a dotted ``room.device`` path, or a device name (auto-name or
        raw HASS name). A bare name resolves to its bound value before this is
        called (see the codegen), so device names never act as reserved
        identifiers.
        """
        if not isinstance(name, str):
            return None
        if name.startswith("device_id="):
            return self._device_table.by_id(name)
        if "/" in name:
            room, devname = name.split("/", 1)
            return self._room_device(room, devname)
        if "." in name:
            value = self._lookup_binding(name.split("."))
            if isinstance(value, str):
                return self._resolve_device(value)
            return None
        return self._device_table.by_name(name)

    def _room_device(self, room: str, devname: str) -> Device | None:
        """Find a device named ``devname`` in area ``room`` (``"/name"`` = no area)."""
        area_ids = {
            aid
            for aid, meta in self._areas.items()
            if meta.get("name") == room or to_identifier(meta.get("name", "")) == room
        }
        for dev in self._device_table.all():
            if room and dev.area_id not in area_ids:
                continue
            if not room and dev.area_id:
                continue  # "/name" matches only devices with no area
            if dev.name == devname or to_identifier(dev.name) == devname:
                return dev
        return None

    def _device_class(self, device: Any) -> str | None:
        """The device's class string: its primary entity's ``type``."""
        dev = self._resolve_device(device) if isinstance(device, str) else None
        if dev is None:
            return None
        entity = dev.primary_entity()
        if entity is None:
            return None
        for info in dev.entities:
            if info.entity_id == entity:
                return info.type
        return None

    def _parent(self, entity: Any) -> str | None:
        """The ``device_id=…`` of an entity's device, or ``None`` if orphaned."""
        if not isinstance(entity, str):
            return None
        did = self._entity_device.get(entity)
        return device_id(did) if did else None

    def _target_entities(self, obj: Any, prop: str | None = None) -> list[str]:
        """Resolve a rule object to concrete entity ids (device or entity binding)."""
        if obj is None:
            return []
        if isinstance(obj, (list, tuple)):
            entities: list[str] = []
            for item in obj:
                entities.extend(self._target_entities(item, prop))
            return entities
        device = self._resolve_device(obj)
        if device is not None:
            entity = device.facet_entity(prop) if prop else None
            entity = entity or device.primary_entity()
            return [entity] if entity else []
        return self._resolve_entities(obj)

    def _event_id(self, obj: str) -> str:
        """The sourceTrigger id a name refers to (device id, binding value, or raw)."""
        device = self._resolve_device(obj)
        if device is not None:
            return device.id
        value = self._script_vars.get(obj)  # file assignment overrides config
        if value is None:
            value = self._bindings.get(obj)
        return value if isinstance(value, str) else obj

    def _reduce_list(self, names: list[str], name: str) -> Any:
        """Read a property across a list of entity/device references (reduce).

        ``mapAnd``/``mapOr`` props reduce to a bool; anything else maps to a
        1-based list of per-entity values. Each item may be an entity reference
        (raw id / binding) or a device reference (``device_id=…`` / auto-name /
        dotted room.device path), resolved through its facet like ``:prop`` on a
        single device.
        """
        reads: list[tuple[str, str]] = []  # (entity_id, read_prop)
        for item in names:
            device = self._resolve_device(item)
            if device is not None:
                entity = device.facet_entity(name)
                if entity is not None:
                    reads.append((entity, facet_property(name)))
                else:
                    entity = device.primary_entity()
                    if entity is not None:
                        reads.append((entity, name))
            else:
                for entity in self._resolve_entities(item):
                    reads.append((entity, name))
        if name in _LIST_ANY:
            return any(self._read_prop(e, p) for e, p in reads)
        if name in _LIST_ALL:
            return all(self._read_prop(e, p) for e, p in reads)
        return Table([self._read_prop(e, p) for e, p in reads], {})

    def _get_prop(self, obj: str, name: str) -> Any:
        if isinstance(obj, (list, tuple)):
            return self._reduce_list(obj, name)
        if name == "key":
            # ER7 :key — the centralSceneEvent's ``"keyId:keyAttr"`` string.
            value = self._last_event.get((self._event_id(obj), "centralSceneEvent"))
            return _format_key(value)
        if name in ("central", "centralSceneEvent"):
            return self._last_event.get((self._event_id(obj), "centralSceneEvent"))
        device = self._resolve_device(obj)
        if device is not None:
            entity = device.facet_entity(name)
            if entity is not None:
                return self._read_prop(entity, facet_property(name))
            entity = device.primary_entity()
            return self._read_prop(entity, name) if entity else None
        entities = self._resolve_entities(obj)
        if len(entities) > 1:
            raise NotImplementedError(f"list aggregate {name!r} not supported")
        return self._read_prop(entities[0], name) if entities else None

    def _read_prop(self, entity_id: str, name: str) -> Any:
        return self._read_state_prop(entity_id, self.backend.get_state_sync(entity_id), name)

    def _read_state_prop(self, entity_id: str, state: State | None, name: str) -> Any:
        if state is None:
            return None
        domain = entity_id.split(".", 1)[0]
        s = state.state
        # ``:value`` is the ER7 "main value": an alias for the domain's real
        # property (brightness for a dimmable light, position for a cover).
        if name == "value":
            name = _value_prop_name(domain, state)
        if name == "state":
            # HASS ``state`` is a string whose meaning varies by domain; coerce it
            # like ``:value``: on/off -> bool, numeric -> float, else the string.
            # ``unavailable`` / ``unknown`` are neither on nor off, so stay falsy.
            if s in ("unavailable", "unknown"):
                return None
            return _coerce_value(s)
        if name == "isOn":
            return s == "on"
        if name == "isOff":
            return s == "off"
        if name == "breached":
            return s in ("on", "open", "unlocked")
        if name == "safe":
            return s not in ("on", "open", "unlocked")
        if name == "isOpen":
            return s == "open"
        if name == "isClosed":
            return s == "closed"
        if name == "brightness":
            # ER7 :brightness is 0-100 — the same as :value, not HASS's 0-255.
            attr = _PROP_ATTRIBUTE.get("brightness", "brightness")
            if domain == "light":
                return _brightness_pct(state.attributes.get(attr, 0))
            return state.attributes.get(attr)
        if name == "volume":
            # ER7 :volume is 0-100, scaled from HASS's 0-1 volume_level.
            attr = _PROP_ATTRIBUTE.get("volume", "volume_level")
            if domain == "media_player":
                return _level_pct(state.attributes.get(attr, 0))
            return state.attributes.get(attr)
        if name == "value":
            # No alias matched (switch, sensor, climate, …): the coerced state.
            return _coerce_value(s)
        # Attribute-backed props (temp/position/color/…) read their raw HASS
        # field; a state-backed field is coerced, an attribute is not.
        field = _property_field(entity_id, name, state)
        raw = _raw_field_value(state, field)
        return _coerce(raw) if field == "state" else raw

    def _prop_action(self, name: str) -> Any:
        """A user-registered custom ``:name = value`` handler, or ``None``.

        Registered in EventScript as ``ER.propAction = {}`` then
        ``ER.propAction.name = fn``; it overrides the built-in write.
        """
        table = getattr(self.env.ER, "propAction", None)
        if isinstance(table, Table):
            return table.hash.get(name)
        return None

    async def _set_prop(self, obj: str, name: str, value: Any) -> Any:
        handler = self._prop_action(name)
        if handler is not None:
            result = handler(obj, value)
            if inspect.isawaitable(result):
                result = await result
            return result
        for entity_id in self._target_entities(obj, name):
            await self._write_prop(entity_id, name, value)
        return None

    async def _write_prop(self, entity_id: str, name: str, value: Any) -> None:
        """Write one entity property, mapping domain-specific props to services."""
        domain = entity_id.split(".", 1)[0]
        if name == "value":
            await self._set_value(entity_id, value)
            return
        if name == "position" and domain == "cover":
            await self.backend.call_service(
                "cover", "set_cover_position", {"entity_id": entity_id, "position": value}
            )
            return
        if name == "brightness" and domain == "light":
            await self.backend.call_service(
                "light", "turn_on", {"entity_id": entity_id, "brightness": _pct_to_255(value)}
            )
            return
        if name == "temp" and domain == "climate":
            await self.backend.call_service(
                "climate", "set_temperature", {"entity_id": entity_id, "temperature": value}
            )
            return
        if name == "color" and domain == "light":
            await self.backend.call_service(
                "light", "turn_on", {"entity_id": entity_id, "rgb_color": value}
            )
            return
        if name == "temperature" and domain == "light":
            await self.backend.call_service(
                "light", "turn_on", {"entity_id": entity_id, "color_temp": value}
            )
            return
        if name == "effect" and domain == "light":
            await self.backend.call_service(
                "light", "turn_on", {"entity_id": entity_id, "effect": value}
            )
            return
        if name == "volume" and domain == "media_player":
            await self.backend.call_service(
                "media_player", "volume_set",
                {"entity_id": entity_id, "volume_level": _pct_to_level(value)},
            )
            return
        # Generic attribute write (attribute name may differ from the prop name).
        attr = _PROP_ATTRIBUTE.get(name, name)
        state = self.backend.get_state_sync(entity_id)
        current = state.state if state else ""
        attrs = dict(state.attributes) if state else {}
        attrs[attr] = value
        await self.backend.set_state_async(entity_id, current, attrs)

    async def _set_value(self, entity_id: str, value: Any) -> None:
        """Write ``:value``: domain-aware (light/cover), else set the state."""
        domain = entity_id.split(".", 1)[0]
        if domain == "light":
            if isinstance(value, bool):
                service = "turn_on" if value else "turn_off"
                await self.backend.call_service("light", service, {"entity_id": entity_id})
                return
            pct = _as_number(value)
            if pct is not None:
                if pct <= 0:
                    await self.backend.call_service("light", "turn_off", {"entity_id": entity_id})
                else:
                    await self.backend.call_service(
                        "light", "turn_on", {"entity_id": entity_id, "brightness": _pct_to_255(pct)}
                    )
                return
        if domain == "cover":
            if isinstance(value, bool):
                service = "open_cover" if value else "close_cover"
                await self.backend.call_service("cover", service, {"entity_id": entity_id})
                return
            pct = _as_number(value)
            if pct is not None:
                await self.backend.call_service(
                    "cover", "set_cover_position",
                    {"entity_id": entity_id, "position": max(0, min(100, pct))},
                )
                return
        await self.backend.set_state_async(entity_id, _encode_state(value))

    async def _act(self, obj: str, name: str) -> None:
        for entity_id in self._target_entities(obj):
            domain = entity_id.split(".", 1)[0]
            service = (
                _ACTION_SERVICE_BY_DOMAIN.get(domain, {}).get(name)
                or _ACTION_SERVICE.get(name, name)
            )
            await self.backend.call_service(domain, service, {"entity_id": entity_id})

    async def call_hass_service(self, name: str, data: Any = None) -> None:
        """Call a raw HASS service (``domain.service``) with optional data."""
        if not isinstance(name, str) or "." not in name:
            raise ValueError(f"service() expects 'domain.service', got {name!r}")
        domain, service = name.split(".", 1)
        if data is None:
            payload: dict[str, Any] = {}
        elif isinstance(data, Table):
            payload = dict(data.hash)
        elif isinstance(data, dict):
            payload = dict(data)
        else:
            raise TypeError(f"service() data must be a table or dict, got {type(data).__name__}")
        await self.backend.call_service(domain, service, payload)

    def _subscribe_entity_prop(self, rule: Rule, binding_name: str, prop: str) -> None:
        # A bare name resolves to its bound value (script var or defvars), the
        # same way the codegen evaluates the ``:prop`` object.
        value = self._script_vars.get(binding_name)
        if value is None:
            value = self._bindings.get(binding_name)
        if isinstance(value, str):
            binding_name = value
        device = self._resolve_device(binding_name)
        if device is not None:
            facet_entity = device.facet_entity(prop)
            entity = facet_entity or device.primary_entity()
            if entity is None:
                return
            read_prop = facet_property(prop) if facet_entity is not None else prop
            self._subscribe_field(rule, entity, read_prop)
        else:
            for entity_id in self._resolve_entities(binding_name):
                self._subscribe_field(rule, entity_id, prop)
        self._subscribe_state_changed()

    def _subscribe_field(self, rule: Rule, entity_id: str, prop: str) -> None:
        field = _property_field(entity_id, prop, self.backend.get_state_sync(entity_id))
        self._entity_subs.setdefault((entity_id, field), []).append(rule)
        self._entity_props.setdefault(entity_id, set()).add(field)

    def _subscribe_backend(self, name: str, handler: Callable[[Event], None]) -> Any:
        """Subscribe ``handler`` to a HASS event, tracked for ``shutdown()``."""
        sub = self.backend.subscribe(name, handler)
        self._backend_subs.append(sub)
        return sub

    def _subscribe_state_changed(self) -> None:
        if self._state_changed_sub is None:
            self._state_changed_sub = self._subscribe_backend(
                "state_changed", self._on_state_changed
            )

    def _subscribe_event(self, name: str) -> None:
        """Subscribe to a HASS custom event type once, routing it to the bus.

        ``device`` is EventRunner's internal sourceTrigger type (materialized from
        ``state_changed``), so it is not a HASS event and needs no subscription.
        """
        if name == "device":
            return
        if name in self._event_backend_subs:
            return
        self._event_backend_subs.add(name)
        self._subscribe_backend(name, self._on_custom_event)

    def _on_custom_event(self, event: Event) -> None:
        self._log_raw_event(event)
        self.post(event)

    def _on_state_changed(self, event: Event) -> None:
        self._log_raw_event(event)
        entity_id = event.data.get("entity_id")

        # Materialize one device sourceTrigger per changed raw field.
        fields = self._entity_props.get(entity_id)
        if fields:
            old = _as_state(event.data.get("old_state"))
            new = _as_state(event.data.get("new_state"))
            did = self._entity_device.get(entity_id)
            for field in fields:
                if _raw_field_value(old, field) != _raw_field_value(new, field):
                    self.post(
                        Event(
                            "device",
                            {
                                "id": f"device_id={did}" if did else None,
                                "property": f"{entity_id}:{field}",
                                "value": _raw_field_value(new, field),
                            },
                        )
                    )

    # -- time scheduling -------------------------------------------------
    def _const(self, expr: ast.Expr) -> Any:
        return expr.value if isinstance(expr, ast.Num) else None

    def _now_secs(self) -> int:
        return int(self.backend.now()) % 86400

    def _now_value(self) -> int:
        """Current time-of-day in seconds since midnight (full-second resolution)."""
        return int(self.backend.now()) % 86400

    def _midnight_value(self) -> int:
        """Long time (local epoch) of the last midnight; ``midnight + now`` is now."""
        now = int(self.backend.now())
        return now - (now % 86400)

    def _long_now(self) -> float:
        return self.backend.now()

    def _next_time_of_day(self, seconds: float) -> float:
        """Long time of the next ``seconds`` time-of-day (today or tomorrow)."""
        now = self.backend.now()
        target = self._midnight(now) + (seconds % 86400.0)
        if target <= now:
            target += 86400.0
        return target

    def _next_solar(self, name: str) -> float | None:
        """Long time of the next solar event (``n/sunset`` etc.)."""
        now = self.backend.now()
        today = self._date_of(now)
        for offset in (0, 1, 2):
            secs = self._solar_for(name, today + timedelta(days=offset))
            if secs is None:
                continue
            target = self._midnight(now) + offset * 86400.0 + secs
            if target > now:
                return target
        return None

    def _date_of(self, now: float) -> date:
        return date(1970, 1, 1) + timedelta(days=int(now) // 86400)

    def _midnight(self, now: float) -> float:
        return now - (now % 86400.0)

    # -- solar (sunrise/sunset/dawn/dusk) --------------------------------
    def set_location(self, lat: float, lon: float) -> None:
        """Set the coordinates for solar constants; recompute immediately."""
        self._lat = float(lat)
        self._lon = float(lon)
        self._refresh_solar()
        self._start_midnight_refresh()

    def set_timezone(self, time_zone: str) -> None:
        """Use HASS's timezone for solar calculations (ignored if unknown)."""
        try:
            self._solar_tz = _zoneinfo.ZoneInfo(time_zone)
        except (KeyError, ValueError, _zoneinfo.ZoneInfoNotFoundError):
            self._solar_tz = None
        self._refresh_solar()

    def request_exit(self, code: int = 0) -> None:
        """Ask the embedding app to stop, recording an exit code (``exit(n)``)."""
        self._exit_code = int(code)
        if self._exit_handler is not None:
            self._exit_handler()

    @property
    def exit_code(self) -> int:
        """The exit code requested via ``exit(n)`` (default ``0``)."""
        return self._exit_code

    def _refresh_solar(self) -> None:
        if self._lat is None or self._lon is None:
            self._solar = {}
            return
        times = sun_times(self._lat, self._lon, self._date_of(self.backend.now()), self._solar_tz)
        self._solar = {k: v for k, v in times.items() if v is not None}

    def _start_midnight_refresh(self) -> None:
        if self._lat is None or self._lon is None:
            return
        delay = _next_daily(self.backend.now(), 0)
        self._schedule(delay, self._on_midnight)

    def _on_midnight(self) -> None:
        self._refresh_solar()
        self._start_midnight_refresh()

    def _solar_for(self, name: str, d: date) -> int | None:
        if self._lat is None or self._lon is None:
            return None
        return sun_times(self._lat, self._lon, d).get(name)

    def _schedule(self, delay: float, callback: Callable[[], None]) -> Any:
        """Schedule a time callback, tracked (and self-removing) for shutdown."""
        holder: list[Any] = []

        def run_once() -> None:
            if holder and holder[0] in self._timers:
                self._timers.remove(holder[0])
            callback()

        handle = self.backend.call_later(delay, run_once)
        holder.append(handle)
        self._timers.append(handle)
        return handle

    def _freeze_daily(self, expr: ast.Expr) -> ast.Expr:
        """Substitute ``now`` in a ``@`` time expression with the current time-of-day.

        ``now`` is dynamic, so ``@now+5`` would otherwise re-arm to "5s from every
        firing"; freezing it at registration makes it a fixed time-of-day (fire 5s
        after load, then daily at that time).
        """
        if isinstance(expr, ast.Name):
            if expr.name == "now":
                return ast.Num(self._now_secs())
            return expr
        if isinstance(expr, ast.Binary):
            return ast.Binary(
                expr.op, self._freeze_daily(expr.left), self._freeze_daily(expr.right)
            )
        return expr

    def _freeze_daily_cond(self, expr: ast.Expr) -> ast.Expr:
        """Freeze ``now`` inside every ``@`` daily trigger in a rule head."""
        if isinstance(expr, ast.Daily):
            return ast.Daily([self._freeze_daily(t) for t in expr.times])
        if isinstance(expr, ast.Binary):
            return ast.Binary(
                expr.op, self._freeze_daily_cond(expr.left), self._freeze_daily_cond(expr.right)
            )
        if isinstance(expr, ast.Unary):
            return ast.Unary(expr.op, self._freeze_daily_cond(expr.operand))
        return expr

    def _schedule_daily_expr(self, rule: Rule, expr: ast.Expr) -> None:
        deadline = self._daily_deadline(expr, self.backend.now())
        if deadline is None:
            return
        self._schedule(
            deadline - self.backend.now(),
            lambda: self._fire_daily_expr(rule, expr),
        )

    def _fire_daily_expr(self, rule: Rule, expr: ast.Expr) -> None:
        rule.fire(Event("daily", {}))
        self._schedule_daily_expr(rule, expr)

    def _daily_deadline(self, expr: ast.Expr, now: float) -> float | None:
        """Absolute clock time of the next occurrence of a ``@`` time expression."""
        if isinstance(expr, ast.Num):
            return now + _next_daily(now, expr.value)
        today = self._date_of(now)
        for offset in (0, 1, 2):
            secs = self._eval_daily_expr(expr, today + timedelta(days=offset))
            if secs is None:
                continue
            target = self._midnight(now) + offset * 86400.0 + secs
            if target > now:
                return target
        return None  # never occurs (polar day/night)

    def _eval_daily_expr(self, expr: ast.Expr, d: date) -> float | None:
        """Resolve a daily time expression to seconds-of-day for date ``d``."""
        if isinstance(expr, ast.Num):
            return expr.value
        if isinstance(expr, ast.Name):
            return self._solar_for(expr.name, d) if expr.name in _SOLAR_NAMES else None
        if isinstance(expr, ast.Binary):
            left = self._eval_daily_expr(expr.left, d)
            right = self._eval_daily_expr(expr.right, d)
            if left is None or right is None:
                return None
            if expr.op == "add":
                return left + right
            if expr.op == "sub":
                return left - right
        return None

    def _daily_passed(self, expr: ast.Expr) -> bool:
        """True if a ``@`` time has already passed today (used by ``%%catchup``)."""
        now = self._now_secs()
        if isinstance(expr, ast.Num):
            return 0 <= expr.value < now
        secs = self._eval_daily_expr(expr, self._date_of(self.backend.now()))
        return secs is not None and secs < now

    def _catchup_daily(self, times: list[Any]) -> bool:
        """During a ``%%catchup`` fire, treat a passed ``@`` time as matching."""
        rule = _current_rule.get()
        if rule is None or rule.id not in self._catchup_rules:
            return False
        now = self._now_secs()
        if any(isinstance(t, (int, float)) and 0 <= t < now for t in times):
            self._catchup_rules.discard(rule.id)
            return True
        return False

    def _schedule_interval(self, rule: Rule, seconds: float) -> None:
        self._schedule(seconds, lambda: self._fire_interval(rule, seconds))

    def _fire_interval(self, rule: Rule, seconds: float) -> None:
        rule.fire(Event("interval", {"seconds": seconds}))
        self._schedule_interval(rule, seconds)

    def _schedule_between(self, rule: Rule, start: float, stop: float) -> None:
        now = self.backend.now()
        # Fire on the two transitions: entering (``start``) and leaving (``stop+1``)
        # so both ``x & window`` and ``x & !window`` guards work at the edges.
        leave = (stop + 1) % 86400.0
        delay = min(_next_daily(now, start), _next_daily(now, leave))
        self._schedule(delay, lambda: self._fire_between(rule, start, stop))

    def _fire_between(self, rule: Rule, start: float, stop: float) -> None:
        rule.fire(Event("between", {"start": start, "stop": stop}))
        self._schedule_between(rule, start, stop)

    def _in_window(self, now: int, start: float, stop: float) -> bool:
        if start <= stop:
            return start <= now <= stop
        return now >= start or now <= stop

    # -- trueFor (continuously-true gate) ---------------------------------
    def _true_for(self, duration: Any, condval: Any, key: int) -> bool:
        """``trueFor(duration, expr)``: fire once ``expr`` has held true for
        ``duration`` seconds.

        Mirrors ER7's ``sinceGate``: a true evaluation arms a one-shot window
        timer (dedup while one is pending); a false evaluation cancels it. When
        the timer elapses it re-fires the rule, and the ``resume`` flag makes
        that run return the (still-true) condition instead of re-arming.
        """
        rule = _current_rule.get()
        if rule is None:
            return bool(condval)  # evaluated outside a rule (e.g. eval)
        state = self._truefor_states.setdefault(
            (rule.id, key),
            {"pending": False, "handle": None, "resume": False, "count": 0},
        )
        if state["resume"]:
            state["resume"] = False
            return bool(condval)
        if condval:
            if state["pending"]:
                return False  # a window is already running
            state["pending"] = True
            state["duration"] = float(duration)
            state["handle"] = self._schedule(
                float(duration), lambda: self._truefor_complete(rule, state)
            )
            return False
        # condval false: cancel any pending window
        self._cancel_truefor(state)
        return False

    def _truefor_complete(self, rule: "Rule", state: dict[str, Any]) -> None:
        """A trueFor window elapsed: re-fire the rule so ``trueFor`` returns true."""
        state["pending"] = False
        state["handle"] = None
        state["resume"] = True
        token = _current_truefor.set(state)
        try:
            if rule.fire(Event("truefor", {})) is None:
                state["resume"] = False  # disabled — don't leave a stale resume flag
        finally:
            _current_truefor.reset(token)

    def _again(self, n: Any) -> int:
        """``again(n)`` — re-arm the just-resumed ``trueFor`` gate and return
        the current re-trigger count (1-based), up to ``n`` total."""
        rule = _current_rule.get()
        state = _current_truefor.get()
        if rule is None or state is None:
            return 0
        state["count"] = state.get("count", 0) + 1
        if state["count"] < int(n):
            state["pending"] = True
            state["handle"] = self._schedule(
                state["duration"], lambda: self._truefor_complete(rule, state)
            )
        return state["count"]

    def _cancel_truefor(self, state: dict[str, Any]) -> None:
        state["pending"] = False
        handle = state["handle"]
        state["handle"] = None
        if handle is not None:
            handle.cancel()

    # -- once (rising-edge gate) -----------------------------------------
    def _once(self, condval: Any, duration: Any, key: int) -> bool:
        """``once(expr)`` / ``once(expr, duration)``: true on the rising edge
        of ``expr``, with an optional cooldown (at most once per ``duration``).

        State is per (rule, call-site) — a separate edge memory per ``once``
        call in each rule. No auto-reset: the edge clears when ``expr`` goes
        false, or the cooldown elapses (still requiring a fresh edge).
        """
        rule = _current_rule.get()
        if rule is None:
            return bool(condval)  # evaluated outside a rule (e.g. eval)
        state = self._once_states.setdefault(
            (rule.id, key), {"last": False, "fired_at": None}
        )
        val = bool(condval)
        edge = val and not state["last"]
        state["last"] = val
        if not edge:
            return False
        if duration is not None:
            now = self.backend.now()
            if state["fired_at"] is not None and (now - state["fired_at"]) < float(duration):
                return False  # still within the cooldown
            state["fired_at"] = now
        return True

    # -- event dispatch --------------------------------------------------
    def _spawn(self, coro: Any) -> asyncio.Task | None:
        """Schedule ``coro`` on the running loop, tracked for ``shutdown()``."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return None
        task = loop.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def post(self, event: Event) -> None:
        """Dispatch an event to matching rules (in definition order).

        Internal re-fire events (trigger/local vars) match immediately. User
        events match at dispatch time, so a load-time ``post()`` reaches rules
        defined later in the file (ER7's synchronous loader order).
        """
        self._log_source_trigger(event)
        if event.event_type == "device":
            self._last_event[(event.data.get("id"), event.data.get("property"))] = event.data.get("value")

        if event.event_type in (_TriggerVarEvent, "__local_var__"):
            rules = self._matching_rules(event)
            if rules:
                self._spawn(self._dispatch(event, rules))
            return

        self._spawn(self._dispatch_event(event))

    async def _dispatch_event(self, event: Event) -> None:
        rules = self._matching_rules(event)
        if rules:
            await self._dispatch(event, rules)

    async def shutdown(self) -> None:
        """Stop the runner: cancel timers, unsubscribe, terminate rules, cancel tasks.

        Idempotent. The embedding app (CLI or HASS integration) calls this on
        teardown so no timers fire and no in-flight rule keeps the loop alive.
        """
        for handle in list(self._timers):
            handle.cancel()
        self._timers.clear()

        for sub in list(self._backend_subs):
            sub.unsubscribe()
        self._backend_subs.clear()
        self._state_changed_sub = None
        self._event_backend_subs.clear()

        for rule in self._rules:
            rule.terminate()

        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()

        # Let in-flight cancellations unwind one tick.
        await asyncio.sleep(0)

        # Close the backend (e.g. the live WebSocket) so an embedding host that
        # keeps its loop alive does not retain the reader task or socket.
        await self.backend.disconnect()

    def post_event(self, ev: Any, time: Any = None) -> Any:
        """Emit a sourceTrigger event from a rule action.

        ``#name{k=v}`` is shorthand for ``{type='name', k=v, ...}``; both forms
        arrive as a :class:`Table` or ``dict`` carrying a ``type`` key.

        ``time`` schedules the post: ``0``/``nil`` is now, ``< 0`` is not
        posted, a value above the 2026 epoch is an absolute long time, and
        anything else is seconds from now. Returns a timer ref for ``cancel()``.
        """
        data = _to_dict(ev)
        if "type" not in data:
            raise ValueError("post() event table needs a 'type' key")
        event_type = data.pop("type")
        event = Event(event_type, data)
        if time is None:
            self.post(event)
            return None
        t = _as_number(time)
        if t is None:
            self.post(event)
            return None
        if t < 0:
            return None  # negative time -> never posted
        delay = (t - self.backend.now()) if t > _POST_ABS_THRESHOLD else t
        if delay <= 0:
            self.post(event)
            return None
        rule = _current_rule.get()
        holder: list[Any] = []

        def fire_post() -> None:
            handle = holder[0]
            if rule is not None:
                rule._post_timers.discard(handle)
            self.post(event)

        handle = self._schedule(delay, fire_post)
        holder.append(handle)
        if rule is not None:
            rule._post_timers.add(handle)
        return handle

    def syslog(self, category: str) -> None:
        """Enable diagnostic logging (``syslog('HASS'/'HASS*'/'sourceTrigger')``)."""
        cat = str(category).strip().lower()
        if cat == "hass":
            self._raw_log = True
            logger.info("[eventrunner] syslog: logging raw HASS events (subscribed)")
        elif cat == "hass*":
            if not self._star_log:
                self._star_log = True
                self._subscribe_backend("*", self._on_raw_star)
            logger.info("[eventrunner] syslog: logging ALL HASS events (*)")
        elif cat == "sourcetrigger":
            self._log_source = True
            logger.info("[eventrunner] syslog: logging sourceTriggers")
        else:
            logger.info("[eventrunner] syslog: unknown category %r", category)

    def _print_raw_event(self, event: Event) -> None:
        ts = format_now(self.backend.now())
        logger.info("%s [raw:%s] %s", ts, event.event_type, event.data)

    def _log_raw_event(self, event: Event) -> None:
        if self._raw_log:
            self._print_raw_event(event)

    def _on_raw_star(self, event: Event) -> None:
        self._print_raw_event(event)

    def _log_source_trigger(self, event: Event) -> None:
        """Log a sourceTrigger (``syslog('sourceTrigger')``), skipping internals."""
        if not self._log_source or event.event_type in (_TriggerVarEvent, "__local_var__"):
            return
        ts = format_now(self.backend.now())
        payload = {"type": event.event_type, **event.data}
        logger.info("%s [sourceTrigger] %s", ts, payload)

    def _matching_rules(self, event: Event) -> list[Rule]:
        if event.event_type == _TriggerVarEvent:
            return list(self._tvar_subs.get(event.data.get("name"), ()))
        if event.event_type == "__local_var__":
            return list(self._localvar_subs.get(event.data.get("name"), ()))
        if event.event_type == "device":
            rules = list(self._central_subs.get((event.data.get("id"), event.data.get("property")), ()))
            rules = list(self._event_subs.get("device", ())) + rules
            prop = event.data.get("property")
            if isinstance(prop, str) and ":" in prop:
                entity, field = prop.split(":", 1)
                rules = list(self._entity_subs.get((entity, field), ())) + rules
            seen: set[int] = set()
            deduped: list[Rule] = []
            for rule in rules:
                if rule.id not in seen:
                    seen.add(rule.id)
                    deduped.append(rule)
            deduped.sort(key=lambda r: r.id)
            return deduped
        return list(self._event_subs.get(event.event_type, ()))

    async def _dispatch(self, event: Event, rules: list[Rule]) -> None:
        """Run matching rules in order; a rule returning ``BREAK`` stops the rest.

        Each rule is stepped once (its synchronous portion). A rule that
        suspends on ``wait``/``await`` keeps running in the background, matching
        ER7 where BREAK only applies to synchronous actions.
        """
        for rule in rules:
            task = rule._start_task(event)
            if task is None:
                continue  # disabled
            await asyncio.sleep(0)
            if task.done():
                try:
                    result = task.result()
                except Exception:
                    result = None
                    logger.exception("rule %d failed: %s", rule.id, rule.source)
                if result is BREAK:
                    break

    # -- event matching (used by compiled rules via env.match_event) -----
    def _match_event(self, event: Event | None, name: str, fields: list[tuple[str, str]]) -> dict[str, Any] | None:
        if event is None or event.event_type != name:
            return None
        if name == "device":
            return self._match_device_event(event, fields)
        bindings: dict[str, Any] = {}
        for key, pattern in fields:
            if isinstance(pattern, str) and pattern.startswith("$"):
                var, constraint = _split_pattern(pattern)
                if key not in event.data:
                    return None
                value = event.data[key]
                if constraint and not _check_constraint(value, constraint):
                    return None
                bindings[var] = value
            else:
                if key not in event.data:
                    return None
                sub = self._match_field_value(pattern, event.data[key])
                if sub is None:
                    return None
                bindings.update(sub)
                bindings[key] = event.data[key]
        return bindings

    def _match_device_event(self, event: Event, fields: list[tuple[str, str]]) -> dict[str, Any] | None:
        device: Device | None = None
        for key, pattern in fields:
            if key == "id" and isinstance(pattern, str) and not pattern.startswith("$"):
                device = self._resolve_device(pattern)

        bindings: dict[str, Any] = {}
        for key, pattern in fields:
            if isinstance(pattern, str) and pattern.startswith("$"):
                var, constraint = _split_pattern(pattern)
                if key not in event.data:
                    return None
                value = event.data[key]
                if constraint and not _check_constraint(value, constraint):
                    return None
                bindings[var] = value
            else:
                resolved = pattern
                if key == "id":
                    resolved = device.id if device is not None else pattern
                elif key == "property":
                    resolved = self._resolve_device_property(device, pattern)
                if key not in event.data:
                    return None
                sub = self._match_field_value(resolved, event.data[key])
                if sub is None:
                    return None
                bindings.update(sub)
                bindings[key] = event.data[key]
        return bindings

    def _resolve_device_property(self, device: Device | None, pattern: Any) -> Any:
        """Resolve a ``#device`` property pattern (facet/entity/entity:field)."""
        if not isinstance(pattern, str) or ":" in pattern:
            return pattern
        if device is not None:
            entity = device.facet_entity(pattern)
            if entity is not None:
                field = _property_field(
                    entity, facet_property(pattern), self.backend.get_state_sync(entity)
                )
                return f"{entity}:{field}"
            if "." in pattern:
                return f"{pattern}:state"
        return pattern

    def _match_field_value(self, pattern: Any, value: Any) -> dict[str, Any] | None:
        """Match one field pattern against a value; returns bindings or ``None``."""
        if isinstance(pattern, str) and pattern.startswith("$"):
            var, constraint = _split_pattern(pattern)
            if constraint and not _check_constraint(value, constraint):
                return None
            return {var: value}
        if isinstance(pattern, Table):
            return self._match_table(pattern, value)
        return {} if value == pattern else None

    def _match_table(self, pattern: Table, value: Any) -> dict[str, Any] | None:
        """Recursively match a table pattern, binding nested ``$var`` fields."""
        vhash = value.hash if isinstance(value, Table) else (value if isinstance(value, dict) else None)
        if vhash is None:
            return None
        bindings: dict[str, Any] = {}
        for key, pval in pattern.hash.items():
            if key not in vhash:
                return None
            sub = self._match_field_value(pval, vhash[key])
            if sub is None:
                return None
            bindings.update(sub)
        return bindings


_PATTERN_RE = re.compile(r"\$([A-Za-z_]\w*)(.*)$", re.S)
_CONSTRAINT_RE = re.compile(r"(>=|<=|~=|==|<>|>|<)\s*(.+)$", re.S)


def _split_pattern(pattern: str) -> tuple[str, str]:
    """``'$name'`` -> (``'name'``, ``''``); ``'$v>8'`` -> (``'v'``, ``'>8'``)."""
    m = _PATTERN_RE.match(pattern)
    if m is None:
        return pattern, ""
    return m.group(1), m.group(2).strip()


def _check_constraint(value: Any, constraint: str) -> bool:
    m = _CONSTRAINT_RE.match(constraint)
    if m is None:
        return False
    op, rhs_text = m.group(1), m.group(2)
    try:
        rhs: Any = float(rhs_text)
    except ValueError:
        rhs = rhs_text
    if op == ">":
        return value > rhs
    if op == "<":
        return value < rhs
    if op == ">=":
        return value >= rhs
    if op == "<=":
        return value <= rhs
    if op == "==":
        return value == rhs
    if op == "~=":
        return value != rhs
    if op == "<>":
        return re.search(rhs_text, str(value)) is not None
    return False


def _value_prop_name(domain: str, state: State | None) -> str:
    """The real property name ``:value`` aliases (ER7 main-value legacy)."""
    if domain == "light" and state is not None and "brightness" in state.attributes:
        return "brightness"
    if domain == "cover":
        return "position"
    return "value"


def _encode_state(value: Any) -> str:
    """Encode a value for an entity state: booleans -> 'on'/'off', else str."""
    if value is True:
        return "on"
    if value is False:
        return "off"
    return str(value)


def _next_daily(now: float, time: float) -> float:
    """Seconds until the next occurrence of ``time`` (seconds since midnight)."""
    day = 86400.0
    target = now - (now % day) + time
    if target <= now:
        target += day
    return target - now


def _to_dict(ev: Any) -> dict[str, Any]:
    """Convert a ``post(...)`` event argument (Table or dict) to a plain dict."""
    if isinstance(ev, Table):
        return dict(ev.hash)
    if isinstance(ev, dict):
        return dict(ev)
    raise TypeError(f"post() expects a table or dict, got {type(ev).__name__}")


def _as_state(x: Any) -> State | None:
    """Normalize a ``state_changed`` old/new payload (State or dict) to State."""
    if x is None:
        return None
    if isinstance(x, State):
        return x
    if isinstance(x, dict):
        return State(
            x.get("entity_id", ""), str(x.get("state", "")), dict(x.get("attributes") or {})
        )
    return None


def _property_field(entity_id: str, prop: str, state: State | None) -> str:
    """The raw HASS field (``state`` or an attribute) a property reads from."""
    domain = entity_id.split(".", 1)[0]
    if prop in _STATE_PROPS:
        return "state"
    if prop == "value":
        if domain == "light" and state is not None and "brightness" in state.attributes:
            return "brightness"
        if domain == "cover":
            return "current_position"
        return "state"
    if prop == "temp":
        if domain == "climate":
            return "current_temperature"
        if state is not None and "current_temperature" in state.attributes:
            return "current_temperature"
        return "state"
    attr = _PROP_ATTRIBUTE.get(prop)
    return attr if attr is not None else prop


def _raw_field_value(state: State | None, field: str) -> Any:
    """The raw value of a field: ``state`` -> the state string, else the attribute."""
    if state is None:
        return None
    if field == "state":
        return state.state
    return state.attributes.get(field)


def _entity_name(obj: Any) -> str | None:
    """Flatten a property object to a string entity ref.

    Handles a binding name, a dotted binding path, and a quoted entity-id
    literal (``'light.kitchen'``).
    """
    if isinstance(obj, ast.Name):
        return obj.name
    if isinstance(obj, ast.Str):
        return obj.value
    if isinstance(obj, ast.Attr):
        parts: list[str] = []
        while isinstance(obj, ast.Attr):
            parts.append(obj.name)
            obj = obj.obj
        if isinstance(obj, ast.Name):
            parts.append(obj.name)
            return ".".join(reversed(parts))
    return None


def _format_key(value: Any) -> str | None:
    """Format a centralSceneEvent value as ``"keyId:keyAttr"`` (ER7 ``:key``).

    Accepts both spellings of the attribute field (``keyAttribute``, ER7's
    canonical name, and ``keyAttr`` used in older examples).
    """
    d = value.hash if isinstance(value, Table) else value
    if not isinstance(d, dict):
        return None
    key_id = d.get("keyId")
    key_attr = d.get("keyAttribute", d.get("keyAttr"))
    return f"{key_id}:{key_attr}"


def _make_action(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a ``@er.when`` action so it accepts ``(env, event)`` but may
    declare only ``(env)``."""
    try:
        nparams = len(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        nparams = 2

    async def action(env: Any, event: Any) -> Any:
        if nparams >= 2:
            return await fn(env, event)
        return await fn(env)

    return action
