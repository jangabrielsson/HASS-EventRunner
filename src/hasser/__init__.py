"""hasser — EventRunner-style rules for Home Assistant.

A small runtime that compiles EventScript-style rules to Python (using
``asyncio`` instead of ER7's continuation-passing VM) and runs them against a
Home Assistant backend — emulated in-process for now, WebSocket later.

See ``ER-spec.md`` at the repository root for the design.
"""

__version__ = "0.1.0"
