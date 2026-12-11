"""A specification's clauses, read from its class or function at run time and evaluated in Python.

What ``temporal_typing.testing`` and ``temporal_typing.guard`` share: they
read the same clauses, take a step the same way and check it the same way,
as docs/semantics.md says. A predicate that calls ``prime`` or another
primitive is read from source and rewritten (``_Predicate``).
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import inspect
import itertools
import linecache
import sys
import textwrap
import tokenize
import types
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Annotated, Any, get_args, get_origin, get_type_hints

from . import Action, ActionInvariant, Assume, Ensures, Init, Invariant, Modifies, Opaque, Requires, Role, Where, clauses_of

PRIMITIVES = frozenset({"prime", "unchanged", "implies", "enabled", "choose"})
"""The primitives a predicate may call that Python does not run: a predicate that calls one is rewritten."""


class _Failure(Exception):
    """A clause that does not hold, or a body that fails: the message names it."""


class GuardError(AssertionError):
    """A clause a real call does not satisfy: the message names it, the call and the state around it."""


class _Refused(Exception):
    """A ``raise`` in a body that refused the call, leaving the state as it was: ``error``."""

    def __init__(self, error: Exception) -> None:
        super().__init__(error)
        self.error = error


def fail_with(check: Any, *args: Any, context: str, error: type[AssertionError] = AssertionError) -> Any:
    """``check(*args)``, a failure raised as ``error``, its message followed by ``context``."""
    try:
        return check(*args)
    except _Failure as f:
        raise error(f"{f} {context}") from None


def call(name: str, args: Mapping[str, Any]) -> str:
    """A call as a failure shows it: ``withdraw(amount=1)``."""
    return f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"


# ---------------------------------------------------------------------------
# Predicates
# ---------------------------------------------------------------------------


class _Predicate:
    """A predicate, runnable: its first parameter the state, the rest bound by name.

    A contract's predicates have no state: every parameter is bound by name.
    One that calls a primitive is read from source and rewritten:
    ``prime(e)`` is ``e`` of the state after the step, given as ``__post__``.
    """

    def __init__(self, reader: _Reader, fn: Any, label: str, *, stateful: bool = True) -> None:
        self.reader, self.fn, self.label, self.stateful = reader, fn, label, stateful
        code = fn.__code__
        self.params: tuple[str, ...] = code.co_varnames[: code.co_argcount]
        self.rewritten = _calls(code) & PRIMITIVES
        self._run: Any = None
        self._assigns: dict[str, Any] = {}
        self.primed: set[str] = set()

    def bind(self, state: Any, names: Mapping[str, Any]) -> list[Any]:
        named = self.params[1:] if self.stateful else self.params
        missing = [p for p in named if p not in names]
        if missing:
            raise TypeError(f"{self.label}'s parameter {missing[0]} binds nothing")
        return [state, *(names[p] for p in named)] if self.stateful else [names[p] for p in named]

    def __call__(self, state: Any, names: Mapping[str, Any] = {}, post: Any = None) -> Any:
        if not self.rewritten:
            return self.fn(*self.bind(state, names))
        self.compile()
        return self._run(*self.bind(state, names), __post__=post)

    def holds(self, state: Any, names: Mapping[str, Any] = {}, post: Any = None) -> None:
        try:
            ok = self(state, names, post)
        except _Failure:
            raise
        except Exception as e:
            raise _Failure(f"{self.label} raised {_error(e)}") from e
        if not ok:
            raise _Failure(f"{self.label} does not hold")

    def assigns(self, state: Any, names: Mapping[str, Any]) -> dict[str, Any]:
        """The values its conjuncts ``prime(s.v) == e`` give the variables."""
        if not self.rewritten:
            return {}
        self.compile()
        return {v: e(*self.bind(state, names)) for v, e in self._assigns.items()}

    def compile(self) -> None:
        if self._run is not None:
            return
        node = self.reader.source(self.fn)
        if self.stateful and not node.args.args:
            raise TypeError(f"{self.label} has no state parameter")
        state = node.args.args[0].arg if self.stateful else ""
        node.args.kwonlyargs.append(ast.arg("__post__"))
        node.args.kw_defaults.append(ast.Constant(None))
        rewrite = _Primitives(state)
        for e in _conjuncts(node):
            target = _variable(e.left.args[0], state) if isinstance(e.left, ast.Call) and _callee(e.left) == "prime" else None
            if target and isinstance(e.ops[0], (ast.Eq, ast.Is)) and "prime" not in _calls_node(e.comparators[0]):
                value = rewrite.visit(copy.deepcopy(e.comparators[0]))
                self._assigns[target] = self.reader.compile(self.fn, ast.Lambda(node.args, value))
        self.primed = {
            v
            for n in ast.walk(node)
            if isinstance(n, ast.Call) and _callee(n) == "prime"
            for v in [_variable(n.args[0], state)]
            if v
        }
        self._run = self.reader.compile(self.fn, rewrite.visit(node))


class _Primitives(ast.NodeTransformer):
    """The primitives as Python: ``prime(e)`` as ``(lambda s: e)(__post__)``, and so on."""

    def __init__(self, state: str) -> None:
        self.state = state

    def visit_Call(self, node: ast.Call) -> ast.expr:
        self.generic_visit(node)  # in place
        name = _callee(node)
        if name == "prime":
            return self.after(node.args[0])
        if name == "unchanged":
            return ast.Compare(self.after(ast.Tuple(node.args, ast.Load())), [ast.Eq()], [ast.Tuple(node.args, ast.Load())])
        if name == "implies":
            return ast.BoolOp(ast.Or(), [ast.UnaryOp(ast.Not(), node.args[0]), node.args[1]])
        if name == "enabled":
            call = node.args[0]
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)):
                raise TypeError(f"enabled takes an action call, s.action(args), not {ast.unparse(call)}")
            return ast.Call(
                ast.Name("__enabled__", ast.Load()), [call.func.value, ast.Constant(call.func.attr), *call.args], call.keywords
            )
        if name == "choose":
            return ast.Call(ast.Name("__choose__", ast.Load()), node.args, node.keywords)
        return node

    def after(self, e: ast.expr) -> ast.expr:
        args = ast.arguments(posonlyargs=[], args=[ast.arg(self.state)], kwonlyargs=[], kw_defaults=[], defaults=[])
        return ast.Call(ast.Lambda(args, e), [ast.Name("__post__", ast.Load())], [])


def _callee(node: ast.expr) -> str | None:
    f = node.func if isinstance(node, ast.Call) else None
    if isinstance(f, ast.Name) and f.id in PRIMITIVES:
        return f.id
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.attr in PRIMITIVES:
        return f.attr  # temporal_typing.prime(...)
    return None


def _variable(node: ast.AST, state: str) -> str | None:
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == state:
        return node.attr
    return None


def _conjuncts(node: ast.Lambda | ast.FunctionDef) -> list[ast.Compare]:
    """A lambda's conjuncts that are a comparison of one operator."""
    if not isinstance(node, ast.Lambda):
        return []
    parts: list[ast.expr] = [node.body]
    out = []
    while parts:
        e = parts.pop(0)
        if isinstance(e, ast.BoolOp) and isinstance(e.op, ast.And):
            parts[:0] = e.values
        elif isinstance(e, ast.Compare) and len(e.ops) == 1:
            out.append(e)
    return out


