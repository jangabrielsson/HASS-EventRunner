"""EventScript code generator.

Walks an EventScript AST and emits Python source.  Two entry points are
provided:

* :func:`generate` emits ``_script(env)`` for a list of statements;
* :func:`generate_rule` emits ``async def _rule(env, event)`` for a rule.

The emitted source is compiled and executed by the runtime, which then calls
the generated function.

The generated function always returns a tuple.  A bare ``return`` produces the
empty tuple ``()``, a single value produces a one-element tuple, and multiple
values produce a plain parenthesised tuple.  The caller reads the first element
to reproduce Lua's "multiple return truncates to first value" semantics.
"""

from __future__ import annotations

from eventrunner.compiler import ast
from eventrunner.props import SOLAR_NAMES as _SOLAR_NAMES

__all__ = ["generate", "generate_rule"]

_BINARY_OPS = {
    "add": "+",
    "sub": "-",
    "mul": "*",
    "div": "/",
    "mod": "%",
    "pow": "**",
    "eq": "==",
    "ne": "!=",
    "lt": "<",
    "le": "<=",
    "gt": ">",
    "ge": ">=",
    "and": "and",
    "or": "or",
}

_COMPOUND_OPS = {
    "add": "+=",
    "sub": "-=",
    "mul": "*=",
    "div": "/=",
    "mod": "%=",
}

# EventScript builtin names that need access to the runtime ``env`` object.
_ENV_BUILTINS = {"post": "post_event", "syslog": "syslog", "defvar": "defvar", "eval": "eval", "assert": "assert_"}


