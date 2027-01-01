"""EventRunner device model: identity, type→facet mapping, and the device table.

The device is the primary object users bind and trigger on (see ER-spec §3.4).
A device is identified by the stable string ``device_id=<uuid>``; its facets
(``temp``, ``bat``, ``value``, …) are the HASS entities it groups, keyed by the
entity's type ``<domain>_<device_class>``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from .props import (
    CONTROLLABLE_DOMAINS,
    DOMAIN_FACET,
    FACET_PROPERTY,
    FACET_TABLE,
    entity_type,
    facet_for,
    facet_property,
)


def device_id(uuid: str) -> str:
    """The canonical EventRunner device identity string."""
    return f"device_id={uuid}"


def to_identifier(name: str) -> str:
    """Turn a HASS device name into an EventRunner identifier (sanitized, camelCase).

    National letters are kept (``Köksö → köksö``); the result is NFKC-normalized
    so it matches what the tokenizer accepts and Python can compile.
    """
    normalized = unicodedata.normalize("NFKC", name)
    words = re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
    if not words:
        return "_"
    result = words[0].lower() + "".join(w.capitalize() for w in words[1:])
    if not result.isidentifier():
        result = "_" + result if result else "_"
    return result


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


@dataclass(frozen=True)
class EntityInfo:
    """An entity's role within its device."""

    entity_id: str
    domain: str
    type: str
    facet: str | None


@dataclass(frozen=True)
class Device:
    """A EventRunner device: a HASS device grouping plus its entities/facets."""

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

    def facets(self) -> list[str]:
        """The distinct facet names across the device's entities (sorted)."""
        return sorted({e.facet for e in self.entities if e.facet})

    def primary_entity(self) -> str | None:
        """Return the device's primary entity.

        Prefer a controllable entity (light/switch/fan/…) over a passive sensor
        when several share the ``value`` facet; fall back to any ``value`` facet,
        then to the first entity.
        """
        for e in self.entities:
            if e.domain in CONTROLLABLE_DOMAINS:
                return e.entity_id
        for e in self.entities:
            if e.facet == "value":
                return e.entity_id
        return self.entities[0].entity_id if self.entities else None

    def primary_type(self) -> str | None:
        """The primary entity's type string (``<domain>_<device_class>`` or domain)."""
        entity = self.primary_entity()
        for e in self.entities:
            if e.entity_id == entity:
                return e.type
        return None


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
        device_class_fallback: dict[str, str] | None = None,
    ) -> "DeviceTable":
        """Build the table; ``device_class_fallback`` supplies state-attributed
        device classes when the registry entry omits one (e.g. Hue battery)."""
        by_device: dict[str, list[EntityInfo]] = {}
        for entity_id, entry in entity_registry.items():
            device_id_ = entry.get("device_id")
            if not device_id_:
                continue
            domain = entity_id.split(".", 1)[0]
            device_class = entry.get("device_class")
            if not device_class and device_class_fallback:
                device_class = device_class_fallback.get(entity_id)
            type_ = entity_type(domain, device_class)
            by_device.setdefault(device_id_, []).append(
                EntityInfo(entity_id, domain, type_, facet_for(domain, device_class))
            )

        devices: list[Device] = []
        names: dict[str, str] = {}
        used: set[str] = set()
        for device_id_, entities in by_device.items():
            meta = device_registry.get(device_id_, {})
            # HASS stores the user-renamed name in ``name_by_user`` and the
            # integration's default name in ``name``; the UI shows the former
            # when set.
            name = meta.get("name_by_user") or meta.get("name") or device_id_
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

    def identifier_of(self, device: "Device") -> str:
        """The auto-generated identifier for *device*, or a sanitized fallback."""
        for identifier, device_id_ in self._names.items():
            if device_id_ == device.id:
                return identifier
        return to_identifier(device.name)