def _calls(code: types.CodeType) -> set[str]:
    names = set(code.co_names)
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            names |= _calls(c)
    return names


def _calls_node(node: ast.AST) -> set[str]:
    return {n for c in ast.walk(node) if isinstance(c, ast.Call) for n in [_callee(c)] if n}


def _shape(code: types.CodeType) -> tuple[Any, ...]:
    """What a lambda's code is made of, the same compiled in its closure or alone."""
    consts = tuple(_shape(c) if isinstance(c, types.CodeType) else repr(c) for c in code.co_consts)
    return code.co_varnames[: code.co_argcount], frozenset(code.co_names) | frozenset(code.co_freevars), consts


def _error(e: BaseException) -> str:
    tb = e.__traceback__
    while tb and tb.tb_next:
        tb = tb.tb_next
    where = ""
    if tb:
        line = linecache.getline(tb.tb_frame.f_code.co_filename, tb.tb_lineno).strip()
        where = f" at line {tb.tb_lineno}: {line}" if line else f" at line {tb.tb_lineno}"
    return f"{type(e).__name__}{f': {e}' if str(e) else ''}{where}"


def _raised(e: BaseException) -> bool:
    """Whether a ``raise`` statement raised ``e``: the call fails, and no step is taken."""
    tb = e.__traceback__
    while tb and tb.tb_next:
        tb = tb.tb_next
    return bool(tb) and linecache.getline(tb.tb_frame.f_code.co_filename, tb.tb_lineno).strip().startswith("raise")


