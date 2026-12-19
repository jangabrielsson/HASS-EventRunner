"""Hasser device model: identity, type→facet mapping, and the device table.

The device is the primary object users bind and trigger on (see ER-spec §3.4).
A device is identified by the stable string ``device_id=<uuid>``; its facets
(``temp``, ``bat``, ``value``, …) are the HASS entities it groups, keyed by the
entity's type ``<domain>_<device_class>``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


def device_id(uuid: str) -> str:
    """The canonical Hasser device identity string."""
    return f"device_id={uuid}"


def to_identifier(name: str) -> str:
    """Turn a HASS device name into a Hasser identifier (sanitized, camelCase)."""
    words = re.findall(r"[A-Za-z0-9]+", name)
    if not words:
        return "_"
    return words[0].lower() + "".join(w.capitalize() for w in words[1:])


def _unique(identifier: str, used: set[str]) -> str:
    if identifier not in used:
        used.add(identifier)
        return identifier
    i = 2
    while f"{identifier}_{i}" in used:
        i += 1
    candidate = f"{identifier}_{i}"
    used.add(candidate)
    return candidate


# type (`<domain>_<device_class>`) -> ER7 facet name.
# A starting table, to be grown/aligned against ER7's class props (§3.4.3).
FACET_TABLE: dict[str, str] = {
    "sensor_temperature": "temp",
    "sensor_battery": "bat",
    "sensor_illuminance": "lux",
    "sensor_humidity": "hum",
    "sensor_power": "power",
    "sensor_energy": "energy",
    "binary_sensor_motion": "breached",
    "binary_sensor_occupancy": "breached",
    "binary_sensor_presence": "breached",
    "binary_sensor_door": "breached",
    "binary_sensor_window": "breached",
    "binary_sensor_opening": "breached",
}

# fallback facet by domain when there is no device_class
DOMAIN_FACET: dict[str, str] = {
    "light": "value",
    "switch": "value",
    "fan": "value",
    "lock": "value",
    "cover": "position",
    "climate": "temp",
    "sensor": "value",
    "binary_sensor": "breached",
}


def entity_type(domain: str, device_class: str | None) -> str:
    """Return the entity's type string (``<domain>_<device_class>`` or domain)."""
    if device_class:
        return f"{domain}_{device_class}"
    return domain


def facet_for(domain: str, device_class: str | None) -> str | None:
    """Return the ER7 facet name for an entity, or ``None``."""
    if device_class:
        typed = f"{domain}_{device_class}"
        if typed in FACET_TABLE:
            return FACET_TABLE[typed]
    return DOMAIN_FACET.get(domain)


# facet -> the Hasser property to read from the facet's entity.
# Most facets are aliases for the entity's primary value; a few are derived.
FACET_PROPERTY: dict[str, str] = {
    "value": "value",
    "state": "state",
    "isOn": "isOn",
    "isOff": "isOff",
    "breached": "breached",
    "safe": "safe",
    "position": "position",
}


def facet_property(facet: str) -> str:
    """Return the Hasser property a facet reads (defaults to ``value``)."""
    return FACET_PROPERTY.get(facet, "value")


@dataclass(frozen=True)
class EntityInfo:
    """An entity's role within its device."""

    entity_id: str
    domain: str
    type: str
    facet: str | None


@dataclass(frozen=True)
class Device:
    """A Hasser device: a HASS device grouping plus its entities/facets."""

    id: str
    name: str
    area_id: str | None
    entities: tuple[EntityInfo, ...]

    def facet_entity(self, facet: str) -> str | None:
        """Return the entity id providing ``facet``, or ``None``."""
        for e in self.entities:
            if e.facet == facet:
                return e.entity_id
        return None

    def primary_entity(self) -> str | None:
        """Return the device's primary entity (the ``value`` facet, else the first)."""
        for e in self.entities:
            if e.facet == "value":
                return e.entity_id
        return self.entities[0].entity_id if self.entities else None


class DeviceTable:
    """The auto-generated device table (HomeTable) plus lookups."""

    def __init__(self, devices: list[Device], names: dict[str, str]):
        self._by_id = {d.id: d for d in devices}
        self._names = dict(names)

    @classmethod
    def from_registries(
        cls,
        entity_registry: dict[str, dict[str, Any]],
        device_registry: dict[str, dict[str, Any]],
    ) -> "DeviceTable":
        by_device: dict[str, list[EntityInfo]] = {}
        for entity_id, entry in entity_registry.items():
            device_id_ = entry.get("device_id")
            if not device_id_:
                continue
            domain = entity_id.split(".", 1)[0]
            device_class = entry.get("device_class")
            type_ = entity_type(domain, device_class)
            by_device.setdefault(device_id_, []).append(
                EntityInfo(entity_id, domain, type_, facet_for(domain, device_class))
            )

        devices: list[Device] = []
        names: dict[str, str] = {}
        used: set[str] = set()
        for device_id_, entities in by_device.items():
            meta = device_registry.get(device_id_, {})
            name = meta.get("name") or device_id_
            identifier = _unique(to_identifier(name), used)
            devices.append(
                Device(device_id(device_id_), name, meta.get("area_id"), tuple(entities))
            )
            names[identifier] = device_id(device_id_)
        return cls(devices, names)

    def by_id(self, id_: str) -> Device | None:
        return self._by_id.get(id_)

    def by_name(self, name: str) -> Device | None:
        """Look up by auto-generated identifier or the raw HASS device name."""
        device_id_ = self._names.get(name)
        if device_id_ is not None:
            return self._by_id.get(device_id_)
        for device in self._by_id.values():
            if device.name == name:
                return device
        return None

    def all(self) -> list[Device]:
        return list(self._by_id.values())
