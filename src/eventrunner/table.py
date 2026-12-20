"""A Lua-like table: 1-based array part plus a string-keyed hash part.

EventScript tables (``{1,2,3}``, ``{a=1}``) are 1-indexed and merge array and
dictionary semantics; this class reproduces that for the Python runtime.
"""

from __future__ import annotations

from typing import Any


class Table:
    def __init__(self, array: list[Any] | None = None, hash: dict[str, Any] | None = None):
        object.__setattr__(self, "array", list(array or []))
        object.__setattr__(self, "hash", dict(hash or {}))

    # -- indexing --------------------------------------------------------
    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int) and not isinstance(key, bool) and 1 <= key <= len(self.array):
            return self.array[key - 1]
        return self.hash.get(key)

    def __setitem__(self, key: Any, value: Any) -> None:
        if isinstance(key, int) and not isinstance(key, bool) and key >= 1:
            idx = key - 1
            if idx < len(self.array):
                self.array[idx] = value
            elif idx == len(self.array):
                self.array.append(value)
            else:
                self.array.extend([None] * (idx - len(self.array)) + [value])
        else:
            self.hash[key] = value

    # -- attribute access (dot notation) ---------------------------------
    def __getattr__(self, name: str) -> Any:
        try:
            return self.hash[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name: str, value: Any) -> None:
        if name in ("array", "hash"):
            object.__setattr__(self, name, value)
        else:
            self.hash[name] = value

    def __len__(self) -> int:
        return len(self.array)

    def __bool__(self) -> bool:
        # Lua semantics: any table (even empty) is truthy.
        return True

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, Table):
            return self.array == other.array and self.hash == other.hash
        return NotImplemented

    def __repr__(self) -> str:
        # Lua-style literal, e.g. ``{1, 2, key='value'}`` — much cleaner in logs
        # than ``Table(array=..., hash=...)``.
        parts = [repr(v) for v in self.array]
        parts += [f"{k}={v!r}" for k, v in self.hash.items()]
        return "{" + ", ".join(parts) + "}"