def run(name: str, body: Callable[[], Any]) -> Any:
    """``body()``, the code of ``name``: a ``raise`` refuses the call, any other error is a failure."""
    try:
        return body()
    except GuardError:
        raise  # a call the body made broke its clause: that call's failure, not the body's
    except Exception as e:
        if _raised(e):
            raise _Refused(e) from e
        raise _Failure(f"{name}'s body raised {_error(e)}") from e


def _split(t: Any) -> tuple[Any, tuple[Any, ...]]:
    """A type without ``Annotated``, and the metadata it had."""
    if get_origin(t) is Annotated:
        base, *meta = get_args(t)
        return base, tuple(meta)
    return t, ()


def _role(t: Any) -> Role | None:
    return next((m for m in _split(t)[1] if isinstance(m, Role)), None)


_MISSING = object()


def _value(state: Any, name: str) -> Any:
    """A variable's value in ``state``; an object need not keep a ghost."""
    return getattr(state, name, _MISSING)


# ---------------------------------------------------------------------------
# Actions and contracts
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class _Action:
    """An action, or a contract: a contract's predicates have no state."""

    name: str
    params: dict[str, Any]
    wheres: dict[str, list[_Predicate]]
    requires: list[_Predicate]
    predicate: _Predicate | None
    ensures: list[_Predicate]
    modifies: tuple[str, ...] | None
    results: list[_Predicate]
    has_body: bool

    def check_call(self, state: Any, args: Mapping[str, Any]) -> None:
        """Before a call: each parameter's ``Where``, then each ``Requires``."""
        for p, wheres in self.wheres.items():
            for w in wheres:
                w.holds(args[p])
        for r in self.requires:
            r.holds(state, args)

    def check_result(self, pre: Any, post: Any, args: Mapping[str, Any], result: Any) -> None:
        """After a call: each ``Ensures``, and the result's ``Where``."""
        for e in self.ensures:
            e.holds(pre, {**args, "result": result}, post)
        for w in self.results:
            w.holds(result)


