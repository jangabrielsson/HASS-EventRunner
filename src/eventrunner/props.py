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
STATE_PROPS = set({"state", "isOn", "isOff", "breached", "safe", "isOpen", "isClosed"})

# The solar constants (recomputed at midnight; usable as ``n/sunset`` etc.).
SOLAR_NAMES = ("sunrise", "sunset", "dawn", "dusk")

# list reduce: 'any' for existentially-true props, 'all' for universally-true.
LIST_ANY = set({"isOn", "breached", "isOpen", "isAnyOff"})
LIST_ALL = set({"isOff", "safe", "isClosed", "isAllOn", "isDead"})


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
    "media_player": "value",
    "lock": "value",
    "cover": "position",
    "climate": "temp",
    "sensor": "value",
    "binary_sensor": "breached",
}

# Domains whose entity controls the device. When a device groups both a
# controllable entity (light/switch/…) and passive sensor entities — which all
# map to the ``value`` facet — the controllable one is the primary entity.
# Auxiliary-but-callable domains (scene/select/script/number) are deliberately
# excluded: they can be activated but are not the device's primary value.
CONTROLLABLE_DOMAINS: frozenset[str] = frozenset({
    "light", "switch", "fan", "siren", "media_player", "cover", "lock",
    "valve", "climate", "water_heater", "vacuum", "humidifier",
})

# facet -> the EventRunner property to read from the facet's entity.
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
    """Return the EventRunner property a facet reads (defaults to ``value``)."""
    return FACET_PROPERTY.get(facet, "value")


# -- user overrides ------------------------------------------------------
# A user config file (TOML) can merge over these tables. The mapping is data,
# so it is mutated in place; the runtime imports these same objects, so it sees
# the overrides without a restart-time re-import.

_OVERRIDE_KEYS = {
    "prop_attribute": PROP_ATTRIBUTE,
    "action_service": ACTION_SERVICE,
    "action_service_by_domain": ACTION_SERVICE_BY_DOMAIN,
    "facet_table": FACET_TABLE,
    "domain_facet": DOMAIN_FACET,
    "facet_property": FACET_PROPERTY,
    "state_props": STATE_PROPS,
    "list_any": LIST_ANY,
    "list_all": LIST_ALL,
}


def _merge_str_dict(target: dict[str, str], source: Any, *, name: str) -> None:
    if source is None:
        return
    if not isinstance(source, dict):
        raise ValueError(f"[{name}] must be a table")
    for key, value in source.items():
        if not isinstance(value, str):
            raise ValueError(f"[{name}] values must be strings, got {key!r} = {value!r}")
    target.update(source)


def _merge_str_set(target: set[str], source: Any, *, name: str) -> None:
    if source is None:
        return
    if not isinstance(source, (list, tuple)):
        raise ValueError(f"[{name}] must be an array of strings")
    if not all(isinstance(x, str) for x in source):
        raise ValueError(f"[{name}] must be an array of strings")
    target.update(source)


def load_overrides(overrides: dict[str, Any]) -> None:
    """Merge a user override mapping over the built-in tables, in place.

    ``overrides`` is the parsed TOML (or an equivalent dict) with top-level keys
    ``prop_attribute``, ``action_service``, ``action_service_by_domain``,
    ``facet_table``, ``domain_facet``, ``facet_property``, ``state_props``,
    ``list_any``, ``list_all``. Dict tables merge (existing keys win to the
    override); set tables extend.
    """
    if not overrides:
        return
    unknown = set(overrides) - set(_OVERRIDE_KEYS)
    if unknown:
        raise ValueError(f"unknown props override section(s): {sorted(unknown)}")

    _merge_str_dict(PROP_ATTRIBUTE, overrides.get("prop_attribute"), name="prop_attribute")
    _merge_str_dict(ACTION_SERVICE, overrides.get("action_service"), name="action_service")
    _merge_str_dict(FACET_TABLE, overrides.get("facet_table"), name="facet_table")
    _merge_str_dict(DOMAIN_FACET, overrides.get("domain_facet"), name="domain_facet")
    _merge_str_dict(FACET_PROPERTY, overrides.get("facet_property"), name="facet_property")

    by_domain = overrides.get("action_service_by_domain")
    if by_domain is not None:
        if not isinstance(by_domain, dict):
            raise ValueError("[action_service_by_domain] must be a table of tables")
        for domain, verbs in by_domain.items():
            if not isinstance(verbs, dict):
                raise ValueError(
                    f"[action_service_by_domain.{domain}] must be a table"
                )
            _merge_str_dict(
                ACTION_SERVICE_BY_DOMAIN.setdefault(domain, {}),
                verbs,
                name=f"action_service_by_domain.{domain}",
            )

    _merge_str_set(STATE_PROPS, overrides.get("state_props"), name="state_props")
    _merge_str_set(LIST_ANY, overrides.get("list_any"), name="list_any")
    _merge_str_set(LIST_ALL, overrides.get("list_all"), name="list_all")