def _dq(text: str) -> str:
    """Return *text* as a double-quoted Python string literal."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _prop_obj(obj: ast.Expr, tvars: frozenset[str], async_mode: bool, locals: frozenset[str]) -> str:
    """Return the evaluated object of a property access.

    A bare name is evaluated (``env.name`` — its bound value, or nil if
    unbound); a dotted path stays a string (``"kitchen.light"``) walked by the
    runtime; a quoted string is a literal device/entity reference; a table is
    a list of references. Device names are therefore always *strings*, never
    reserved language identifiers.
    """
    if isinstance(obj, ast.Name):
        return _expr(obj, tvars, async_mode, locals)
    if isinstance(obj, ast.Attr):
        return _dq(_dotted_path(obj))
    if isinstance(obj, ast.Str):
        return _dq(obj.value)
    if isinstance(obj, ast.Table):
        items = [_prop_obj(v, tvars, async_mode, locals) for key, v in obj.fields if key is None]
        return "[" + ", ".join(items) + "]"
    return _expr(obj, tvars, async_mode, locals)


def _dotted_path(obj: ast.Expr) -> str:
    parts: list[str] = []
    while isinstance(obj, ast.Attr):
        parts.append(obj.name)
        obj = obj.obj
    if not isinstance(obj, ast.Name):
        raise NotImplementedError("dotted path must end in a name")
    parts.append(obj.name)
    return ".".join(reversed(parts))


def _truefor_expr(node: ast.Call, tvars: frozenset[str], async_mode: bool, locals: frozenset[str]) -> str:
    """``trueFor(duration, expr)`` — a stateful head guard: true once ``expr``
    has been continuously true for ``duration`` seconds.

    Rendered as ``env.trueFor(...)``; the key is the call-site node id, so the
    runtime keeps a separate timer per ``trueFor`` call (disambiguated by rule
    id, which is assigned at registration).
    """
    if len(node.args) != 2:
        raise NotImplementedError("trueFor expects (duration, expression)")
    duration = _expr(node.args[0], tvars, async_mode, locals)
    inner = _expr(node.args[1], tvars, async_mode, locals)
    return f"env.trueFor({duration}, {inner}, {id(node)})"


def _once_expr(node: ast.Call, tvars: frozenset[str], async_mode: bool, locals: frozenset[str]) -> str:
    """``once(expr)`` / ``once(expr, duration)`` — a rising-edge head guard.

    Rendered as ``env.once(...)``; the key is the call-site node id, so the
    runtime keeps separate edge state per ``once`` call (per rule).
    """
    if len(node.args) not in (1, 2):
        raise NotImplementedError("once expects (expr) or (expr, duration)")
    inner = _expr(node.args[0], tvars, async_mode, locals)
    if len(node.args) == 2:
        duration = _expr(node.args[1], tvars, async_mode, locals)
        return f"env.once({inner}, {duration}, {id(node)})"
    return f"env.once({inner}, None, {id(node)})"


def _assign_lvalue(
    node: ast.Expr, tvars: frozenset[str], async_mode: bool, locals: frozenset[str]
) -> str:
    """Render an assignment target as a writable lvalue.

    A bare or trigger-var name renders as ``env.name`` (a write through the
    shared global store, so ``pump = true`` writes a registered trigger var); a
    local renders as a plain Python name; ``t.x`` / ``t[i]`` recurse.
    """
    if isinstance(node, ast.Name):
        if node.name in locals:
            return node.name
        return f"env.{node.name}"
    if isinstance(node, ast.Attr):
        return f"({_expr(node.obj, tvars, async_mode, locals)}.{node.name})"
    if isinstance(node, ast.Index):
        return (
            f"({_expr(node.obj, tvars, async_mode, locals)}"
            f"[{_expr(node.index, tvars, async_mode, locals)}])"
        )
    raise NotImplementedError(f"cannot assign to {type(node).__name__}")


def _expr(
    node: ast.Expr,
    tvars: frozenset[str] = frozenset(),
    async_mode: bool = False,
    locals: frozenset[str] = frozenset(),
) -> str:
    """Return the Python source string for an expression node.

    ``tvars`` names trigger variables, rendered as ``env.get_trigger(name)``.
    ``locals`` names ``local``/loop/event-bound variables, rendered as plain
    Python locals. Any other bare name is an ER7 global, rendered as ``env.name``.
    """
    if isinstance(node, ast.Num):
        return repr(node.value)
    if isinstance(node, ast.Str):
        return repr(node.value)
    if isinstance(node, ast.Bool):
        return "True" if node.value else "False"
    if isinstance(node, ast.Nil):
        return "None"
    if isinstance(node, ast.Name):
        if node.name in tvars:
            return f"env.get_trigger({_dq(node.name)})"
        if node.name in locals:
            return node.name
        return f"env.{node.name}"
    if isinstance(node, ast.Event):
        # ``#name{k=v}`` is shorthand for ``{type='name', k=v, ...}``.
        parts = [f"'type': {_dq(node.name)}"]
        parts.extend(f"{key!r}: {_expr(value, tvars, async_mode, locals)}" for key, value in node.fields)
        return f"table([], {{{', '.join(parts)}}})"
    if isinstance(node, ast.Lambda):
        # ``x -> body`` — a sync expression-body lambda; the params become Python
        # locals in the body, and ``env`` is captured by the enclosing function.
        if isinstance(node.body, list):
            raise NotImplementedError("a block-body function must be assigned to a name")
        params = ", ".join(node.params)
        body = _expr(node.body, tvars, False, locals | frozenset(node.params))
        return f"(lambda {params}: {body})"
    if isinstance(node, ast.Unary):
        if node.op == "neg":
            return "(-" + _expr(node.operand, tvars, async_mode, locals) + ")"
        if node.op == "not":
            return "(not " + _expr(node.operand, tvars, async_mode, locals) + ")"
        raise NotImplementedError(f"Unary operator {node.op!r} not supported")
    if isinstance(node, ast.Binary):
        left = _expr(node.left, tvars, async_mode, locals)
        right = _expr(node.right, tvars, async_mode, locals)
        if node.op == "concat":
            return f"concat({left}, {right})"
        if node.op == "nilco":
            return f"coalesce({left}, {right})"
        sym = _BINARY_OPS.get(node.op)
        if sym is None:
            raise NotImplementedError(f"Binary operator {node.op!r} not supported")
        return f"({left} {sym} {right})"
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.name == "trueFor":
            return _truefor_expr(node, tvars, async_mode, locals)
        if isinstance(node.func, ast.Name) and node.func.name == "once":
            return _once_expr(node, tvars, async_mode, locals)
        args = ", ".join(_expr(a, tvars, async_mode, locals) for a in node.args)
        if isinstance(node.func, ast.Name) and node.func.name in _ENV_BUILTINS:
            call = f"env.{_ENV_BUILTINS[node.func.name]}({args})"
        else:
            call = f"{_expr(node.func, tvars, async_mode, locals)}({args})"
        if async_mode:
            # A called function may be sync or async; await either way.
            return f"(await maybe_await({call}))"
        return call
    if isinstance(node, ast.Index):
        return f"({_expr(node.obj, tvars, async_mode, locals)}[{_expr(node.index, tvars, async_mode, locals)}])"
    if isinstance(node, ast.Attr):
        return f"({_expr(node.obj, tvars, async_mode, locals)}.{node.name})"
    if isinstance(node, ast.Property):
        if node.name == "trigger":
            # ``obj:prop:trigger`` fires on any value event, whatever the value.
            return "True"
        return f"env.get_prop({_prop_obj(node.obj, tvars, async_mode, locals)}, {_dq(node.name)})"
    if isinstance(node, ast.GlobalVar):
        return f"env.get_var({_dq(node.name)})"
    if isinstance(node, ast.Daily):
        times = ", ".join(_expr(t, tvars, async_mode, locals) for t in node.times)
        return f"env.daily([{times}])"
    if isinstance(node, ast.Interval):
        return f"env.interval({_expr(node.seconds, tvars, async_mode, locals)})"
    if isinstance(node, ast.Between):
        return (
            f"env.between({_expr(node.start, tvars, async_mode, locals)}, "
            f"{_expr(node.stop, tvars, async_mode, locals)})"
        )
    if isinstance(node, ast.PlusTime):
        return f"env.plus_time({_expr(node.operand, tvars, async_mode, locals)})"
    if isinstance(node, ast.Today):
        return f"env.today({_expr(node.operand, tvars, async_mode, locals)})"
    if isinstance(node, ast.NextTime):
        if isinstance(node.operand, ast.Name) and node.operand.name in _SOLAR_NAMES:
            # ``n/sunset`` re-queries the sun for the target day (tomorrow differs).
            return f"env.next_solar({_dq(node.operand.name)})"
        return f"env.next_time({_expr(node.operand, tvars, async_mode, locals)})"
    if isinstance(node, ast.Table):
        array_parts = []
        hash_parts = []
        for key, value in node.fields:
            if key is None:
                array_parts.append(_expr(value, tvars, async_mode, locals))
            elif isinstance(key, ast.Str):
                hash_parts.append(f"{key.value!r}: {_expr(value, tvars, async_mode, locals)}")
            else:
                raise NotImplementedError("computed table keys not yet supported")
        return f"table([{', '.join(array_parts)}], {{{', '.join(hash_parts)}}})"
    raise NotImplementedError(f"Unknown expression node {type(node).__name__}")


_CASE_FOLD_OPS = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
    "div": lambda a, b: a / b,
    "mod": lambda a, b: a % b,
    "pow": lambda a, b: a ** b,
}


def _fold_const(node: ast.Expr):
    """Fold a constant expression to a Python value.

    Raises ``ValueError`` when *node* is not a compile-time constant — a bare
    name (``now`` / ``sunset`` / ``midnight``), a call, a property read, …
    """
    if isinstance(node, ast.Num):
        return node.value
    if isinstance(node, ast.Str):
        return node.value
    if isinstance(node, ast.Bool):
        return node.value
    if isinstance(node, ast.Nil):
        return None
    if isinstance(node, ast.Unary):
        value = _fold_const(node.operand)
        if node.op == "neg":
            return -value
        if node.op == "not":
            return not value
        raise ValueError(f"unary operator {node.op!r} is not a constant")
    if isinstance(node, ast.Binary):
        if node.op == "concat":
            return str(_fold_const(node.left)) + str(_fold_const(node.right))
        fn = _CASE_FOLD_OPS.get(node.op)
        if fn is None:
            raise ValueError(f"operator {node.op!r} is not a constant")
        return fn(_fold_const(node.left), _fold_const(node.right))
    if isinstance(node, ast.Name):
        raise ValueError(
            f"case label '{node.name}' is not a constant "
            "(names, now/sunset/midnight, and calls are not allowed)"
        )
    raise ValueError("case label must be a compile-time constant")


def _stmt(node: ast.Stmt, indent: int, tvars: frozenset[str] = frozenset(), async_mode: bool = False, locals: frozenset[str] = frozenset(), return_tuple: bool = True) -> list[str]:
    """Return the indented Python lines for one statement."""
    pad = "    " * indent

    if isinstance(node, ast.Return):
        if not node.values:
            return [pad + ("return ()" if return_tuple else "return None")]
        values = [_expr(v, tvars, async_mode, locals) for v in node.values]
        if len(values) == 1:
            if return_tuple:
                return [pad + f"return ({values[0]},)"]
            return [pad + f"return {values[0]}"]
        return [pad + "return (" + ", ".join(values) + ")"]

    if isinstance(node, ast.Break):
        return [pad + "break"]

    if isinstance(node, ast.Assign):
        if isinstance(node.value, ast.Lambda) and isinstance(node.value.body, list):
            lvalue = _assign_lvalue(node.target, tvars, async_mode, locals)
            return _block_lambda(node.value, lvalue, indent, tvars, async_mode, locals)
        return [pad + f"{_assign_lvalue(node.target, tvars, async_mode, locals)} = {_expr(node.value, tvars, async_mode, locals)}"]

    if isinstance(node, ast.Local):
        if node.values is None:
            return [pad + f"{name} = None" for name in node.names]
        if len(node.names) == 1 and len(node.values) == 1 and isinstance(node.values[0], ast.Lambda) and isinstance(node.values[0].body, list):
            return _block_lambda(node.values[0], node.names[0], indent, tvars, async_mode, locals)
        names = ", ".join(node.names)
        values = ", ".join(_expr(v, tvars, async_mode, locals) for v in node.values)
        return [pad + f"{names} = {values}"]

    if isinstance(node, ast.TriggerVar):
        return [pad + f"env.triggerVar({_dq(name)})" for name in node.names]

    if isinstance(node, ast.Compound):
        op_sym = _COMPOUND_OPS.get(node.op)
        if op_sym is None:
            raise NotImplementedError(f"Compound operator {node.op!r} not supported")
        return [pad + f"{_assign_lvalue(node.target, tvars, async_mode, locals)} {op_sym} {_expr(node.value, tvars, async_mode, locals)}"]

    if isinstance(node, ast.If):
        lines = [pad + f"if {_expr(node.cond, tvars, async_mode, locals)}:"]
        lines.extend(_block(node.body, indent + 1, tvars, async_mode, locals, return_tuple))
        for cond, body in node.else_ifs:
            lines.append(pad + f"elif {_expr(cond, tvars, async_mode, locals)}:")
            lines.extend(_block(body, indent + 1, tvars, async_mode, locals, return_tuple))
        if node.else_body is not None:
            lines.append(pad + "else:")
            lines.extend(_block(node.else_body, indent + 1, tvars, async_mode, locals, return_tuple))
        return lines

    if isinstance(node, ast.ForNumeric):
        stop = f"({_expr(node.stop, tvars, async_mode, locals)} + 1)"
        if node.step is None:
            header = f"for {node.name} in range({_expr(node.start, tvars, async_mode, locals)}, {stop}):"
        else:
            header = (
                f"for {node.name} in range({_expr(node.start, tvars, async_mode, locals)}, {stop}, "
                f"{_expr(node.step, tvars, async_mode, locals)}):"
            )
        lines = [pad + header]
        lines.extend(_block(node.body, indent + 1, tvars, async_mode, locals, return_tuple))
        return lines

    if isinstance(node, ast.ForIn):
        names = ", ".join(node.names)
        lines = [pad + f"for {names} in {_expr(node.iter, tvars, async_mode, locals)}:"]
        lines.extend(_block(node.body, indent + 1, tvars, async_mode, locals, return_tuple))
        return lines

    if isinstance(node, ast.While):
        lines = [pad + f"while {_expr(node.cond, tvars, async_mode, locals)}:"]
        lines.extend(_block(node.body, indent + 1, tvars, async_mode, locals, return_tuple))
        return lines

    if isinstance(node, ast.Repeat):
        lines = [pad + "while True:"]
        lines.extend(_block(node.body, indent + 1, tvars, async_mode, locals, return_tuple))
        lines.append(pad + f"    if {_expr(node.cond, tvars, async_mode, locals)}:")
        lines.append(pad + "        break")
        return lines

    if isinstance(node, ast.Block):
        return _block(node.body, indent, tvars, async_mode, locals, return_tuple)

    if isinstance(node, ast.Case):
        subject = _expr(node.subject, tvars, async_mode, locals)
        lines = [pad + f"match {subject}:"]
        seen: set = set()
        for label, body in node.clauses:
            if isinstance(label, ast.Name) and label.name == "_":
                pattern = "_"
            else:
                try:
                    value = _fold_const(label)
                except ValueError:
                    raise
                except ArithmeticError as exc:
                    raise ValueError(f"invalid case label: {exc}") from exc
                if value in seen:
                    raise ValueError(f"duplicate case label {value!r}")
                seen.add(value)
                pattern = repr(value)
            lines.append(pad + f"    case {pattern}:")
            lines.extend(_block(body, indent + 2, tvars, async_mode, locals, return_tuple))
        return lines

    if isinstance(node, ast.SetProp):
        await_kw = "await " if async_mode else ""
        return [
            pad
            + f"{await_kw}env.set_prop({_prop_obj(node.obj, tvars, async_mode, locals)}, {_dq(node.name)}, "
            + f"{_expr(node.value, tvars, async_mode, locals)})"
        ]

    if isinstance(node, ast.SetVar):
        return [
            pad
            + f"env.set_var({_dq(node.name)}, {_expr(node.value, tvars, async_mode, locals)})"
        ]

    if isinstance(node, ast.ExprStmt):
        if isinstance(node.expr, ast.Property):
            await_kw = "await " if async_mode else ""
            return [
                pad
                + f"{await_kw}env.act({_prop_obj(node.expr.obj, tvars, async_mode, locals)}, {_dq(node.expr.name)})"
            ]
        if (
            async_mode
            and isinstance(node.expr, ast.Call)
            and isinstance(node.expr.func, ast.Name)
            and node.expr.func.name == "wait"
            and len(node.expr.args) == 1
        ):
            return [pad + f"await env.sleep({_expr(node.expr.args[0], tvars, async_mode, locals)})"]
        if (
            async_mode
            and isinstance(node.expr, ast.Call)
            and isinstance(node.expr.func, ast.Name)
            and node.expr.func.name == "service"
        ):
            args = ", ".join(_expr(a, tvars, async_mode, locals) for a in node.expr.args)
            return [pad + f"await env.service({args})"]
        return [pad + _expr(node.expr, tvars, async_mode, locals)]

    raise NotImplementedError(f"Unknown statement node {type(node).__name__}")


def _block(stmts: list[ast.Stmt], indent: int, tvars: frozenset[str] = frozenset(), async_mode: bool = False, locals: frozenset[str] = frozenset(), return_tuple: bool = True) -> list[str]:
    """Return the indented Python lines for a list of statements."""
    lines: list[str] = []
    for stmt in stmts:
        lines.extend(_stmt(stmt, indent, tvars, async_mode, locals, return_tuple))
    return lines


_ASYNC_ACTIONS = frozenset({"wait", "service"})


def _stmts_are_async(stmts: list[ast.Stmt]) -> bool:
    """True when *stmts* contain an async operation (wait/service/action/write)."""
    for stmt in stmts:
        if isinstance(stmt, ast.SetProp):
            return True
        if isinstance(stmt, ast.ExprStmt):
            if isinstance(stmt.expr, ast.Property):
                return True
            if (
                isinstance(stmt.expr, ast.Call)
                and isinstance(stmt.expr.func, ast.Name)
                and stmt.expr.func.name in _ASYNC_ACTIONS
            ):
                return True
        if isinstance(stmt, ast.If):
            if _stmts_are_async(stmt.body):
                return True
            if any(_stmts_are_async(b) for _, b in stmt.else_ifs):
                return True
            if stmt.else_body is not None and _stmts_are_async(stmt.else_body):
                return True
        elif isinstance(stmt, (ast.ForNumeric, ast.ForIn, ast.While, ast.Repeat, ast.Block)):
            if _stmts_are_async(stmt.body):
                return True
        elif isinstance(stmt, ast.Case):
            if any(_stmts_are_async(body) for _, body in stmt.clauses):
                return True
    return False


def _block_lambda(lam: ast.Lambda, lvalue: str, indent: int, tvars: frozenset[str], async_mode: bool, locals: frozenset[str]) -> list[str]:
    """Emit a named ``def`` for a block-body lambda, assigned to ``lvalue``.

    Python can't express a statement body in a ``lambda``, so block-body
    functions become a hoisted ``def`` plus an assignment. The body returns
    scalars (``return_tuple=False``) so callers get the value, not a 1-tuple.
    A body containing async operations becomes an ``async def``.
    """
    pad = "    " * indent
    fn = f"_fn_{id(lam)}"
    params = ", ".join(lam.params)
    body_locals = _collect_locals(lam.body) | frozenset(lam.params)
    is_async = _stmts_are_async(lam.body)
    prefix = "async " if is_async else ""
    lines = [pad + f"{prefix}def {fn}({params}):"]
    lines.extend(
        _block(lam.body, indent + 1, tvars, is_async, locals | body_locals, return_tuple=False)
    )
    lines.append(pad + f"{lvalue} = {fn}")
    return lines


def _collect_locals(stmts: list[ast.Stmt]) -> frozenset[str]:
    """Collect ``local`` and loop-variable names declared in *stmts*."""
    names: set[str] = set()
    stack = list(stmts)
    while stack:
        stmt = stack.pop()
        if isinstance(stmt, ast.Local):
            names.update(stmt.names)
        elif isinstance(stmt, ast.ForNumeric):
            names.add(stmt.name)
            stack.extend(stmt.body)
        elif isinstance(stmt, ast.ForIn):
            names.update(stmt.names)
            stack.extend(stmt.body)
        elif isinstance(stmt, ast.If):
            stack.extend(stmt.body)
            for _, body in stmt.else_ifs:
                stack.extend(body)
            if stmt.else_body is not None:
                stack.extend(stmt.else_body)
        elif isinstance(stmt, ast.While):
            stack.extend(stmt.body)
        elif isinstance(stmt, ast.Repeat):
            stack.extend(stmt.body)
        elif isinstance(stmt, ast.Block):
            stack.extend(stmt.body)
        elif isinstance(stmt, ast.Case):
            for _, body in stmt.clauses:
                stack.extend(body)
    return frozenset(names)


# Names that would collide with the generated function's parameters.
_RESERVED_LOCALS = frozenset({"env", "event"})


class _Scoper:
    """Rename ``local`` / loop / lambda names to unique Python identifiers.

    EventScript ``local`` is block-scoped (like Lua), but a Python function has
    one flat local namespace. We give each declaration a fresh name so a nested
    block's ``local a`` shadows — rather than overwrites — an outer ``local a``.
    """

    def __init__(self) -> None:
        self._scope: list[dict[str, str]] = [{}]
        self._counters: dict[str, int] = {}

    def _fresh(self, base: str) -> str:
        n = self._counters.get(base, 0)
        self._counters[base] = n + 1
        if n == 0 and base not in _RESERVED_LOCALS:
            return base
        return f"{base}_{n}"

    def _declare(self, name: str) -> str:
        py = self._fresh(name)
        self._scope[-1][name] = py
        return py

    def _resolve(self, name: str) -> str | None:
        for frame in reversed(self._scope):
            if name in frame:
                return frame[name]
        return None

    def _push(self) -> None:
        self._scope.append({})

    def _pop(self) -> None:
        self._scope.pop()

    def stmts(self, body: list[ast.Stmt]) -> list[ast.Stmt]:
        return [self.stmt(s) for s in body]

    def stmt(self, node: ast.Stmt) -> ast.Stmt:
        if isinstance(node, ast.Local):
            names = [self._declare(n) for n in node.names]
            values = [self.expr(v) for v in node.values] if node.values is not None else None
            return ast.Local(names, values)
        if isinstance(node, ast.Return):
            return ast.Return([self.expr(v) for v in node.values])
        if isinstance(node, ast.Assign):
            return ast.Assign(self.expr(node.target), self.expr(node.value))
        if isinstance(node, ast.Compound):
            return ast.Compound(self.expr(node.target), node.op, self.expr(node.value))  # type: ignore[arg-type]
        if isinstance(node, ast.If):
            cond = self.expr(node.cond)
            self._push(); body = self.stmts(node.body); self._pop()
            else_ifs = []
            for c, b in node.else_ifs:
                ec = self.expr(c)
                self._push(); eb = self.stmts(b); self._pop()
                else_ifs.append((ec, eb))
            else_body = None
            if node.else_body is not None:
                self._push(); else_body = self.stmts(node.else_body); self._pop()
            return ast.If(cond, body, else_ifs, else_body)
        if isinstance(node, ast.ForNumeric):
            start = self.expr(node.start); stop = self.expr(node.stop)
            step = self.expr(node.step) if node.step is not None else None
            self._push(); name = self._declare(node.name); body = self.stmts(node.body); self._pop()
            return ast.ForNumeric(name, start, stop, step, body)
        if isinstance(node, ast.ForIn):
            it = self.expr(node.iter)
            self._push(); names = [self._declare(n) for n in node.names]; body = self.stmts(node.body); self._pop()
            return ast.ForIn(names, it, body)
        if isinstance(node, ast.While):
            cond = self.expr(node.cond)
            self._push(); body = self.stmts(node.body); self._pop()
            return ast.While(cond, body)
        if isinstance(node, ast.Repeat):
            self._push(); body = self.stmts(node.body); cond = self.expr(node.cond); self._pop()
            return ast.Repeat(body, cond)
        if isinstance(node, ast.Block):
            self._push(); body = self.stmts(node.body); self._pop()
            return ast.Block(body)
        if isinstance(node, ast.Case):
            subject = self.expr(node.subject)
            clauses = []
            for label, body in node.clauses:
                lbl = self.expr(label)
                self._push(); nb = self.stmts(body); self._pop()
                clauses.append((lbl, nb))
            return ast.Case(subject, clauses)
        if isinstance(node, ast.ExprStmt):
            return ast.ExprStmt(self.expr(node.expr))
        if isinstance(node, ast.SetProp):
            return ast.SetProp(self.expr(node.obj), node.name, self.expr(node.value))
        if isinstance(node, ast.SetVar):
            return ast.SetVar(node.name, node.scope, self.expr(node.value))
        return node  # TriggerVar and anything else: no local to rename

    def expr(self, node: ast.Expr) -> ast.Expr:
        if isinstance(node, ast.Name):
            py = self._resolve(node.name)
            return ast.Name(py) if py is not None else node
        if isinstance(node, ast.Unary):
            return ast.Unary(node.op, self.expr(node.operand))
        if isinstance(node, ast.Binary):
            return ast.Binary(node.op, self.expr(node.left), self.expr(node.right))
        if isinstance(node, ast.Call):
            return ast.Call(self.expr(node.func), [self.expr(a) for a in node.args])
        if isinstance(node, ast.Index):
            return ast.Index(self.expr(node.obj), self.expr(node.index))
        if isinstance(node, ast.Attr):
            return ast.Attr(self.expr(node.obj), node.name)
        if isinstance(node, ast.Table):
            return ast.Table(
                [(self.expr(k) if k is not None else None, self.expr(v)) for k, v in node.fields]
            )
        if isinstance(node, ast.Event):
            return ast.Event(node.name, [(k, self.expr(v)) for k, v in node.fields])
        if isinstance(node, ast.Property):
            return ast.Property(self.expr(node.obj), node.name)
        if isinstance(node, ast.Daily):
            return ast.Daily([self.expr(t) for t in node.times])
        if isinstance(node, ast.Interval):
            return ast.Interval(self.expr(node.seconds))
        if isinstance(node, ast.Between):
            return ast.Between(self.expr(node.start), self.expr(node.stop))
        if isinstance(node, ast.PlusTime):
            return ast.PlusTime(self.expr(node.operand))
        if isinstance(node, ast.Today):
            return ast.Today(self.expr(node.operand))
        if isinstance(node, ast.NextTime):
            return ast.NextTime(self.expr(node.operand))
        if isinstance(node, ast.Lambda):
            self._push()
            params = [self._declare(p) for p in node.params]
            body = self.stmts(node.body) if isinstance(node.body, list) else self.expr(node.body)
            self._pop()
            return ast.Lambda(params, body)
        return node  # Num, Str, Bool, Nil, GlobalVar — no Name children


def _rename_locals(stmts: list[ast.Stmt]) -> list[ast.Stmt]:
    """Return *stmts* with ``local``/loop/lambda names renamed to unique ids."""
    return _Scoper().stmts(stmts)


def _event_binding_names(event: ast.Event) -> frozenset[str]:
    """Collect the ``$var`` names an event head binds (Python locals)."""
    names: set[str] = set()
    for key, value in event.fields:
        names.add(_binding_name(key, value))
        if isinstance(value, ast.Table):
            names.update(_table_bindings(value))
    return frozenset(names)


def generate(stmts: list[ast.Stmt]) -> str:
    """Return Python source implementing ``stmts`` as ``_script(env)``."""
    stmts = _rename_locals(stmts)
    locals = _collect_locals(stmts)
    lines = ["def _script(env):"]
    lines.extend(_block(stmts, 1, locals=locals))
    return "\n".join(lines) + "\n"


def generate_async(stmts: list[ast.Stmt]) -> str:
    """Return Python source implementing ``stmts`` as ``async def _script(env)``.

    Async actions (``:prop`` verbs, ``service``, ``wait``, property writes) are
    awaited, so a bare action statement at the top level actually runs.
    """
    stmts = _rename_locals(stmts)
    locals = _collect_locals(stmts)
    lines = ["async def _script(env):"]
    lines.extend(_block(stmts, 1, async_mode=True, locals=locals))
    return "\n".join(lines) + "\n"


def _iter_exprs(node: ast.Expr):
    """Yield every expression subtree in *node*, in evaluation order."""
    if isinstance(node, ast.Unary):
        yield from _iter_exprs(node.operand)
    elif isinstance(node, ast.Binary):
        yield from _iter_exprs(node.left)
        yield from _iter_exprs(node.right)
    elif isinstance(node, ast.Call):
        yield from _iter_exprs(node.func)
        for arg in node.args:
            yield from _iter_exprs(arg)
    elif isinstance(node, ast.Index):
        yield from _iter_exprs(node.obj)
        yield from _iter_exprs(node.index)
    elif isinstance(node, ast.Attr):
        yield from _iter_exprs(node.obj)
    elif isinstance(node, ast.Table):
        for key, value in node.fields:
            if key is not None:
                yield from _iter_exprs(key)
            yield from _iter_exprs(value)
    else:
        yield node


def _event_atoms(cond: ast.Expr) -> list[ast.Event]:
    """Return the Event atoms in *cond*, in evaluation order."""
    return [e for e in _iter_exprs(cond) if isinstance(e, ast.Event)]


def _binding_name(key: str, value: ast.Expr) -> str:
    """Return the local binding name for one event field.

    A ``$name`` pattern binds the identifier after ``$``; any other value binds
    the field key itself.
    """
    if isinstance(value, ast.Str) and value.value.startswith("$"):
        rest = value.value[1:]
        for i, ch in enumerate(rest):
            if ch in "<>=~":
                return rest[:i]
        return rest
    return key


def _event_bindings(event: ast.Event, tvars: frozenset[str], indent: int, locals: frozenset[str] = frozenset()) -> list[str]:
    """Emit the ``env.match_event`` prologue for one event atom."""
    pad = "    " * indent
    inner = "    " * (indent + 1)
    patterns = ", ".join(
        f"({_dq(key)}, {_expr(value, tvars, True, locals)})" for key, value in event.fields
    )
    lines = [pad + f"_bind = env.match_event(event, {_dq(event.name)}, [{patterns}])"]
    lines.append(pad + "if _bind is None:")
    lines.append(inner + "return None")
    for key, value in event.fields:
        name = _binding_name(key, value)
        lines.append(pad + f"{name} = _bind[{_dq(name)}]")
        if isinstance(value, ast.Table):
            for nested in _table_bindings(value):
                lines.append(pad + f"{nested} = _bind[{_dq(nested)}]")
    return lines


def _table_bindings(table: ast.Table) -> list[str]:
    """Collect nested ``$var`` binding names inside a table pattern."""
    names: list[str] = []
    for _, value in table.fields:
        if isinstance(value, ast.Str) and value.value.startswith("$"):
            names.append(_binding_name("", value))
        elif isinstance(value, ast.Table):
            names.extend(_table_bindings(value))
    return names


def _strip_outer_parens(src: str) -> str:
    """Drop one enclosing pair of parens when they wrap the whole expression."""
    if len(src) < 2 or src[0] != "(" or src[-1] != ")":
        return src
    depth = 0
    for i, ch in enumerate(src):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth == 0:
            return src[1:-1] if i == len(src) - 1 else src
    return src


def generate_rule(rule: ast.Rule, trigger_vars: frozenset[str]) -> str:
    """Return Python source implementing ``rule`` as ``async def _rule(env, event)``."""
    tvars = frozenset(trigger_vars)
    action = _rename_locals(rule.action)
    locals = _collect_locals(action) | {"event"}
    for event in _event_atoms(rule.cond):
        locals = locals | _event_binding_names(event)

    lines = ["async def _rule(env, event):"]
    for event in _event_atoms(rule.cond):
        lines.extend(_event_bindings(event, tvars, 1, locals))

    cond = _strip_outer_parens(_expr(rule.cond, tvars, True, locals))
    if cond == "True":
        lines.append("    env._log_fire(event)")
        lines.extend(_block(action, 1, tvars, True, locals))
    else:
        lines.append(f"    if {cond}:")
        lines.append("        env._log_fire(event)")
        lines.extend(_block(action, 2, tvars, True, locals))

    lines.append("    return None")
    return "\n".join(lines) + "\n"


def generate_python_action_rule(
    cond: ast.Expr, trigger_vars: frozenset[str], action_name: str = "_action"
) -> str:
    """Generate ``async def _rule(env, event)`` whose action calls a Python
    function ``_action(env, event)`` (the ``@er.when`` decorator form)."""
    tvars = frozenset(trigger_vars)
    locals = frozenset({"event"})
    for event in _event_atoms(cond):
        locals = locals | _event_binding_names(event)

    lines = ["async def _rule(env, event):"]
    for event in _event_atoms(cond):
        lines.extend(_event_bindings(event, tvars, 1, locals))

    cond_src = _strip_outer_parens(_expr(cond, tvars, True, locals))
    action = f"return (await {action_name}(env, event),)"
    if cond_src == "True":
        lines.append("    " + action)
    else:
        lines.append(f"    if {cond_src}:")
        lines.append("        " + action)

    lines.append("    return None")
    return "\n".join(lines) + "\n"
