"""In-process emulated Home Assistant for development and tests."""

from __future__ import annotations

from typing import Any, Callable

from ..clock import Clock, VirtualClock
from ..model import Event, State
from .backend import Handler, HassBackend, Subscription

# service -> state to write; used by the generic default handler so that
# ``light.turn_on`` / ``switch.turn_off`` / ``cover.open_cover`` / … all work
# without registering anything.
_ACTION_STATE: dict[str, str] = {
    "turn_on": "on",
    "turn_off": "off",
    "open": "open",
    "open_cover": "open",
    "close": "closed",
    "close_cover": "closed",
    "lock": "locked",
    "unlock": "unlocked",
}


class FakeHass(HassBackend):
    """A synchronous, in-memory Home Assistant.

    State changes emit the standard ``state_changed`` event; ``call_service``
    mutates state through a small default service table (extensible via
    ``register_service``); custom events go through ``fire_event``. Time is
    owned by a ``VirtualClock`` by default, so ``await advance(n)`` fast-forwards
    deterministically.
    """

    def __init__(self, clock: Clock | None = None):
        self.clock = clock if clock is not None else VirtualClock()
        self._states: dict[str, State] = {}
        self._subs: dict[str, list[Handler]] = {}
        self._services: dict[tuple[str, str], Callable[[dict[str, Any]], None]] = {}
        self._registry: dict[str, dict[str, Any]] = {}
        self._devices: dict[str, dict[str, Any]] = {}
        self._areas: dict[str, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []  # recorded call_service calls (test mode)
        self._config: dict[str, Any] = {
            "version": "2026.12.2",
            "location_name": "Home",
            "time_zone": "Europe/Stockholm",
            "latitude": 59.33,
            "longitude": 18.07,
            "elevation": 10.0,
            "currency": "SEK",
            "unit_system": {"length": "km", "mass": "g", "temperature": "C", "volume": "L", "pressure": "Pa"},
        }

    # -- state -----------------------------------------------------------
    @property
    def states(self) -> dict[str, State]:
        """Live entity store (read-only intent; use ``set_state`` to mutate)."""
        return self._states

    def set_state(
        self,
        entity_id: str,
        state: Any,
        attributes: dict[str, Any] | None = None,
    ) -> State:
        """Set an entity's state, emitting ``state_changed`` only if it changed."""
        old = self._states.get(entity_id)
        new = State(entity_id, str(state), dict(attributes or {}))
        changed = (
            old is None
            or old.state != new.state
            or old.attributes != new.attributes
        )
        self._states[entity_id] = new
        if changed:
            self._emit(Event.state_changed(entity_id, old, new))
        return new

    def get_state_sync(self, entity_id: str) -> State | None:
        return self._states.get(entity_id)

    async def get_state(self, entity_id: str) -> State | None:
        return self._states.get(entity_id)

    async def get_states(self) -> dict[str, State]:
        return dict(self._states)

    def register_entity(
        self,
        entity_id: str,
        device_id: str | None = None,
        device_class: str | None = None,
    ) -> None:
        """Record an entity in the registry (mirrors the entity registry)."""
        entry = self._registry.setdefault(entity_id, {"entity_id": entity_id})
        if device_id is not None:
            entry["device_id"] = device_id
            self._devices.setdefault(device_id, {"id": device_id})
        if device_class is not None:
            entry["device_class"] = device_class

    def set_device_id(self, entity_id: str, device_id: str) -> None:
        """Associate an entity with a device."""
        self.register_entity(entity_id, device_id=device_id)

    def register_device(
        self, device_id: str, name: str | None = None, area_id: str | None = None, name_by_user: str | None = None
    ) -> None:
        """Add device metadata (name / room / user-renamed name)."""
        d = self._devices.setdefault(device_id, {"id": device_id})
        if name is not None:
            d["name"] = name
        if name_by_user is not None:
            d["name_by_user"] = name_by_user
        if area_id is not None:
            d["area_id"] = area_id

    def register_area(self, area_id: str, name: str) -> None:
        """Add area metadata (mirrors the area registry)."""
        self._areas.setdefault(area_id, {"area_id": area_id, "name": name})

    def seed_demo_house(self) -> None:
        """Register a small demo house: rooms, devices, entities, initial states.

        Two lights and two motion sensors (one per room) exercise list ``:prop``
        aggregation (``{kitchen.light, livingRoom.light}:isOn``), plus a
        thermostat with a battery for ``:temp``/``:bat``.
        """
        self.register_area("living_room", "Living room")
        self.register_area("kitchen", "Kitchen")

        self.register_device("dev_kitchen_light", name="Light", area_id="kitchen")
        self.register_entity("light.kitchen", device_id="dev_kitchen_light")
        self.register_device("dev_kitchen_motion", name="Motion", area_id="kitchen")
        self.register_entity("binary_sensor.kitchen_motion", device_id="dev_kitchen_motion", device_class="motion")

        self.register_device("dev_living_light", name="Light", area_id="living_room")
        self.register_entity("light.living", device_id="dev_living_light")
        self.register_device("dev_living_motion", name="Motion", area_id="living_room")
        self.register_entity("binary_sensor.living_motion", device_id="dev_living_motion", device_class="motion")

        self.register_device("dev_thermostat", name="Thermostat", area_id="living_room")
        self.register_entity("climate.living", device_id="dev_thermostat")
        self.register_entity("sensor.thermostat_battery", device_id="dev_thermostat", device_class="battery")

        self.set_state("light.kitchen", "off")
        self.set_state("light.living", "on")
        self.set_state("binary_sensor.kitchen_motion", "off")
        self.set_state("binary_sensor.living_motion", "on")
        self.set_state("climate.living", "heat", {"current_temperature": 21.5})
        self.set_state("sensor.thermostat_battery", "60")

    async def get_entity_registry(self) -> dict[str, dict[str, Any]]:
        return {eid: dict(e) for eid, e in self._registry.items()}

    async def get_device_registry(self) -> dict[str, dict[str, Any]]:
        return dict(self._devices)

    async def get_area_registry(self) -> dict[str, dict[str, Any]]:
        return dict(self._areas)

    async def get_config(self) -> dict[str, Any]:
        return dict(self._config)

    def register_config(self, **kwargs: Any) -> None:
        """Override fake instance config (e.g. ``register_config(version=…)``)."""
        self._config.update(kwargs)

    # -- services --------------------------------------------------------
    def register_service(
        self,
        domain: str,
        service: str,
        handler: Callable[[dict[str, Any]], None],
    ) -> None:
        """Register a custom service handler for ``domain.service``."""
        self._services[(domain, service)] = handler

    async def call_service(
        self, domain: str, service: str, data: dict[str, Any]
    ) -> None:
        self.calls.append({"domain": domain, "service": service, "data": dict(data)})
        handler = self._services.get((domain, service))
        if handler is not None:
            handler(data)
        else:
            self._default_service(service, data)

    async def set_state_async(
        self, entity_id: str, state: str, attributes: dict[str, Any] | None = None
    ) -> None:
        self.set_state(entity_id, state, attributes)

    def _default_service(self, service: str, data: dict[str, Any]) -> None:
        target = data.get("entity_id")
        if target is None:
            return
        ids = target if isinstance(target, (list, tuple)) else [target]
        extra = {k: v for k, v in data.items() if k not in ("entity_id", "area_id")}
        state = _ACTION_STATE.get(service)
        for entity_id in ids:
            if service == "toggle":
                current = self._states.get(entity_id)
                new_state = "off" if current is not None and current.state == "on" else "on"
            elif state is not None:
                new_state = state
            else:
                continue
            self.set_state(entity_id, new_state, extra or None)

    # -- events ----------------------------------------------------------
    def fire_event(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        """Emit a custom event on the in-process bus."""
        self._emit(Event(event_type, dict(data or {})))

    def subscribe(self, event_type: str, handler: Handler) -> Subscription:
        self._subs.setdefault(event_type, []).append(handler)
        return _Subscription(self, event_type, handler)

    def _emit(self, event: Event) -> None:
        for handler in list(self._subs.get(event.event_type, ())):
            handler(event)
        for handler in list(self._subs.get("*", ())):
            handler(event)

    # -- clock -----------------------------------------------------------
    async def advance(self, seconds: float) -> None:
        """Fast-forward the virtual clock by ``seconds`` (VirtualClock only)."""
        if not isinstance(self.clock, VirtualClock):
            raise TypeError("advance() requires a VirtualClock")
        await self.clock.advance(seconds)


class _Subscription:
    def __init__(self, hass: FakeHass, event_type: str, handler: Handler):
        self._hass = hass
        self._event_type = event_type
        self._handler = handler

    def unsubscribe(self) -> None:
        subs = self._hass._subs.get(self._event_type)
        if subs and self._handler in subs:
            subs.remove(self._handler)