class _Reader:
    """Reads the clauses of a class or function: annotations evaluated, predicates made runnable."""

    def __init__(self, cls: Any = None) -> None:
        self.cls = cls
        self.sources: dict[str, str] = {}  # the annotations this evaluated, by the file name it gave them

    def annotations(self, owner: Any) -> dict[str, Any]:
        """``owner``'s own annotations, evaluated; a string's lambdas can be read back from it."""
        owner = inspect.unwrap(owner) if inspect.isfunction(owner) else owner  # under the guard, the method it wraps
        module = sys.modules.get(getattr(owner, "__module__", ""))
        globalns = getattr(owner, "__globals__", None) or (vars(module) if module else {})
        out = {}
        for name, value in inspect.get_annotations(owner).items():
            if isinstance(value, str):
                filename = f"<annotation {len(self.sources)} of {owner.__qualname__}.{name}>"
                self.sources[filename] = value
                value = eval(compile(value, filename, "eval"), globalns, dict(vars(self.cls)) if self.cls else {})
            out[name] = value
        return out

    def signature(self, name: str, hints: Mapping[str, Any], *, stateful: bool, has_body: bool = True) -> _Action:
        """``fn``'s clauses, read from its annotations ``hints``."""
        _, meta = _split(hints.get("return"))
        of = f"of {name}"
        found = next((m.predicate for m in meta if isinstance(m, Action)), None)
        params = {p: t for p, t in hints.items() if p != "return"}
        return _Action(
            name=name,
            params=params,
            wheres={p: self.wheres_of(t, f"of {name}'s parameter {p}") for p, t in params.items()},
            requires=[self.predicate(m, "Requires", of, stateful=stateful) for m in meta if isinstance(m, Requires)],
            predicate=None if found is None else _Predicate(self, found, f"Action {of}"),
            ensures=[self.predicate(m, "Ensures", of, stateful=stateful) for m in meta if isinstance(m, Ensures)],
            modifies=next((m.variables for m in meta if isinstance(m, Modifies)), None),
            results=[self.predicate(m, "Where", f"of the result of {name}") for m in meta if isinstance(m, Where)],
            has_body=has_body,
        )

    def predicate(self, clause: Requires | Ensures | Where, kind: str, of: str, *, stateful: bool = True) -> _Predicate:
        """``clause``'s predicate, labelled as a failure names it: ``Where 'positive' of variable x``."""
        description = f" {clause.description!r}" if clause.description else ""
        return _Predicate(self, clause.predicate, f"{kind}{description} {of}", stateful=stateful)

    def wheres_of(self, t: Any, of: str) -> list[_Predicate]:
        return [self.predicate(m, "Where", of) for m in _split(t)[1] if isinstance(m, Where)]

    def source(self, fn: Any) -> ast.Lambda | ast.FunctionDef:
        """The lambda or function ``fn`` was compiled from, read from its lines alone."""
        code = fn.__code__
        found: list[ast.Lambda | ast.FunctionDef] = []
        try:
            if code.co_name == "<lambda>":
                text = self.sources.get(code.co_filename)
                lines = text.splitlines(True) if text else linecache.getlines(code.co_filename, fn.__globals__)
                found = [n for n in _lambdas(lines, code.co_firstlineno) if _shape(_lambda_code(n)) == _shape(code)]
            else:
                node = ast.parse(textwrap.dedent(inspect.getsource(fn))).body[0]
                found = [node] if isinstance(node, ast.FunctionDef) else []
        except (OSError, SyntaxError, tokenize.TokenError):
            pass
        if not found:
            raise TypeError(
                f"cannot read the source of {fn.__qualname__}, which calls {', '.join(sorted(_calls(code) & PRIMITIVES))}"
            )
        return found[0]

    def compile(self, fn: Any, node: ast.Lambda | ast.FunctionDef) -> Any:
        """``node`` compiled where ``fn`` was: in its globals, with the values of its closure."""
        free = fn.__code__.co_freevars
        if isinstance(node, ast.FunctionDef):
            node.decorator_list = []
            body = textwrap.indent(ast.unparse(node), "    ") + f"\n    return {node.name}"
        else:
            body = f"    return {ast.unparse(node)}"
        scope = {**fn.__globals__, "__enabled__": self.enabled, "__choose__": _choose}
        exec(compile(f"def __make__({', '.join(free)}):\n{body}\n", f"<{fn.__qualname__}>", "exec"), scope)
        return scope["__make__"](*(c.cell_contents for c in fn.__closure__ or ()))

    def enabled(self, state: Any, name: str, *args: Any, **kwargs: Any) -> bool:
        raise TypeError("enabled is of a specification's action")


def stands_for(fn: Any) -> Any:
    """The function ``fn``'s ``Opaque(f)`` makes it the contract of, or None."""
    try:
        returns = get_type_hints(fn, include_extras=True).get("return")
    except Exception:  # an annotation that does not evaluate: no Opaque read here
        return None
    marks = get_args(returns)[1:] if get_origin(returns) is Annotated else ()
    return next((m.stands_for for m in marks if isinstance(m, Opaque) and m.stands_for is not None), None)


def contract(fn: Any) -> _Action:
    """The clauses of the contract function ``fn``."""
    reader = _Reader()
    found = reader.signature(fn.__name__, reader.annotations(fn), stateful=False)
    if not (found.requires or found.ensures):
        raise TypeError(f"{fn.__qualname__} is no contract: its return type has no Requires or Ensures")
    return found


# ---------------------------------------------------------------------------
# The specification, read from the class at run time
# ---------------------------------------------------------------------------


