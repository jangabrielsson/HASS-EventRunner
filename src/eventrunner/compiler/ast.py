"""EventScript AST nodes shared by the parser and the code generator.

The parser builds these nodes from a token stream; the code generator walks
them and emits Python source. Both layers depend only on this module, so its
field names are a stable contract — do not rename fields without updating both.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Expr:
    """Marker base for expression nodes."""


@dataclass(frozen=True)
class Num(Expr):
    value: int | float


@dataclass(frozen=True)
class Str(Expr):
    value: str


@dataclass(frozen=True)
class Bool(Expr):
    value: bool


@dataclass(frozen=True)
class Nil(Expr):
    """The ``nil`` literal (maps to Python ``None``)."""


@dataclass(frozen=True)
class Name(Expr):
    name: str


@dataclass(frozen=True)
class Unary(Expr):
    op: str  # 'neg' | 'not'
    operand: Expr


@dataclass(frozen=True)
class Binary(Expr):
    op: str  # 'add' | 'sub' | 'mul' | 'div' | 'mod' | 'pow' | 'concat' |
    #        # 'eq' | 'ne' | 'lt' | 'le' | 'gt' | 'ge' | 'and' | 'or' | 'nilco'
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Call(Expr):
    func: Expr  # Name for the MVP (e.g. ``log(...)``); Attr for ``math.floor`` later
    args: list[Expr]


@dataclass(frozen=True)
class Index(Expr):
    obj: Expr
    index: Expr


@dataclass(frozen=True)
class Attr(Expr):
    obj: Expr
    name: str


@dataclass(frozen=True)
class Lambda(Expr):
    """``x -> body`` / ``function(x, y) … end`` — an anonymous function.

    ``body`` is a single expression (arrow form) or a list of statements
    (``function … end`` block form).
    """
    params: list[str]
    body: Expr | list[Stmt]


@dataclass(frozen=True)
class Table(Expr):
    # (key, value) pairs; key is None for a positional (array) entry.
    fields: list[tuple[Optional[Expr], Expr]]


@dataclass(frozen=True)
class Event(Expr):
    """``#name{k=v}`` trigger atom; fields are (key, value) pairs."""
    name: str
    fields: list[tuple[str, Expr]]


@dataclass(frozen=True)
class Property(Expr):
    """``obj:prop`` read (e.g. ``motion:breached``)."""
    obj: Expr
    name: str


@dataclass(frozen=True)
class Daily(Expr):
    """``@HH:MM`` / ``@{t1,t2}`` daily time trigger (seconds since midnight)."""
    times: list[Expr]


@dataclass(frozen=True)
class Interval(Expr):
    """``@@interval`` repeating trigger (seconds)."""
    seconds: Expr


@dataclass(frozen=True)
class Between(Expr):
    """``T1..T2`` time-window guard (seconds since midnight)."""
    start: Expr
    stop: Expr


@dataclass(frozen=True)
class PlusTime(Expr):
    """``+/X`` — long time X seconds from now."""
    operand: Expr


@dataclass(frozen=True)
class Today(Expr):
    """``t/X`` — long time at X today (midnight + X)."""
    operand: Expr


@dataclass(frozen=True)
class NextTime(Expr):
    """``n/X`` — long time of the next X (today or tomorrow)."""
    operand: Expr


@dataclass(frozen=True)
class GlobalVar(Expr):
    """``$var`` (HASS-global) or ``$$var`` (EventRunner-local persistent) reference."""
    name: str
    scope: str  # '$' = HASS-global entity; '$$' = EventRunner-local persistent


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Stmt:
    """Marker base for statement nodes."""


@dataclass(frozen=True)
class Return(Stmt):
    values: list[Expr]


@dataclass(frozen=True)
class Break(Stmt):
    """``break`` — exit the innermost loop."""


@dataclass(frozen=True)
class Assign(Stmt):
    target: Expr  # Name, Attr (``t.x``), or Index (``t[1]``)
    value: Expr


@dataclass(frozen=True)
class Local(Stmt):
    names: list[str]
    values: Optional[list[Expr]]  # None => "local x" with no initializer


@dataclass(frozen=True)
class Compound(Stmt):
    target: Name
    op: str  # 'add' | 'sub' | 'mul' | 'div' | 'mod'
    value: Expr


@dataclass(frozen=True)
class If(Stmt):
    cond: Expr
    body: list[Stmt]
    else_ifs: list[tuple[Expr, list[Stmt]]]
    else_body: Optional[list[Stmt]]


@dataclass(frozen=True)
class ForNumeric(Stmt):
    name: str
    start: Expr
    stop: Expr
    step: Optional[Expr]
    body: list[Stmt]


@dataclass(frozen=True)
class ForIn(Stmt):
    """``for k, v in pairs(t) do ... end`` iterator loop."""
    names: list[str]
    iter: Expr
    body: list[Stmt]


@dataclass(frozen=True)
class While(Stmt):
    cond: Expr
    body: list[Stmt]


@dataclass(frozen=True)
class Repeat(Stmt):
    body: list[Stmt]
    cond: Expr  # evaluated after the body; repeat until this is true


@dataclass(frozen=True)
class Block(Stmt):
    """``do ... end`` — a bare block that introduces a local scope."""
    body: list[Stmt]


@dataclass(frozen=True)
class Case(Stmt):
    """``case expr ... || label >> body ... end`` — constant dispatch.

    ``clauses`` is a list of ``(label, body)``. A label is a constant
    expression (folded to a literal by the codegen) or ``Name('_')`` for the
    default/wildcard branch.
    """
    subject: Expr
    clauses: list[tuple[Expr, list[Stmt]]]


@dataclass(frozen=True)
class ExprStmt(Stmt):
    expr: Expr  # a bare function call used as a statement


@dataclass(frozen=True)
class SetProp(Stmt):
    """``obj:prop = value`` (e.g. ``dim:value = 42``)."""
    obj: Expr
    name: str
    value: Expr


@dataclass(frozen=True)
class SetVar(Stmt):
    """``$var = value`` / ``$$var = value``."""
    name: str
    scope: str  # '$' or '$$'
    value: Expr


@dataclass(frozen=True)
class TriggerVar(Stmt):
    """``triggerVar a, b, …`` — declare bare globals as trigger variables."""
    names: list[str]


@dataclass(frozen=True)
class Rule:
    """A whole rule: condition expression + action statements."""
    cond: Expr
    action: list[Stmt]
    single: bool = False
