"""Expression/script evaluation: parse → codegen → compile → run.

This is the synchronous ``er.eval()`` side of ER7. A full ``EventRunner`` (rules,
triggers, event dispatch) builds on this in a later module; for now it compiles
and runs a snippet of EventScript as a Python function.
"""

from __future__ import annotations

from typing import Any

from . import builtins as _builtins
from .compiler import codegen, parser


def _default_builtins() -> dict[str, Any]:
    return {name: getattr(_builtins, name) for name in dir(_builtins) if not name.startswith("_")}


def _first_value(result: Any) -> Any:
    """Take the first return value (Lua truncation), expanding a multi-value call.

    ``return foo(2,3)`` compiles to ``return (foo(2,3),)``; a Python tuple return
    from ``foo`` means multiple values, so a 1-tuple-of-tuple is flattened.
    """
    if isinstance(result, tuple):
        if len(result) == 1 and isinstance(result[0], tuple):
            result = result[0]
        return result[0] if result else None
    return result


class Evaluator:
    """Compiles and runs EventScript snippets.

    ``eval("return 3 + 4")`` returns 7. Each call compiles to a fresh function,
    so variable scope is per-call (MVP: no persistent EventScript globals yet —
    a known deviation from ER7's shared global store, documented in ER-spec).
    """

    def __init__(self, builtins: dict[str, Any] | None = None):
        self.builtins = _default_builtins()
        if builtins:
            self.builtins.update(builtins)

    def eval(self, source: str, env: Any = None) -> Any:
        """Parse, compile, and run ``source``; return the first return value."""
        py_src = self.compile_to_python(source)
        namespace = dict(self.builtins)
        exec(compile(py_src, "<event-script>", "exec"), namespace)
        fn = namespace["_script"]
        return _first_value(fn(env))

    def compile_to_python(self, source: str) -> str:
        """Return the generated Python source for ``source`` (for debugging)."""
        return codegen.generate(parser.parse(source))
