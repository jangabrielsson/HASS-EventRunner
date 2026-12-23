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


class _SimpleEnv:
    """Variable store for standalone expression evaluation (no HASS backend).

    Bare-name reads check the script-variable store first, then fall back to
    the injected builtins (``log``, ``math``, …).
    """

    def __init__(self, builtins: dict[str, Any]):
        object.__setattr__(self, "_vars", {})
        object.__setattr__(self, "_builtins", builtins)

    def __setattr__(self, name: str, value: Any) -> None:
        self._vars[name] = value

    def __getattr__(self, name: str) -> Any:
        value = self._vars.get(name)
        if value is None:
            value = self._builtins.get(name)
        return value


class Evaluator:
    """Compiles and runs EventScript snippets.

    ``eval("return 3 + 4")`` returns 7. Bare names resolve through a per-call
    variable store (``env``), so ``x = 5; return x`` works; ``local`` names are
    Python locals within the snippet.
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
        if env is None:
            env = _SimpleEnv(self.builtins)
        return _first_value(fn(env))

    def compile_to_python(self, source: str) -> str:
        """Return the generated Python source for ``source`` (for debugging)."""
        return codegen.generate(parser.parse(source))

    def compile_to_python_async(self, source: str) -> str:
        """Return the async generated Python source (``async def _script``)."""
        return codegen.generate_async(parser.parse(source))

    async def eval_async(self, source: str, env: Any = None) -> Any:
        """Parse, compile, and run ``source`` as async; await async actions."""
        py_src = self.compile_to_python_async(source)
        namespace = dict(self.builtins)
        exec(compile(py_src, "<event-script>", "exec"), namespace)
        fn = namespace["_script"]
        if env is None:
            env = _SimpleEnv(self.builtins)
        return _first_value(await fn(env))
