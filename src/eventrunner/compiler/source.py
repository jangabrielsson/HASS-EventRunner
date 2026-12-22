"""Source-position helpers for error rendering."""

from __future__ import annotations


def line_col(source: str, pos: int) -> tuple[int, int]:
    """Return the 1-based ``(line, column)`` for a character offset."""
    if pos < 0:
        pos = len(source)
    pos = min(pos, len(source))
    line = source.count("\n", 0, pos) + 1
    last_nl = source.rfind("\n", 0, pos)
    col = pos - (last_nl + 1) if last_nl != -1 else pos
    return line, col


def format_source_error(source: str, pos: int, message: str) -> str:
    """Render ``line:col: message`` plus the offending line and a caret."""
    line, col = line_col(source, pos)
    lines = source.splitlines()
    if not lines:
        return f"1:1: {message}"
    if line > len(lines):  # end-of-input after a trailing newline
        line = len(lines)
        col = len(lines[line - 1])
    text = lines[line - 1]
    col = min(col, len(text))
    header = f"{line}:{col}: {message}"
    caret = " " * col + "^"
    return f"{header}\n  {text}\n  {caret}"
