"""Property/action vocabulary — the data-driven mapping between EventScript
``:prop`` names and Home Assistant domains, attributes, services and transforms.

This is the single home for the mapping tables that used to be split between
``device.py`` (facets) and ``runtime.py`` (props, actions, transforms). Keeping
them together makes the vocabulary legible and is the first step toward a
user-overridable config file (which would merge over these defaults).
"""

from __future__ import annotations

from typing import Any


# -- transforms (small, named value mappers) ------------------------------
# These are referenced by name so a future config can point at them. Read and
# write are inverse transforms where a scale is involved (e.g. ``brightness_pct``
# reads 0-255 -> 0-100, ``pct_to_255`` writes 0-100 -> 0-255).


def as_number(value: Any) -> float | None:
    """Return ``value`` as a float, or ``None`` (bools are not numbers)."""
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def coerce_value(s: Any) -> Any:
    """Lenient ``:value`` coercion: on/off -> bool, numeric -> float, else str."""
    if s in ("on", "true"):
        return True
    if s in ("off", "false"):
        return False
    try:
        return float(s)
    except (TypeError, ValueError):
        return s


def coerce(s: Any) -> Any:
    """Lenient coercion: numeric strings become floats, else stay as-is."""
    try:
        return float(s)
    except (TypeError, ValueError):
        return s


def brightness_pct(brightness: Any) -> int:
    """Map a HASS 0-255 brightness attribute to ER7's 0-100 percent scale."""
    try:
        return max(0, min(100, round(float(brightness) / 255.0 * 100)))
    except (TypeError, ValueError):
        return 0


def pct_to_255(value: Any) -> int:
    """Map an ER7 0-100 percent to a HASS 0-255 brightness (1..255)."""
    pct = as_number(value)
    if pct is None:
        return 255
    return max(1, min(255, round(pct / 100.0 * 255)))


def level_pct(level: Any) -> int:
    """Map a HASS 0-1 fraction (``volume_level``) to ER7's 0-100 percent."""
    try:
        return max(0, min(100, round(float(level) * 100)))
    except (TypeError, ValueError):
        return 0


def pct_to_level(value: Any) -> float:
    """Map an ER7 0-100 percent to a HASS 0-1 ``volume_level`` fraction."""
    pct = as_number(value)
    if pct is None:
        return 1.0
    return max(0.0, min(1.0, pct / 100.0))


TRANSFORMS: dict[str, Any] = {
    "coerce_value": coerce_value,
    "coerce": coerce,
    "brightness_pct": brightness_pct,
    "pct_to_255": pct_to_255,
    "level_pct": level_pct,
    "pct_to_level": pct_to_level,
}


# -- boolean/state predicates and list reduce ----------------------------
STATE_PROPS = frozenset({"state", "isOn", "isOff", "breached", "safe", "isOpen", "isClosed"})

# list reduce: 'any' for existentially-true props, 'all' for universally-true.
LIST_ANY = frozenset({"isOn", "breached", "isOpen", "isAnyOff"})
LIST_ALL = frozenset({"isOff", "safe", "isClosed", "isAllOn", "isDead"})


# -- prop -> HASS attribute ----------------------------------------------
# Props backed by an entity *attribute* rather than the entity state. The read
# falls back to the state for measurement props on sensors (temp/bat/…).
PROP_ATTRIBUTE: dict[str, str] = {
    "temp": "current_temperature",
    "position": "current_position",
    "brightness": "brightness",
    "color": "rgb_color",
    "temperature": "color_temp",
    "volume": "volume_level",
}


# -- actions (verb -> HASS service) --------------------------------------
# The generic map holds near-universal verbs; the per-domain map holds verbs
# whose service name is domain-scoped (open/close/stop, play/pause/…).
ACTION_SERVICE: dict[str, str] = {
    "on": "turn_on",
    "off": "turn_off",
    "toggle": "toggle",
    "start": "turn_on",
    "kill": "turn_off",
}

ACTION_SERVICE_BY_DOMAIN: dict[str, dict[str, str]] = {
    "media_player": {
        "play": "media_play",
        "pause": "media_pause",
        "stop": "media_stop",
        "next": "media_next_track",
        "previous": "media_previous_track",
        "prev": "media_previous_track",
    },
    "cover": {
        "open": "open_cover",
        "close": "close_cover",
        "stop": "stop_cover",
    },
    "lock": {
        "open": "unlock",
        "close": "lock",
        "lock": "lock",
        "unlock": "unlock",
    },
    "valve": {
        "open": "open_valve",
        "close": "close_valve",
        "stop": "stop_valve",
    },
}


# -- facets (type -> facet, domain -> facet, facet -> read prop) ----------
# type is ``<domain>_<device_class>`` (see ``entity_type``).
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
    "temp": "temp",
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


def facet_property(facet: str) -> str:
    """Return the Hasser property a facet reads (defaults to ``value``)."""
    return FACET_PROPERTY.get(facet, "value")
