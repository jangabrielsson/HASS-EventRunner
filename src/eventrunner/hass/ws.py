"""Real Home Assistant backend over the WebSocket API.

Connects to ``ws://<host>:8123/api/websocket``, authenticates with a long-lived
access token, fetches states, subscribes to events, and calls services. It
implements the same ``HassBackend`` seam as ``FakeHass``, so the rule runtime
can drive either an emulated or a real instance without changes.
"""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.request
from typing import Any

from websockets.asyncio.client import connect

from ..clock import Clock, RealClock
from ..model import Event, State
from .backend import Handler, HassBackend, Subscription

logger = logging.getLogger("eventrunner")


class WebsocketHass(HassBackend):
    def __init__(self, url: str, token: str, clock: Clock | None = None):
        self.url = url
        self.token = token
        self.clock = clock if clock is not None else RealClock()
        self._ws = None
        self._msg_id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._sub_handlers: dict[int, Handler] = {}  # HASS subscription id -> handler
        self._type_subs: dict[str, list[Handler]] = {}
        self._sub_tasks: set[asyncio.Task] = set()
        self._states: dict[str, State] = {}
        self._reader_task: asyncio.Task | None = None
        self._reconnect_task: asyncio.Task | None = None
        self._connected = False
        self._closing = False

    # -- connection ------------------------------------------------------
    async def _ensure_connected(self) -> None:
        if self._connected:
            return
        self._ws = await connect(self.url, ping_interval=20, ping_timeout=20)
        message = json.loads(await self._ws.recv())
        if message.get("type") != "auth_required":
            raise RuntimeError(f"Unexpected WebSocket handshake: {message}")
        await self._ws.send(json.dumps({"type": "auth", "access_token": self.token}))
        message = json.loads(await self._ws.recv())
        if message.get("type") != "auth_ok":
            raise RuntimeError(f"WebSocket auth failed: {message}")
        self._connected = True
        self._reader_task = asyncio.create_task(self._reader())

    async def _reader(self) -> None:
        try:
            async for raw in self._ws:
                message = json.loads(raw)
                kind = message.get("type")
                if kind == "event":
                    handler = self._sub_handlers.get(message.get("id"))
                    if handler is not None:
                        handler(message.get("event") or {})
                elif kind == "result":
                    fut = self._pending.pop(message.get("id"), None)
                    if fut is not None and not fut.done():
                        if message.get("success"):
                            fut.set_result(message.get("result"))
                        else:
                            err = (message.get("error") or {}).get("message", "error")
                            fut.set_exception(RuntimeError(err))
        finally:
            self._connected = False
            self._ws = None
            # Fail any in-flight calls so they don't hang forever.
            for fut in list(self._pending.values()):
                if not fut.done():
                    fut.set_exception(RuntimeError("WebSocket disconnected"))
            self._pending.clear()
            self._sub_handlers.clear()  # server-side subscriptions are gone
            if not self._closing and (self._reconnect_task is None or self._reconnect_task.done()):
                self._reconnect_task = asyncio.get_running_loop().create_task(self._reconnect())

    async def _reconnect(self) -> None:
        """Reconnect and restore subscriptions after a disconnect (with retry)."""
        delay = 1.0
        while not self._closing:
            try:
                await self._ensure_connected()
                for event_type in list(self._type_subs):
                    await self._subscribe_ws(event_type)
                logger.info("WebSocket reconnected")
                return
            except Exception as exc:
                logger.warning("WebSocket reconnect failed (%s); retrying in %.0fs", exc, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)

    async def disconnect(self) -> None:
        """Close the connection and stop reconnecting."""
        self._closing = True
        if self._reader_task is not None:
            self._reader_task.cancel()
        if self._ws is not None:
            await self._ws.close()
        self._connected = False

    async def _call(self, **message: Any) -> tuple[int, Any]:
        """Send a command and return ``(request_id, result)``.

        HASS keys event messages by the *request* id, so callers that subscribe
        need the id (not the result).
        """
        await self._ensure_connected()
        self._msg_id += 1
        mid = self._msg_id
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        await self._ws.send(json.dumps({"id": mid, **message}))
        result = await fut
        return mid, result

    # -- state -----------------------------------------------------------
    async def get_states(self) -> dict[str, State]:
        _, states = await self._call(type="get_states")
        self._states = {s["entity_id"]: _to_state(s) for s in states}
        return dict(self._states)

    async def get_state(self, entity_id: str) -> State | None:
        states = await self.get_states()
        return states.get(entity_id)

    def get_state_sync(self, entity_id: str) -> State | None:
        """Read from the locally cached state (populated by get_states / events)."""
        return self._states.get(entity_id)

    # -- registries ------------------------------------------------------
    async def get_entity_registry(self) -> dict[str, dict[str, Any]]:
        _, entries = await self._call(type="config/entity_registry/list")
        return {e["entity_id"]: e for e in entries}

    async def get_device_registry(self) -> dict[str, dict[str, Any]]:
        _, devices = await self._call(type="config/device_registry/list")
        return {d["id"]: d for d in devices}

    async def get_area_registry(self) -> dict[str, dict[str, Any]]:
        _, areas = await self._call(type="config/area_registry/list")
        return {a.get("area_id", a.get("id")): a for a in areas}

    async def get_config(self) -> dict[str, Any]:
        _, config = await self._call(type="get_config")
        return config

    # -- actions ---------------------------------------------------------
    async def call_service(self, domain: str, service: str, data: dict[str, Any]) -> None:
        await self._call(type="call_service", domain=domain, service=service, service_data=data)

    async def set_state_async(
        self, entity_id: str, state: str, attributes: dict[str, Any] | None = None
    ) -> None:
        """Set an entity's state via the HASS REST API (POST /api/states/<id>)."""
        body = json.dumps({"state": state, "attributes": attributes or {}}).encode()
        url = f"{self._http_base()}/api/states/{entity_id}"
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        await asyncio.to_thread(lambda: urllib.request.urlopen(req, timeout=10).read())

    def _http_base(self) -> str:
        # ws://host:8123/api/websocket  ->  http://host:8123
        base = self.url.replace("ws://", "http://").replace("wss://", "https://")
        return base.rsplit("/api/", 1)[0]

    # -- events ----------------------------------------------------------
    def subscribe(self, event_type: str, handler: Handler) -> Subscription:
        self._type_subs.setdefault(event_type, []).append(handler)
        task = asyncio.get_running_loop().create_task(self._subscribe_ws(event_type))
        self._sub_tasks.add(task)
        task.add_done_callback(self._sub_tasks.discard)
        return _Subscription(self, event_type, handler)

    async def ready(self) -> None:
        """Wait until in-flight subscription requests have settled."""
        while self._sub_tasks:
            await asyncio.gather(*list(self._sub_tasks), return_exceptions=True)

    async def _subscribe_ws(self, event_type: str) -> None:
        mid, _ = await self._call(type="subscribe_events", event_type=event_type)
        self._sub_handlers[mid] = lambda ev: self._on_event(event_type, ev)

    def _on_event(self, subscribed_type: str, event: dict[str, Any]) -> None:
        # ``subscribed_type`` is what we asked for (may be ``*``); the real type
        # lives on the event object itself.
        actual_type = event.get("event_type", subscribed_type)
        data = dict(event.get("data") or {})
        if actual_type == "state_changed":
            new_state = data.get("new_state")
            if new_state is not None:
                self._states[new_state["entity_id"]] = _to_state(new_state)
        ev = Event(actual_type, data)
        for handler in list(self._type_subs.get(subscribed_type, ())):
            handler(ev)


class _Subscription:
    def __init__(self, backend: WebsocketHass, event_type: str, handler: Handler):
        self._backend = backend
        self._event_type = event_type
        self._handler = handler

    def unsubscribe(self) -> None:
        subs = self._backend._type_subs.get(self._event_type)
        if subs and self._handler in subs:
            subs.remove(self._handler)


def _to_state(s: dict[str, Any]) -> State:
    return State(s["entity_id"], s.get("state", ""), dict(s.get("attributes") or {}))