class Spec(_Reader):
    """A specification class's declarations, and how a step of it is taken and checked."""

    def __init__(self, cls: type, invariants: Sequence[str] | None = None) -> None:
        super().__init__(cls)
        self.constants: dict[str, Any] = {}
        self.variables: dict[str, Any] = {}
        for klass in reversed(cls.__mro__):
            for name, t in self.annotations(klass).items():
                role = _role(t)
                if role is Role.CONSTANT:
                    self.constants[name] = t
                elif role in (Role.STATE, Role.GHOST):
                    self.variables[name] = t
        clauses = {name: c for klass in reversed(cls.__mro__) for name, c in clauses_of(klass).items()}
        # Property and Fairness are about whole behaviours, which a run does not see: they are not checked.
        self.assumptions = [_Predicate(self, c.predicate, f"Assume {n!r}") for n, c in clauses.items() if isinstance(c, Assume)]
        self.inits = [_Predicate(self, c.predicate, f"Init {n!r}") for n, c in clauses.items() if isinstance(c, Init)]
        self.invariants = [
            _Predicate(self, c.predicate, f"Invariant {n!r}")
            for n, c in clauses.items()
            if isinstance(c, Invariant) and (invariants is None or n in invariants)
        ]
        self.action_invariants = [
            _Predicate(self, c.predicate, f"ActionInvariant {n!r}")
            for n, c in clauses.items()
            if isinstance(c, ActionInvariant) and (invariants is None or n in invariants)
        ]
        self.wheres = {
            name: self.wheres_of(t, f"of {'constant' if name in self.constants else 'variable'} {name}")
            for name, t in {**self.constants, **self.variables}.items()
        }
        self.actions = self.read_actions()

    def read_actions(self) -> dict[str, _Action]:
        actions: dict[str, _Action] = {}
        for klass in self.cls.__mro__:
            for name, fn in vars(klass).items():
                if name in actions or not inspect.isfunction(fn):
                    continue
                try:
                    hints = self.annotations(fn)
                except Exception:
                    if "Action(" in str(inspect.get_annotations(fn).get("return", "")):
                        raise
                    continue
                if not any(isinstance(m, Action) for m in _split(hints.get("return"))[1]):
                    continue
                actions[name] = self.signature(name, hints, stateful=True, has_body=_has_body(getattr(self.cls, name)))
                if actions[name].predicate is None and not actions[name].has_body:
                    raise TypeError(f"the action {name} has neither a predicate nor a body")
        return actions

    def show(self, state: Any) -> str:
        return ", ".join(f"{v}={getattr(state, v, '<unset>')!r}" for v in self.variables)

    # -- checking -----------------------------------------------------------

    def check_state(self, state: Any) -> None:
        for inv in self.invariants:
            inv.holds(state)
        for name in self.variables:
            for w in self.wheres[name]:
                w.holds(getattr(state, name))

    def step(self, pre: Any, action: _Action, args: Mapping[str, Any]) -> tuple[Any, Any] | None:
        """The step ``action`` takes from ``pre``, (post, result), or None where it is not enabled."""
        for r in action.requires:
            try:
                if not r(pre, args):
                    return None
            except Exception as e:
                raise _Failure(f"{r.label} raised {_error(e)}") from e
        post = copy.deepcopy(pre)
        if not action.has_body:
            assert action.predicate is not None
            p = action.predicate
            values = p.assigns(pre, args)
            if p.primed - set(values):
                v = min(p.primed - set(values))
                raise TypeError(f"{action.name} has no body, and its predicate gives {v} no value as prime(s.{v}) == e")
            for v, value in values.items():
                object.__setattr__(post, v, value)
            return (post, None) if p(pre, args, post) else None
        try:
            result = self.take(pre, post, action, args, lambda: getattr(post, action.name)(*(args[p] for p in action.params)))
        except _Refused:
            return None
        return post, result

    def take(self, pre: Any, post: Any, action: _Action, args: Mapping[str, Any], body: Callable[[], Any]) -> Any:
        """The result of ``body``, ``action``'s body run on ``post``, the state ``pre`` or a copy of it.

        A ``raise`` refuses the call, and a refused call takes no step: one
        that changed a variable first, which Python keeps, is a failure.
        """
        try:
            result = run(action.name, body)
        except _Refused as refused:
            changed = next((v for v in self.variables if _value(post, v) != _value(pre, v)), None)
            if changed:
                raise _Failure(
                    f"a refused call changed {changed}: {action.name} raised {_error(refused.error)}"
                ) from refused.error
            raise
        if action.predicate:  # a ghost the body does not write takes the value the predicate gives it
            for v, value in action.predicate.assigns(pre, args).items():
                if _role(self.variables.get(v)) is Role.GHOST and _value(post, v) == _value(pre, v):
                    object.__setattr__(post, v, value)
        return result

    def check_step(self, pre: Any, post: Any, action: _Action, args: Mapping[str, Any], result: Any) -> None:
        if action.modifies is not None:
            for v in self.variables:
                if v not in action.modifies and _value(post, v) != _value(pre, v):
                    raise _Failure(f"Modifies of {action.name} does not hold: it changes {v}")
        if action.has_body:
            if action.predicate:
                action.predicate.holds(pre, args, post)
            action.check_result(pre, post, args, result)
        else:
            for e in action.ensures:
                if "result" not in e.params:
                    e.holds(pre, args, post)
        self.check_state(post)
        if any(_value(post, v) != _value(pre, v) for v in self.variables):
            for inv in self.action_invariants:
                inv.holds(pre, {}, post)

    def enabled(self, state: Any, name: str, *args: Any, **kwargs: Any) -> bool:
        """``enabled(s.name(args))``."""
        action = self.actions[name]
        names = {**dict(zip(action.params, args, strict=False)), **kwargs}
        if not all(w(names[p]) for p, wheres in action.wheres.items() for w in wheres):
            return False
        return self.step(state, action, names) is not None


