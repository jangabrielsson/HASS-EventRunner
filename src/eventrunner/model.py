"""Core value types shared across eventrunner: HASS states and events."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class State:
    """An immutable snapshot of a HASS entity state.

    Mirrors Home Assistant's ``State``: ``state`` is always a string, and any
    extra data lives in ``attributes``.
    """

    entity_id: str
    state: str
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Event:
    """A HASS event-bus event."""

    event_type: str
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def state_changed(
        cls, entity_id: str, old_state: State | None, new_state: State | None
    ) -> "Event":
        """Build the standard HASS ``state_changed`` event payload."""
        return cls(
            "state_changed",
            {
                "entity_id": entity_id,
                "old_state": old_state,
                "new_state": new_state,
            },
        )
