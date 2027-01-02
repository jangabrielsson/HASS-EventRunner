"""A read-only backend wrapper that records writes instead of performing them.

``PlanBackend`` delegates every read (state, registries, config, event
subscriptions) to a wrapped backend but intercepts the two mutation paths —
``call_service`` and ``set_state_async`` — appending a description to
``planned``. ``run --plan`` uses it to dry-run rules against a real (or fake)
backend without touching a single device or entity.
"""

from __future__ import annotations

from typing import Any

from .backend import Handler, HassBackend, Subscription
from ..model import State


class PlanBackend(HassBackend):
    """Wrap a backend so writes are planned (recorded) rather than sent."""

    def __init__(self, wrapped: HassBackend):
        self._wrapped = wrapped
        self.clock = wrapped.clock
        self.planned: list[dict[str, Any]] = []

    # -- reads (delegated) ------------------------------------------------
    async def get_state(self, entity_id: str) -> State | None:
        return await self._wrapped.get_state(entity_id)

    def get_state_sync(self, entity_id: str) -> State | None:
        return self._wrapped.get_state_sync(entity_id)

    async def get_states(self) -> dict[str, State]:
        return await self._wrapped.get_states()

    async def get_entity_registry(self) -> dict[str, dict[str, Any]]:
        return await self._wrapped.get_entity_registry()

    async def get_device_registry(self) -> dict[str, dict[str, Any]]:
        return await self._wrapped.get_device_registry()

    async def get_area_registry(self) -> dict[str, dict[str, Any]]:
        return await self._wrapped.get_area_registry()

    async def get_config(self) -> dict[str, Any]:
        return await self._wrapped.get_config()

    # -- writes (planned, not performed) ----------------------------------
    async def call_service(
        self, domain: str, service: str, data: dict[str, Any]
    ) -> None:
        self.planned.append(
            {"op": "service", "domain": domain, "service": service, "data": dict(data)}
        )

    async def set_state_async(
        self, entity_id: str, state: str, attributes: dict[str, Any] | None = None
    ) -> None:
        self.planned.append(
            {
                "op": "set_state",
                "entity_id": entity_id,
                "state": state,
                "attributes": dict(attributes or {}),
            }
        )

    # -- events / lifecycle -----------------------------------------------
    def subscribe(self, event_type: str, handler: Handler) -> Subscription:
        return self._wrapped.subscribe(event_type, handler)

    async def ready(self) -> None:
        return await self._wrapped.ready()

    async def disconnect(self) -> None:
        return await self._wrapped.disconnect()