def _choose(values: Iterable[Any], predicate: Any = None) -> Any:
    """``choose``: an element ``predicate`` holds of, the same each time."""
    found = sorted((v for v in values if predicate is None or predicate(v)), key=repr)
    if not found:
        raise ValueError("choose: no element holds")
    return found[0]


def _lambdas(lines: list[str], lineno: int) -> list[ast.Lambda]:
    """The lambdas that start on line ``lineno``, each read up to the comma, bracket or line that ends it."""
    rest = lines[lineno - 1 :]
    tokens = list(itertools.takewhile(lambda t: t.type != tokenize.ENDMARKER, _tokens(rest)))
    starts = list(itertools.accumulate((len(line) for line in rest), initial=0))
    text = "".join(rest)
    out = []
    for i, start in enumerate(tokens):
        if start.start[0] != 1:
            break
        if start.string != "lambda":
            continue
        depth, body, end = 0, False, tokens[-1].end
        for t in tokens[i + 1 :]:
            if t.type == tokenize.OP and t.string in "([{":
                depth += 1
            elif t.type == tokenize.OP and t.string in ")]}" and depth:
                depth -= 1
            elif depth == 0 and t.string == ":":
                body = True  # past the parameters
            elif depth == 0 and body and (t.string in (",", ")", "]", "}") or t.type == tokenize.NEWLINE):
                end = t.start
                break
        tree = ast.parse(f"(\n{text[start.start[1] : starts[end[0] - 1] + end[1]]}\n)", mode="eval")
        if isinstance(tree.body, ast.Lambda):
            out.append(tree.body)
    return out


def _tokens(lines: list[str]) -> Iterator[tokenize.TokenInfo]:
    """The tokens of ``lines``, up to the first that does not tokenize."""
    try:
        yield from tokenize.generate_tokens(iter(lines).__next__)
    except (tokenize.TokenError, IndentationError, StopIteration):
        return


def _lambda_code(node: ast.Lambda) -> types.CodeType:
    code = compile(ast.Expression(ast.fix_missing_locations(copy.deepcopy(node))), "<lambda>", "eval")
    return next(c for c in code.co_consts if isinstance(c, types.CodeType))


def _has_body(fn: Any) -> bool:
    """Whether a method has code: a body of ``...``, with or without a docstring, is none."""
    try:
        node = ast.parse(textwrap.dedent(inspect.getsource(fn))).body[0]
    except (OSError, TypeError, SyntaxError):
        return True
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    body = node.body[1:] if ast.get_docstring(node) is not None else node.body
    return not (len(body) == 1 and isinstance(body[0], ast.Expr) and getattr(body[0].value, "value", None) is Ellipsis)
