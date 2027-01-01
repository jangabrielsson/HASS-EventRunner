"""EventScript lexer.

A pure function ``source text -> list[Token]`` plus a small cursor helper
(``TokenStream``).  This mirrors the semantics of ER7's ``Tokenizer.lua``:
tokens record their source position and raw text, time/duration literals are
folded to seconds at lex time, and comments/whitespace are skipped silently.

Long-date literals (``YYYY/MM/DD[...]`` and ``/MM/DD[...]``) are intentionally
out of scope; they lex as ordinary numbers/operators.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .source import format_source_error

__all__ = ["Token", "TokenizeError", "tokenize", "TokenStream"]


@dataclass(frozen=True)
class Token:
    """A single EventScript token."""

    type: str
    value: Any
    pos: int
    text: str


class TokenizeError(Exception):
    """Raised when source text cannot be tokenized."""

    def __init__(self, message: str, pos: int, source: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.pos = pos
        self.source = source

    def __str__(self) -> str:
        if self.source is not None:
            return format_source_error(self.source, self.pos, self.message)
        return self.message


# ---------------------------------------------------------------------------
# Symbol table
# ---------------------------------------------------------------------------

_SYMBOLS: dict[str, tuple[str, Any]] = {
    "=>": ("rule", "rule"),
    "=": ("assign", "assign"),
    ":": ("colon", "colon"),
    ";": ("semicolon", "semicolon"),
    ",": ("comma", "comma"),
    ".": ("dot", "dot"),
    "(": ("lpar", "lpar"),
    ")": ("rpar", "rpar"),
    "{": ("lbra", "lbra"),
    "}": ("rbra", "rbra"),
    "[": ("lsqb", "lsqb"),
    "]": ("rsqb", "rsqb"),
    "&": ("op", "and"),
    "|": ("op", "or"),
    "!": ("op", "not"),
    ">": ("op", "greater_than"),
    "<": ("op", "less_than"),
    ">=": ("op", "greater_equal"),
    "<=": ("op", "less_equal"),
    "==": ("op", "equal"),
    "~=": ("op", "not_equal"),
    "!=": ("op", "not_equal"),
    "+": ("op", "plus"),
    "-": ("op", "minus"),
    "*": ("op", "multiply"),
    "/": ("op", "divide"),
    "%": ("op", "modulo"),
    "^": ("op", "power"),
    "??": ("op", "nilco"),
    "..": ("betw", "betw"),
    "++": ("conc", "conc"),
    "===": ("match", "match"),
    "+=": ("incvar", "plus"),
    "-=": ("incvar", "minus"),
    "*=": ("incvar", "multiply"),
    "/=": ("incvar", "divide"),
    "%=": ("incvar", "modulo"),
    "->": ("lambda_arrow", "lambda_arrow"),
    "||": ("case_bar", "case_bar"),
    ">>": ("case_arrow", "case_arrow"),
    "@": ("daily", "daily"),
    "@@": ("interv", "interv"),
    "$": ("gv", "gv"),
    "$$": ("qv", "qv"),
    "$$$": ("pv", "pv"),
    "t/": ("today", "today"),
    "n/": ("nexttime", "nexttime"),
    "+/": ("plustime", "plustime"),
}

# Priority order for symbols: multi-char tokens must be tried before their
# single-char prefixes (=== before == before =, .. before ., etc.).
_SYMBOL_ORDER: tuple[str, ...] = (
    "===", "==", "=>",
    ">=", "<=", "!=", "~=", ">>", ">", "<",
    "->", "-=",
    "..", ".",
    "++", "+=", "+/", "+",
    "??",
    "@@", "@",
    "$$$", "$$", "$",
    "||", "|",
    "*=", "*",
    "/=", "/",
    "%=", "%",
    "^",
    "t/", "n/",
    "=", ":", ";", ",", "(", ")", "{", "}", "[", "]",
    "&", "!", "-",
)

_KEYWORDS: dict[str, tuple[str, Any]] = {
    "local": ("local", "local"),
    "function": ("function", "function"),
    "end": ("end", "end"),
    "if": ("if", "if"),
    "then": ("then", "then"),
    "else": ("else", "else"),
    "elseif": ("elseif", "elseif"),
    "while": ("while", "while"),
    "do": ("do", "do"),
    "loop": ("loop", "loop"),
    "repeat": ("repeat", "repeat"),
    "until": ("until", "until"),
    "return": ("return", "return"),
    "break": ("break", "break"),
    "for": ("for", "for"),
    "in": ("in", "in"),
    "case": ("case", "case"),
    "single": ("single", "single"),
    "since": ("since", "since"),
    "debounce": ("debounce", "debounce"),
    "cooldown": ("cooldown", "cooldown"),
    "every": ("every", "every"),
    "first_in": ("first_in", "first_in"),
    "triggerVar": ("triggervar", "triggervar"),
    "nil": ("nil", False),
    "true": ("true", True),
    "false": ("false", False),
    "not": ("op", "not"),
    "and": ("op", "and"),
    "or": ("op", "or"),
}

_DURATION_MULTIPLIERS: dict[str, int] = {
    "sec": 1,
    "s": 1,
    "min": 60,
    "hr": 3600,
    "h": 3600,
    "d": 86400,
}


# ---------------------------------------------------------------------------
# Rule handlers
# ---------------------------------------------------------------------------

_Handler = Callable[[re.Match[str]], Optional[Token]]


def _skip(_match: re.Match[str]) -> None:
    return None


def _event(match: re.Match[str]) -> Token:
    text = match.group(0)
    return Token("event", text[1:], match.start(), text)


def _symbol(sym: str) -> _Handler:
    ttype, value = _SYMBOLS[sym]

    def handler(match: re.Match[str]) -> Token:
        return Token(ttype, value, match.start(), match.group(0))

    return handler


def _hhmmss(match: re.Match[str]) -> Token:
    text = match.group(0)
    h = int(text[0:2])
    m = int(text[3:5])
    s = int(text[6:8])
    return Token("number", h * 3600 + m * 60 + s, match.start(), text)


def _hhmm(match: re.Match[str]) -> Token:
    text = match.group(0)
    h = int(text[0:2])
    m = int(text[3:5])
    return Token("number", h * 3600 + m * 60, match.start(), text)


def _duration(match: re.Match[str]) -> Token:
    text = match.group(0)
    number_text = match.group(1)
    unit = match.group(2)
    number: Any = float(number_text) if "." in number_text else int(number_text)
    return Token("number", number * _DURATION_MULTIPLIERS[unit], match.start(), text)


def _time_error(match: re.Match[str]) -> Token:
    raise TokenizeError("Time literals must be HH:MM or HH:MM:SS", match.start())


def _float(match: re.Match[str]) -> Token:
    text = match.group(0)
    return Token("number", float(text), match.start(), text)


def _int(match: re.Match[str]) -> Token:
    text = match.group(0)
    return Token("number", int(text), match.start(), text)


def _string(match: re.Match[str]) -> Token:
    text = match.group(0)
    return Token("string", text[1:-1], match.start(), text)


def _identifier(match: re.Match[str]) -> Token:
    text = match.group(0)
    normalized = unicodedata.normalize("NFKC", text)
    if not normalized.isidentifier():
        raise TokenizeError(f"invalid identifier {text!r}", match.start(), None)
    entry = _KEYWORDS.get(normalized)
    if entry is not None:
        return Token(entry[0], entry[1], match.start(), text)
    return Token("identifier", normalized, match.start(), text)


# ---------------------------------------------------------------------------
# Rule table (ordered; first match at the current position wins)
# ---------------------------------------------------------------------------

_RULES: list[tuple[re.Pattern[str], _Handler]] = [
    # Whitespace and comments produce no token.
    (re.compile(r"[ \t\n]+"), _skip),
    (re.compile(r"--[^\n]*"), _skip),
    # #myEvent
    (re.compile(r"#[A-Za-z_][A-Za-z0-9_]*"), _event),
]

_RULES.extend(
    (re.compile(re.escape(sym)), _symbol(sym)) for sym in _SYMBOL_ORDER
)

# Number literals.  Order is load-bearing: HH:MM:SS / HH:MM first, then
# durations, then the "bad time" error, then float, then plain int.
_RULES.extend(
    [
        (re.compile(r"[0-9][0-9]:[0-9][0-9]:[0-9][0-9]"), _hhmmss),
        (re.compile(r"[0-9][0-9]:[0-9][0-9]"), _hhmm),
        (
            re.compile(r"([0-9]+(?:\.[0-9]+)?)(sec|s|min|hr|h|d)(?![A-Za-z])"),
            _duration,
        ),
        (re.compile(r"[0-9]+:[0-9]+:[0-9]+"), _time_error),
        (re.compile(r"[0-9]+:[0-9]+"), _time_error),
        (re.compile(r"[0-9]+\.[0-9]+"), _float),
        (re.compile(r"[0-9]+"), _int),
    ]
)

_RULES.extend(
    [
        # Strings (no escape sequences; stop at the first matching quote).
        (re.compile(r'"[^"]*"'), _string),
        (re.compile(r"'[^']*'"), _string),
        # Identifiers / keywords (last, so t/ and n/ win over the names t, n).
        # Unicode letters are allowed (NFKC-normalized), matching Python's
        # identifier rules so the generated code stays valid.
        (re.compile(r"[^\W\d]\w*"), _identifier),
    ]
)


def tokenize(source: str) -> list[Token]:
    """Split *source* into EventScript tokens.

    Raises :class:`TokenizeError` on any character that matches no rule.
    """
    tokens: list[Token] = []
    pos = 0
    length = len(source)

    while pos < length:
        for pattern, handler in _RULES:
            match = pattern.match(source, pos)
            if match is None:
                continue
            if match.end() == pos:
                # A rule must consume at least one character; a zero-width
                # match would loop forever.
                raise TokenizeError(
                    f"Tokenizer rule {pattern.pattern!r} matched zero characters "
                    f"at position {pos}",
                    pos,
                    source,
                )
            pos = match.end()
            try:
                token = handler(match)
            except TokenizeError as exc:
                exc.source = source
                raise
            if token is not None:
                tokens.append(token)
            break
        else:
            ch = source[pos]
            raise TokenizeError(
                f"Unexpected character {ch!r} at position {pos}", pos, source
            )

    return tokens


class TokenStream:
    """A small cursor over an already-tokenized list."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.last: Token | None = None

    def peek(self, n: int = 1) -> Token | None:
        """Return the token at index ``pos + n - 1``, or ``None``."""
        index = self.pos + n - 1
        if 0 <= index < len(self.tokens):
            return self.tokens[index]
        return None

    def next(self) -> Token | None:
        """Advance and return the current token (or ``None`` at end of input)."""
        token = self.tokens[self.pos] if self.pos < len(self.tokens) else None
        if token is not None:
            self.pos += 1
            self.last = token
        return token

    def match(self, *types: str) -> Token | None:
        """Consume the current token iff its type is one of *types*."""
        token = self.peek()
        if token is not None and token.type in types:
            self.pos += 1
            self.last = token
            return token
        return None

    def expect(self, type: str) -> Token:
        """Consume and return the current token, else raise :class:`TokenizeError`."""
        token = self.peek()
        if token is not None and token.type == type:
            self.pos += 1
            return token
        if token is None:
            detail = "end of input"
            pos = -1
        else:
            detail = f"token {token.type!r} ({token.text!r})"
            pos = token.pos
        raise TokenizeError(f"Expected {type!r}, got {detail}", pos)

    def save(self) -> int:
        """Snapshot the current cursor position."""
        return self.pos

    def restore(self, pos: int) -> None:
        """Reset the cursor to a previously saved position."""
        self.pos = pos
