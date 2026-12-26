"""eventrunner — EventRunner-style rules for Home Assistant.

A small runtime that compiles EventScript-style rules to Python (using
``asyncio`` instead of ER7's continuation-passing VM) and runs them against a
Home Assistant backend — emulated in-process for now, WebSocket later.

See ``docs/ER-spec.md`` for the design.
"""

__version__ = "0.1.15"

# Libraries must not configure logging (the embedding app owns that). Attach a
# NullHandler so an unconfigured run doesn't emit "no handler found" noise; the
# records still propagate to the root logger for the app (CLI or HASS) to handle.
import logging as _logging

_logging.getLogger("eventrunner").addHandler(_logging.NullHandler())
