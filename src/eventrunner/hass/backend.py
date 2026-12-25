"""The ``HassBackend`` seam: everything the runtime needs from Home Assistant.

The emulated backend (``FakeHass``) and the WebSocket backend (``ws.py``) both
implement this, so the rule runtime never talks to HASS directly.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Protocol

from ..clock import Clock, Handle
from ..model import Event, State

Handler = Callable[[Event], None]


class Subscription(Protocol):
    def unsubscribe(self) -> None: ...


class HassBackend(ABC):
    """Minimal Home Assistant surface used by the rule runtime."""

    clock: Clock

    # -- state -----------------------------------------------------------
    @abstractmethod
    async def get_state(self, entity_id: str) -> State | None:
        """Return the current state for ``entity_id``, or ``None``."""

    @abstractmethod
    async def get_states(self) -> dict[str, State]:
        """Return a snapshot of all entity states."""

    # -- registries ------------------------------------------------------
    @abstractmethod
    async def get_entity_registry(self) -> dict[str, dict[str, Any]]:
        """Return ``entity_id -> registry entry`` (``device_id``, ``device_class``, …)."""

    @abstractmethod
    async def get_device_registry(self) -> dict[str, dict[str, Any]]:
        """Return ``device_id -> device metadata``."""

    @abstractmethod
    async def get_area_registry(self) -> dict[str, dict[str, Any]]:
        """Return ``area_id -> area metadata`` (``name``, …)."""

    @abstractmethod
    async def get_config(self) -> dict[str, Any]:
        """Return the HASS instance config (``version``, ``location_name``, …)."""

    # -- actions ---------------------------------------------------------
    @abstractmethod
    async def call_service(
        self, domain: str, service: str, data: dict[str, Any]
    ) -> None:
        """Invoke ``domain.service`` with ``data`` (e.g. ``light.turn_on``)."""

    @abstractmethod
    async def set_state_async(
        self, entity_id: str, state: str, attributes: dict[str, Any] | None = None
    ) -> None:
        """Set an entity's state directly (used by ``obj:value = ...`` writes)."""

    # -- events ----------------------------------------------------------
    @abstractmethod
    def subscribe(self, event_type: str, handler: Handler) -> Subscription:
        """Register ``handler`` to be called for each ``event_type`` event."""

    # -- clock (convenience delegates) ----------------------------------
    def now(self) -> float:
        return self.clock.now()

    async def sleep(self, seconds: float) -> None:
        await self.clock.sleep(seconds)

    def call_later(self, delay: float, callback: Callable[[], Any]) -> Handle:
        return self.clock.call_later(delay, callback)

    # -- lifecycle -------------------------------------------------------
    async def ready(self) -> None:
        """Return once pending work (e.g. event subscriptions) has settled.

        No-op for in-process backends; the WebSocket backend overrides this to
        wait for subscription round-trips.
        """
        return None

    async def disconnect(self) -> None:
        """Close the backend connection (no-op for in-process backends)."""
        return None
