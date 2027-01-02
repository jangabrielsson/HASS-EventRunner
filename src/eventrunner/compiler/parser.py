"""EventScript parser.

Turns a source string into a list of :mod:`eventrunner.compiler.ast` statement
nodes.  The tokenizer already folds time/duration literals to seconds and drops
whitespace and comments, so this module only has to worry about the statement
and expression grammar.
"""

from __future__ import annotations

from typing import Optional

from eventrunner.compiler import ast
from eventrunner.compiler.source import format_source_error
from eventrunner.compiler.tokenizer import Token, TokenStream, tokenize

__all__ = ["ParseError", "parse", "parse_rule"]


class ParseError(Exception):
    """Raised when the parser encounters syntax it does not understand."""

    def __init__(self, message: str, pos: int, source: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.pos = pos
        self.source = source

    def __str__(self) -> str:
        if self.source is not None:
            return format_source_error(self.source, self.pos, self.message)
        return self.message


# token type -> friendly name for error messages
_TOKEN_TEXT = {
    "lbra": "{",
    "rbra": "}",
    "lpar": "(",
    "rpar": ")",
    "lsqb": "[",
    "rsqb": "]",
    "assign": "=",
    "rule": "=>",
    "colon": ":",
    "dot": ".",
    "comma": ",",
    "semicolon": ";",
    "then": "then",
    "end": "end",
    "identifier": "identifier",
}


def _token_text(type_: str) -> str:
    return _TOKEN_TEXT.get(type_, type_)


# token value (op) -> ast.Binary.op
_BINARY_OPS = {
    "equal": "eq",
    "not_equal": "ne",
    "less_than": "lt",
    "less_equal": "le",
    "greater_than": "gt",
    "greater_equal": "ge",
    "plus": "add",
    "minus": "sub",
    "multiply": "mul",
    "divide": "div",
    "modulo": "mod",
    "power": "pow",
    "nilco": "nilco",
    "and": "and",
    "or": "or",
}

_REL_OPS = {"equal", "not_equal", "less_than", "less_equal", "greater_than", "greater_equal"}

_INCVAR_OPS = {
    "plus": "add",
    "minus": "sub",
    "multiply": "mul",
    "divide": "div",
    "modulo": "mod",
}

_EXPR_START_TYPES = {"number", "string", "true", "false", "nil", "identifier", "event", "lpar", "daily", "interv", "lbra", "gv", "qv", "pv", "today", "nexttime", "plustime"}

# Leading tokens for syntax that belongs to a later slice of the compiler.
_UNSUPPORTED_LEADING = {
    "when": "rules (when ... then) are not yet supported",
    "loop": "loop statements are not yet supported",
    "in": "in expressions are not yet supported",
    "since": "since rules are not yet supported",
    "debounce": "debounce rules are not yet supported",
    "cooldown": "cooldown rules are not yet supported",
    "every": "every rules are not yet supported",
    "first_in": "first_in rules are not yet supported",
    "event": "event references are not yet supported",
    "lbra": "table literals are not yet supported",
    "lsqb": "indexing is not yet supported",
    "dot": "dot access is not yet supported",
    "colon": "method calls are not yet supported",
    "match": "match operators are not yet supported",
    "rule": "rules are not yet supported",
}


def _is_expr_start(tok: Optional[Token]) -> bool:
    """Return True when *tok* can begin an expression."""
    if tok is None:
        return False
    if tok.type in _EXPR_START_TYPES:
        return True
    if tok.type == "op" and tok.value in {"minus", "not"}:
        return True
    return False


class _Parser:
    """Recursive-descent parser over a :class:`TokenStream`."""

    def __init__(self, stream: TokenStream, source: str | None = None) -> None:
        self.stream = stream
        self.source = source

    # ------------------------------------------------------------------ utils

    def _err(self, message: str, tok: Optional[Token]) -> None:
        if tok is not None:
            pos = tok.pos
        elif self.stream.last is not None:
            pos = self.stream.last.pos + len(self.stream.last.text)
        else:
            pos = -1
        raise ParseError(message, pos, self.source)

    def _expect_type(self, type_: str) -> Token:
        tok = self.stream.peek()
        if tok is not None and tok.type == type_:
            return self.stream.next()  # type: ignore[return-value]
        if tok is None:
            self._err(f"Expected {_token_text(type_)!r}, got end of input", None)
        self._err(f"Expected {_token_text(type_)!r}, got {_token_text(tok.type)} ({tok.text!r})", tok)

    def _expect_name(self) -> str:
        tok = self.stream.peek()
        if tok is not None and tok.type == "identifier":
            self.stream.next()
            return tok.value
        if tok is None:
            self._err("Expected identifier, got end of input", None)
        self._err(f"Expected identifier, got {_token_text(tok.type)} ({tok.text!r})", tok)

    # ------------------------------------------------------------ expressions

    def parse_or(self) -> ast.Expr:
        expr = self.parse_and()
        while True:
            tok = self.stream.peek()
            if tok is not None and tok.type == "op" and tok.value == "or":
                self.stream.next()
                right = self.parse_and()
                expr = ast.Binary("or", expr, right)
            else:
                return expr

    def parse_and(self) -> ast.Expr:
        expr = self.parse_nilco()
        while True:
            tok = self.stream.peek()
            if tok is not None and tok.type == "op" and tok.value == "and":
                self.stream.next()
                right = self.parse_nilco()
                expr = ast.Binary("and", expr, right)
            else:
                return expr

    def parse_nilco(self) -> ast.Expr:
        expr = self.parse_rel()
        while True:
            tok = self.stream.peek()
            if tok is not None and tok.type == "op" and tok.value == "nilco":
                self.stream.next()
                right = self.parse_rel()
                expr = ast.Binary("nilco", expr, right)
            else:
                return expr

    def parse_rel(self) -> ast.Expr:
        expr = self.parse_conc()
        while True:
            tok = self.stream.peek()
            if tok is not None and tok.type == "op" and tok.value in _REL_OPS:
                self.stream.next()
                right = self.parse_conc()
                expr = ast.Binary(_BINARY_OPS[tok.value], expr, right)
            elif tok is not None and tok.type == "betw":
                self.stream.next()
                right = self.parse_conc()
                expr = ast.Between(expr, right)
            else:
                return expr

    def parse_conc(self) -> ast.Expr:
        expr = self.parse_add()
        while True:
            tok = self.stream.peek()
            if tok is not None and tok.type == "conc":
                self.stream.next()
                right = self.parse_add()
                expr = ast.Binary("concat", expr, right)
            else:
                return expr

    def parse_add(self) -> ast.Expr:
        expr = self.parse_mul()
        while True:
            tok = self.stream.peek()
            if tok is not None and tok.type == "op" and tok.value in {"plus", "minus"}:
                self.stream.next()
                right = self.parse_mul()
                expr = ast.Binary(_BINARY_OPS[tok.value], expr, right)
            else:
                return expr

    def parse_mul(self) -> ast.Expr:
        expr = self.parse_unary()
        while True:
            tok = self.stream.peek()
            if (
                tok is not None
                and tok.type == "op"
                and tok.value in {"multiply", "divide", "modulo"}
            ):
                self.stream.next()
                right = self.parse_unary()
                expr = ast.Binary(_BINARY_OPS[tok.value], expr, right)
            else:
                return expr

    def parse_unary(self) -> ast.Expr:
        tok = self.stream.peek()
        if tok is not None and tok.type == "op" and tok.value == "minus":
            self.stream.next()
            return ast.Unary("neg", self.parse_unary())
        if tok is not None and tok.type == "op" and tok.value == "not":
            self.stream.next()
            return ast.Unary("not", self.parse_unary())
        if tok is not None and tok.type == "today":
            self.stream.next()
            return ast.Today(self.parse_unary())
        if tok is not None and tok.type == "nexttime":
            self.stream.next()
            return ast.NextTime(self.parse_unary())
        if tok is not None and tok.type == "plustime":
            self.stream.next()
            return ast.PlusTime(self.parse_unary())
        return self.parse_pow()

    def parse_pow(self) -> ast.Expr:
        expr = self.parse_primary()
        tok = self.stream.peek()
        if tok is not None and tok.type == "op" and tok.value == "power":
            self.stream.next()
            right = self.parse_unary()
            return ast.Binary("pow", expr, right)
        return expr

    def parse_primary(self) -> ast.Expr:
        tok = self.stream.peek()
        if tok is None:
            self._err("Expected expression, got end of input", None)

        t = tok.type  # type: ignore[union-attr]
        if t == "number":
            self.stream.next()
            return ast.Num(tok.value)  # type: ignore[union-attr]
        if t == "string":
            self.stream.next()
            return self.parse_postfix(ast.Str(tok.value))  # type: ignore[union-attr]
        if t == "true":
            self.stream.next()
            return ast.Bool(True)
        if t == "false":
            self.stream.next()
            return ast.Bool(False)
        if t == "nil":
            self.stream.next()
            return ast.Nil()
        if t == "identifier":
            return self.parse_name_or_call()
        if t == "event":
            self.stream.next()
            fields: list[tuple[str, ast.Expr]] = []
            if self.stream.peek() is not None and self.stream.peek().type == "lbra":
                self.stream.next()
                fields = self.parse_event_fields()
            return ast.Event(tok.value, fields)  # type: ignore[union-attr]
        if t == "lpar":
            self.stream.next()
            params = self._try_lambda_params()
            if params is not None:
                body = self.parse_or()
                return ast.Lambda(params, body)
            expr = self.parse_or()
            self._expect_type("rpar")
            return self.parse_postfix(expr)
        if t == "daily":
            self.stream.next()
            if self.stream.peek() is not None and self.stream.peek().type == "lbra":
                self.stream.next()
                times = self.parse_daily_times()
                self._expect_type("rbra")
                return ast.Daily(times)
            # additive level so ``@sunset & guard`` keeps the ``&`` outside the
            # trigger (``(@sunset) & guard``), while ``@sunset+00:10`` still binds.
            return ast.Daily([self.parse_add()])
        if t == "interv":
            self.stream.next()
            if (
                self.stream.peek() is not None
                and self.stream.peek().type == "op"
                and self.stream.peek().value == "minus"
            ):
                self.stream.next()
            return ast.Interval(self.parse_add())
        if t == "function":
            _, lam = self.parse_function()
            return lam
        if t == "gv":
            self.stream.next()
            return ast.GlobalVar(self._expect_name(), "$")
        if t in ("qv", "pv"):
            self._err(
                "$$var is not supported; use $var for the persistent file store",
                self.stream.peek(),
            )
        if t == "lbra":
            self.stream.next()  # '{'
            table = ast.Table(self.parse_table_fields())
            return self.parse_postfix(table)

        if t in _UNSUPPORTED_LEADING:
            self._err(_UNSUPPORTED_LEADING[t], tok)  # type: ignore[arg-type]
        self._err(f"Unexpected token {t} ({tok.text!r})", tok)  # type: ignore[union-attr]

    def parse_name_or_call(self) -> ast.Expr:
        tok = self.stream.next()
        name = ast.Name(tok.value)  # type: ignore[union-attr]
        return self.parse_postfix(name)

    def parse_postfix(self, base: ast.Expr) -> ast.Expr:
        """Apply trailing ``.name`` / ``[expr]`` / ``(args)`` / ``:prop`` / ``-> body``.

        ``dot`` builds :class:`~eventrunner.compiler.ast.Attr`, ``lsqb`` builds
        :class:`~eventrunner.compiler.ast.Index`, ``lpar`` builds
        :class:`~eventrunner.compiler.ast.Call`, ``colon`` builds
        :class:`~eventrunner.compiler.ast.Property`, and ``lambda_arrow`` builds
        :class:`~eventrunner.compiler.ast.Lambda` (single-parameter form).
        """
        while True:
            tok = self.stream.peek()
            if tok is None:
                return base
            if tok.type == "dot":
                self.stream.next()
                base = ast.Attr(base, self._expect_name())
            elif tok.type == "lsqb":
                self.stream.next()
                index = self.parse_or()
                self._expect_type("rsqb")
                base = ast.Index(base, index)
            elif tok.type == "lpar":
                self.stream.next()
                args = self.parse_call_args()
                self._expect_type("rpar")
                base = ast.Call(base, args)
            elif tok.type == "colon":
                self.stream.next()
                base = ast.Property(base, self._expect_name())
            elif tok.type == "lambda_arrow":
                self.stream.next()
                if not isinstance(base, ast.Name):
                    self._err("lambda parameter must be a name", tok)
                body = self.parse_or()
                return ast.Lambda([base.name], body)
            else:
                return base

    def _try_lambda_params(self) -> list[str] | None:
        """Parse ``name (, name)* ) ->``; return the names, or ``None``.

        On failure the cursor is restored, so the caller can fall back to a
        parenthesized expression.
        """
        saved = self.stream.save()
        tok = self.stream.peek()
        if tok is None or tok.type != "identifier":
            self.stream.restore(saved)
            return None
        names = [tok.value]
        self.stream.next()
        while self.stream.peek() is not None and self.stream.peek().type == "comma":
            self.stream.next()
            names.append(self._expect_name())
        if self.stream.peek() is not None and self.stream.peek().type == "rpar":
            self.stream.next()
            if self.stream.peek() is not None and self.stream.peek().type == "lambda_arrow":
                self.stream.next()
                return names
        self.stream.restore(saved)
        return None

    def parse_event_fields(self) -> list[tuple[str, ast.Expr]]:
        """Parse the ``{key=value, ...}`` part of an event atom.

        The opening ``{`` has already been consumed by the caller.  An empty
        brace pair and an optional trailing comma are both accepted.
        """
        fields: list[tuple[str, ast.Expr]] = []
        if self.stream.peek() is not None and self.stream.peek().type != "rbra":
            fields.append(self.parse_event_field())
            while self.stream.peek() is not None and self.stream.peek().type == "comma":
                self.stream.next()
                if self.stream.peek() is not None and self.stream.peek().type == "rbra":
                    break
                fields.append(self.parse_event_field())
        self._expect_type("rbra")
        return fields

    def parse_event_field(self) -> tuple[str, ast.Expr]:
        key = self._expect_name()
        self._expect_type("assign")
        value = self.parse_or()
        return key, value

    def parse_table_fields(self) -> list[tuple[Optional[ast.Expr], ast.Expr]]:
        """Parse the ``{...}`` body of a table literal.

        The opening ``{`` has already been consumed by the caller.  Entries are
        separated by ``,`` or ``;``; an empty pair and an optional trailing
        separator are both accepted.
        """
        fields: list[tuple[Optional[ast.Expr], ast.Expr]] = []
        if self.stream.peek() is not None and self.stream.peek().type == "rbra":
            self._expect_type("rbra")
            return fields
        while True:
            fields.append(self.parse_table_field())
            sep = self.stream.peek()
            if sep is not None and sep.type in {"comma", "semicolon"}:
                self.stream.next()
                if self.stream.peek() is not None and self.stream.peek().type == "rbra":
                    break
                continue
            break
        self._expect_type("rbra")
        return fields

    def parse_table_field(self) -> tuple[Optional[ast.Expr], ast.Expr]:
        """Parse a single table literal entry.

        Supports ``expr`` (array entry), ``name = expr`` (string-keyed entry),
        and ``[expr] = expr`` (computed-key entry).
        """
        tok = self.stream.peek()
        if tok is not None and tok.type == "lsqb":
            self.stream.next()
            key: Optional[ast.Expr] = self.parse_or()
            self._expect_type("rsqb")
            self._expect_type("assign")
            value = self.parse_or()
            return key, value
        if (
            tok is not None
            and tok.type == "identifier"
            and self.stream.peek(2) is not None
            and self.stream.peek(2).type == "assign"
        ):
            name = self._expect_name()
            self._expect_type("assign")
            value = self.parse_or()
            return ast.Str(name), value
        value = self.parse_or()
        return None, value

    def parse_daily_times(self) -> list[ast.Expr]:
        """Parse the comma-separated time list inside ``@{...}``.

        The opening ``{`` has already been consumed by the caller.  An empty
        brace pair and an optional trailing comma are both accepted.
        """
        times: list[ast.Expr] = []
        if self.stream.peek() is not None and self.stream.peek().type != "rbra":
            times.append(self.parse_or())
            while self.stream.peek() is not None and self.stream.peek().type == "comma":
                self.stream.next()
                if self.stream.peek() is not None and self.stream.peek().type == "rbra":
                    break
                times.append(self.parse_or())
        return times

    def parse_call_args(self) -> list[ast.Expr]:
        args: list[ast.Expr] = []
        if self.stream.peek() is not None and self.stream.peek().type == "rpar":
            return args
        args.append(self.parse_or())
        while self.stream.peek() is not None and self.stream.peek().type == "comma":
            self.stream.next()
            args.append(self.parse_or())
        return args

    def parse_expr_list(self) -> list[ast.Expr]:
        exprs = [self.parse_or()]
        while self.stream.peek() is not None and self.stream.peek().type == "comma":
            self.stream.next()
            exprs.append(self.parse_or())
        return exprs

    # ------------------------------------------------------------------- rules

    def parse_rule(self) -> ast.Rule:
        single = False
        tok = self.stream.peek()
        if tok is not None and tok.type == "single":
            self.stream.next()
            single = True
            tok = self.stream.peek()
        if tok is not None and tok.type == "identifier" and tok.value == "when":
            self.stream.next()
            cond = self.parse_or()
            self._expect_type("then")
        else:
            cond = self.parse_or()
            self._expect_type("rule")
        action = self.parse_block(set())
        return ast.Rule(cond, action, single=single)

    # -------------------------------------------------------------- statements

    def parse_program(self) -> list[ast.Stmt]:
        stmts: list[ast.Stmt] = []
        while self.stream.peek() is not None:
            stmts.append(self.parse_stat())
            if self.stream.peek() is not None and self.stream.peek().type == "semicolon":
                self.stream.next()
        return stmts

    def parse_block(self, terminators: set[str]) -> list[ast.Stmt]:
        stmts: list[ast.Stmt] = []
        while True:
            tok = self.stream.peek()
            if tok is None or tok.type in terminators:
                return stmts
            stmts.append(self.parse_stat())
            if self.stream.peek() is not None and self.stream.peek().type == "semicolon":
                self.stream.next()

    def parse_stat(self) -> ast.Stmt:
        tok = self.stream.peek()
        if tok is None:
            self._err("Unexpected end of input", None)

        t = tok.type  # type: ignore[union-attr]
        if t == "return":
            return self.parse_return()
        if t == "break":
            return self.parse_break()
        if t == "local":
            return self.parse_local()
        if t == "triggervar":
            return self.parse_trigger_var()
        if t == "if":
            return self.parse_if()
        if t == "for":
            return self.parse_for()
        if t in ("gv", "qv", "pv"):
            return self.parse_var_set()
        if t == "while":
            return self.parse_while()
        if t == "repeat":
            return self.parse_repeat()
        if t == "do":
            return self.parse_do()
        if t == "case":
            return self.parse_case()
        if t == "function":
            target, lam = self.parse_function()
            if target is None:
                self._err("expected a name: `function name(...) … end`", tok)
            return ast.Assign(target, lam)
        if t == "identifier":
            return self.parse_assignment_or_call()
        if t == "string":
            return self.parse_prop_stmt()
        if t == "lbra":
            return self.parse_prop_stmt()

        if t in _UNSUPPORTED_LEADING:
            self._err(_UNSUPPORTED_LEADING[t], tok)  # type: ignore[arg-type]
        self._err(f"Unexpected token {t} ({tok.text!r})", tok)  # type: ignore[union-attr]

    def parse_return(self) -> ast.Return:
        self.stream.next()  # 'return'
        values: list[ast.Expr] = []
        if _is_expr_start(self.stream.peek()):
            values = self.parse_expr_list()
        return ast.Return(values)

    def parse_break(self) -> ast.Break:
        self.stream.next()  # 'break'
        return ast.Break()

    def parse_local(self) -> ast.Local:
        self.stream.next()  # 'local'
        names = [self._expect_name()]
        while self.stream.peek() is not None and self.stream.peek().type == "comma":
            self.stream.next()
            names.append(self._expect_name())
        values = None
        if self.stream.peek() is not None and self.stream.peek().type == "assign":
            self.stream.next()
            values = self.parse_expr_list()
        return ast.Local(names, values)

    def parse_trigger_var(self) -> ast.TriggerVar:
        """Parse ``triggerVar a, b, …`` — a trigger-variable declaration."""
        self.stream.next()  # 'triggerVar'
        names = [self._expect_name()]
        while self.stream.peek() is not None and self.stream.peek().type == "comma":
            self.stream.next()
            names.append(self._expect_name())
        return ast.TriggerVar(names)

    def parse_do(self) -> ast.Block:
        """Parse ``do ... end`` — a bare block that introduces a local scope."""
        self.stream.next()  # 'do'
        body = self.parse_block({"end"})
        self._expect_type("end")
        return ast.Block(body)

    def parse_case(self) -> ast.Case:
        """Parse ``case expr ... || label >> body ... end``."""
        self.stream.next()  # 'case'
        subject = self.parse_or()
        clauses: list[tuple[ast.Expr, list[ast.Stmt]]] = []
        while self.stream.peek() is not None and self.stream.peek().type == "case_bar":
            self.stream.next()  # '||'
            label = self.parse_or()
            self._expect_type("case_arrow")  # '>>'
            body = self.parse_block({"case_bar", "end"})
            clauses.append((label, body))
        if not clauses:
            self._err("case statement needs at least one `|| ... >> ...` branch", self.stream.peek())
        self._expect_type("end")
        return ast.Case(subject, clauses)

    def parse_function(self) -> tuple[ast.Expr | None, ast.Lambda]:
        """Parse ``function(name)? (params) block end``.

        ``name`` may be a plain identifier or a dotted path
        (``function ER.propAction.msg(...) … end``). Returns ``(target, Lambda)``
        — ``target`` is ``None`` for the anonymous ``function(x, y) … end`` form.
        """
        self.stream.next()  # 'function'
        target: ast.Expr | None = None
        tok = self.stream.peek()
        if (
            tok is not None
            and tok.type == "identifier"
            and self.stream.peek(2) is not None
            and self.stream.peek(2).type in ("lpar", "dot")
        ):
            target = ast.Name(self.stream.next().value)  # type: ignore[union-attr]
            while self.stream.peek() is not None and self.stream.peek().type == "dot":
                self.stream.next()
                target = ast.Attr(target, self._expect_name())
        self._expect_type("lpar")
        params: list[str] = []
        if self.stream.peek() is not None and self.stream.peek().type != "rpar":
            params.append(self._expect_name())
            while self.stream.peek() is not None and self.stream.peek().type == "comma":
                self.stream.next()
                params.append(self._expect_name())
        self._expect_type("rpar")
        body = self.parse_block({"end"})
        self._expect_type("end")
        return target, ast.Lambda(params, body)

    def parse_if(self) -> ast.If:
        self.stream.next()  # 'if'
        cond = self.parse_or()
        self._expect_type("then")
        body = self.parse_block({"elseif", "else", "end"})

        else_ifs: list[tuple[ast.Expr, list[ast.Stmt]]] = []
        while self.stream.peek() is not None and self.stream.peek().type == "elseif":
            self.stream.next()
            c = self.parse_or()
            self._expect_type("then")
            else_ifs.append((c, self.parse_block({"elseif", "else", "end"})))

        else_body = None
        if self.stream.peek() is not None and self.stream.peek().type == "else":
            self.stream.next()
            else_body = self.parse_block({"end"})

        self._expect_type("end")
        return ast.If(cond, body, else_ifs, else_body)

    def parse_for(self) -> ast.Stmt:
        self.stream.next()  # 'for'
        name = self._expect_name()

        # numeric for: for i = start, stop [, step] do ... end
        if self.stream.peek() is not None and self.stream.peek().type == "assign":
            self.stream.next()  # '='
            start = self.parse_or()
            self._expect_type("comma")
            stop = self.parse_or()
            step = None
            if self.stream.peek() is not None and self.stream.peek().type == "comma":
                self.stream.next()
                step = self.parse_or()
            self._expect_type("do")
            body = self.parse_block({"end"})
            self._expect_type("end")
            return ast.ForNumeric(name, start, stop, step, body)

        # iterator for: for name [, name] in expr do ... end
        names = [name]
        while self.stream.peek() is not None and self.stream.peek().type == "comma":
            self.stream.next()
            names.append(self._expect_name())
        self._expect_type("in")
        iter_expr = self.parse_or()
        self._expect_type("do")
        body = self.parse_block({"end"})
        self._expect_type("end")
        return ast.ForIn(names, iter_expr, body)

    def parse_var_set(self) -> ast.SetVar:
        tok = self.stream.next()  # gv only ($var)
        if tok.type != "gv":
            self._err(
                "$$var is not supported; use $var for the persistent file store",
                tok,
            )
        name = self._expect_name()
        self._expect_type("assign")
        value = self.parse_or()
        return ast.SetVar(name, "$", value)

    def parse_while(self) -> ast.While:
        self.stream.next()  # 'while'
        cond = self.parse_or()
        self._expect_type("do")
        body = self.parse_block({"end"})
        self._expect_type("end")
        return ast.While(cond, body)

    def parse_repeat(self) -> ast.Repeat:
        self.stream.next()  # 'repeat'
        body = self.parse_block({"until"})
        self._expect_type("until")
        cond = self.parse_or()
        return ast.Repeat(body, cond)

    def parse_assignment_or_call(self) -> ast.Stmt:
        tok = self.stream.peek()  # identifier
        nxt = self.stream.peek(2)

        if nxt is not None and nxt.type == "colon":
            name_tok = self.stream.next()  # obj name
            self.stream.next()  # ':'
            prop = self._expect_name()
            obj = ast.Name(name_tok.value)  # type: ignore[union-attr]
            if self.stream.peek() is not None and self.stream.peek().type == "assign":
                self.stream.next()  # '='
                value = self.parse_or()
                return ast.SetProp(obj, prop, value)
            return ast.ExprStmt(ast.Property(obj, prop))

        if nxt is not None and nxt.type == "assign":
            name_tok = self.stream.next()
            self.stream.next()  # '='
            value = self.parse_or()
            return ast.Assign(ast.Name(name_tok.value), value)  # type: ignore[union-attr]

        if nxt is not None and nxt.type == "incvar":
            name_tok = self.stream.next()
            inc_tok = self.stream.next()
            value = self.parse_or()
            return ast.Compound(
                ast.Name(name_tok.value),  # type: ignore[union-attr]
                _INCVAR_OPS[inc_tok.value],  # type: ignore[union-attr]
                value,
            )

        if nxt is not None and nxt.type == "lpar":
            call = self.parse_name_or_call()
            return ast.ExprStmt(call)

        if nxt is not None and nxt.type in {"dot", "lsqb"}:
            target = self.parse_name_or_call()
            if isinstance(target, ast.Call):
                return ast.ExprStmt(target)
            if isinstance(target, ast.Property):
                return ast.ExprStmt(target)  # dotted property action (name.x:prop)
            nxt = self.stream.peek()
            if nxt is not None and nxt.type == "assign":
                self.stream.next()  # '='
                value = self.parse_or()
                return ast.Assign(target, value)
            if nxt is None:
                self._err(
                    f"Expected assignment after {tok.text!r}, got end of input",  # type: ignore[union-attr]
                    None,
                )
            self._err(
                f"Expected assignment after {tok.text!r}, got {nxt.type} ({nxt.text!r})",  # type: ignore[union-attr]
                nxt,
            )

        if nxt is None:
            self._err(
                f"Expected assignment, compound assignment, or function call after "
                f"{tok.text!r}, got end of input",  # type: ignore[union-attr]
                None,
            )
        self._err(
            f"Expected assignment, compound assignment, or function call after "
            f"{tok.text!r}, got {nxt.type} ({nxt.text!r})",  # type: ignore[union-attr]
            nxt,
        )

    def parse_prop_stmt(self) -> ast.Stmt:
        """Parse an action statement on a quoted entity id.

        ``'light.kitchen':on`` or ``'light.kitchen':value = 42``.
        """
        obj = self.parse_primary()  # string literal + postfix -> ast.Property
        if not isinstance(obj, ast.Property):
            self._err(f"Expected ':prop' after entity id, got {obj!r}", self.stream.peek())
        if self.stream.peek() is not None and self.stream.peek().type == "assign":
            self.stream.next()
            value = self.parse_or()
            return ast.SetProp(obj.obj, obj.name, value)
        return ast.ExprStmt(obj)


def parse(source: str) -> list[ast.Stmt]:
    """Parse EventScript *source* into a list of top-level statements."""
    return _Parser(TokenStream(tokenize(source)), source).parse_program()


def parse_rule(source: str) -> ast.Rule:
    """Parse a single EventScript rule (``COND => ACTION`` or ``when COND then ACTION``)."""
    return _Parser(TokenStream(tokenize(source)), source).parse_rule()
