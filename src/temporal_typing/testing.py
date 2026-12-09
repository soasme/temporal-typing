"""Property tests from a specification: its model, run as a Hypothesis state machine.

    from temporal_typing.testing import machine

    TestClock = machine(hour_clock_model).TestCase

``machine(model)`` runs the class's own code on random sequences of actions
and checks each step as docs/semantics.md says: the initial state satisfies
``Init``, and after every step each ``Invariant``, each variable's ``Where``,
the action's predicate, ``Ensures``, ``Modifies`` and the result's ``Where``,
and each ``ActionInvariant``. A ``raise`` in a body means the step is not
taken. It samples behaviours, so a pass is no proof; ``Property`` and
``Fairness`` are about whole behaviours and are not checked.

It needs Hypothesis: ``pip install 'temporal-typing[testing]'``.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import enum
import inspect
import itertools
import linecache
import sys
import textwrap
import tokenize
import types
from collections.abc import Iterable, Iterator, Mapping
from typing import TYPE_CHECKING, Annotated, Any, Literal, Union, get_args, get_origin

from . import Action, ActionInvariant, Assume, Ensures, Init, Invariant, Model, Modifies, Requires, Role, Where, clauses_of

if TYPE_CHECKING:
    from hypothesis.stateful import RuleBasedStateMachine
    from hypothesis.strategies import SearchStrategy

PRIMITIVES = frozenset({"prime", "unchanged", "implies", "enabled", "choose"})
"""The primitives a predicate may call that Python does not run: a predicate that calls one is rewritten."""


def machine(
    model: Model | type, *, domains: Mapping[Any, Iterable[Any] | SearchStrategy[Any]] | None = None
) -> type[RuleBasedStateMachine]:
    """A Hypothesis state machine that runs ``model``'s specification class and checks each step.

    ``model`` is a ``Model``, or a class, which is ``Model(cls)``. ``domains``
    adds to the model's domains or replaces them, keyed as they are: a
    collection, or a Hypothesis strategy to reach past the model's bounds,
    such as ``{int: st.integers()}``. Its ``TestCase`` is a test case:
    ``TestClock = machine(clock_model).TestCase``.
    """
    try:
        from hypothesis import assume
        from hypothesis import strategies as st
        from hypothesis.stateful import RuleBasedStateMachine, initialize, rule
    except ImportError as e:
        message = "temporal_typing.testing runs on Hypothesis: pip install 'temporal-typing[testing]'"
        raise ImportError(message, name="hypothesis") from e

    spec = _Spec(model if isinstance(model, Model) else Model(model), domains or {})

    def init(self: Any, variables: dict[str, Any]) -> None:
        state = spec.instance(variables)
        _fail_with(spec.check_constants, state, context="of the constants")
        assume(spec.initial(state))
        _fail_with(spec.check_state, state, context=f"in the initial state\n  state: {spec.show(state)}")
        self.state = state

    # each drawn as one dict: a name such as ``target`` is Hypothesis's own keyword
    namespace: dict[str, Any] = {"init": initialize(variables=st.fixed_dictionaries(spec.initial_values()))(init)}
    for action in spec.rules():
        namespace[action.name] = rule(args=st.fixed_dictionaries(spec.arguments(action)))(_take(spec, action))
    return type(f"{spec.cls.__name__}Machine", (RuleBasedStateMachine,), namespace)


def _take(spec: _Spec, action: _Action) -> Any:
    def take(self: Any, args: dict[str, Any]) -> None:
        pre = self.state
        label = f"{action.name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"
        step = _fail_with(spec.step, pre, action, args, context=f"in {label}\n  before: {spec.show(pre)}")
        if step is None:
            return  # not enabled: no step is taken
        post, result = step
        context = f"after {label}\n  before: {spec.show(pre)}\n  after:  {spec.show(post)}"
        _fail_with(spec.check_step, pre, post, action, args, result, context=context)
        if _fail_with(spec.in_model, pre, post, context=context):
            self.state = post

    take.__name__ = take.__qualname__ = action.name
    return take


def _fail_with(check: Any, *args: Any, context: str) -> Any:
    try:
        return check(*args)
    except _Failure as f:
        raise AssertionError(f"{f} {context}") from None


class _Failure(Exception):
    """A clause that does not hold, or a body that fails: the message names it."""


# ---------------------------------------------------------------------------
# Predicates
# ---------------------------------------------------------------------------


class _Predicate:
    """A predicate, runnable: its first parameter the state, the rest bound by name.

    One that calls a primitive is read from source and rewritten:
    ``prime(e)`` is ``e`` of the state after the step, given as ``__post__``.
    """

    def __init__(self, spec: _Spec, fn: Any, label: str) -> None:
        self.spec, self.fn, self.label = spec, fn, label
        code = fn.__code__
        self.params: tuple[str, ...] = code.co_varnames[: code.co_argcount]
        self.rewritten = _calls(code) & PRIMITIVES
        self._run: Any = None
        self._assigns: dict[str, Any] = {}
        self.primed: set[str] = set()

    def bind(self, state: Any, names: Mapping[str, Any]) -> list[Any]:
        missing = [p for p in self.params[1:] if p not in names]
        if missing:
            raise TypeError(f"{self.label}'s parameter {missing[0]} binds nothing")
        return [state, *(names[p] for p in self.params[1:])]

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
        node = self.spec.source(self.fn)
        if not node.args.args:
            raise TypeError(f"{self.label} has no state parameter")
        state = node.args.args[0].arg
        node.args.kwonlyargs.append(ast.arg("__post__"))
        node.args.kw_defaults.append(ast.Constant(None))
        rewrite = _Primitives(state)
        for e in _conjuncts(node):
            target = _variable(e.left.args[0], state) if isinstance(e.left, ast.Call) and _callee(e.left) == "prime" else None
            if target and isinstance(e.ops[0], (ast.Eq, ast.Is)) and "prime" not in _calls_node(e.comparators[0]):
                value = rewrite.visit(copy.deepcopy(e.comparators[0]))
                self._assigns[target] = self.spec.compile(self.fn, ast.Lambda(node.args, value))
        self.primed = {
            v
            for n in ast.walk(node)
            if isinstance(n, ast.Call) and _callee(n) == "prime"
            for v in [_variable(n.args[0], state)]
            if v
        }
        self._run = self.spec.compile(self.fn, rewrite.visit(node))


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


# ---------------------------------------------------------------------------
# Types and domains
# ---------------------------------------------------------------------------


def _split(t: Any) -> tuple[Any, tuple[Any, ...]]:
    """A type without ``Annotated``, and the metadata it had."""
    if get_origin(t) is Annotated:
        base, *meta = get_args(t)
        return base, tuple(meta)
    return t, ()


def _role(t: Any) -> Role | None:
    return next((m for m in _split(t)[1] if isinstance(m, Role)), None)


def _strategy(values: Any) -> SearchStrategy[Any]:
    import hypothesis.strategies as st
    from hypothesis.strategies import SearchStrategy

    if isinstance(values, SearchStrategy):
        return values
    if isinstance(values, (set, frozenset)):
        values = sorted(values, key=repr)
    values = list(values)
    return st.sampled_from(values) if values else st.nothing()


# ---------------------------------------------------------------------------
# The specification, read from the class at run time
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class _Action:
    name: str
    params: dict[str, Any]
    requires: list[_Predicate]
    predicate: _Predicate | None
    ensures: list[_Predicate]
    modifies: tuple[str, ...] | None
    results: list[_Predicate]
    has_body: bool


class _Spec:
    """What ``machine`` runs: the class's declarations, its model's values, and each step."""

    def __init__(self, model: Model, domains: Mapping[Any, Any]) -> None:
        if not isinstance(model.spec, type):
            raise TypeError(f"machine runs a model of a specification class, not of {model.spec!r}")
        self.model = model
        self.cls: Any = model.spec
        self.domains = {**model.domains, **domains}
        self.sources: dict[str, str] = {}  # the annotations this evaluated, by the file name it gave them
        self.constants: dict[str, Any] = {}
        self.variables: dict[str, Any] = {}
        for klass in reversed(self.cls.__mro__):
            for name, t in self.annotations(klass).items():
                role = _role(t)
                if role is Role.CONSTANT:
                    self.constants[name] = t
                elif role in (Role.STATE, Role.GHOST):
                    self.variables[name] = t
        clauses = {name: c for klass in reversed(self.cls.__mro__) for name, c in clauses_of(klass).items()}
        selected = model.invariants
        # Property and Fairness are about whole behaviours, which a test does not see: they are not checked.
        self.assumptions = [_Predicate(self, c.predicate, f"Assume {n!r}") for n, c in clauses.items() if isinstance(c, Assume)]
        self.inits = [_Predicate(self, c.predicate, f"Init {n!r}") for n, c in clauses.items() if isinstance(c, Init)]
        self.invariants = [
            _Predicate(self, c.predicate, f"Invariant {n!r}")
            for n, c in clauses.items()
            if isinstance(c, Invariant) and (selected is None or n in selected)
        ]
        self.action_invariants = [
            _Predicate(self, c.predicate, f"ActionInvariant {n!r}")
            for n, c in clauses.items()
            if isinstance(c, ActionInvariant) and (selected is None or n in selected)
        ]
        self.wheres = {
            name: self.wheres_of(t, f"of {'constant' if name in self.constants else 'variable'} {name}")
            for name, t in {**self.constants, **self.variables}.items()
        }
        self.actions = self.read_actions()
        constraint = model.state_constraint
        self.state_constraint = constraint and _Predicate(self, constraint, "the model's state_constraint")
        constraint = model.action_constraint
        self.action_constraint = constraint and _Predicate(self, constraint, "the model's action_constraint")
        self.constant_values = {name: self.default(name) for name in self.constants if name not in model.constants}
        self.constant_values.update(model.constants)
        unset = [name for name in self.constants if self.constant_values.get(name, self) is self]
        if unset:
            raise TypeError(f"the model gives the constant {unset[0]} no value")

    # -- reading ------------------------------------------------------------

    def annotations(self, owner: Any) -> dict[str, Any]:
        """``owner``'s own annotations, evaluated; a string's lambdas can be read back from it."""
        module = sys.modules.get(getattr(owner, "__module__", ""))
        globalns = getattr(owner, "__globals__", None) or (vars(module) if module else {})
        out = {}
        for name, value in inspect.get_annotations(owner).items():
            if isinstance(value, str):
                filename = f"<annotation {len(self.sources)} of {owner.__qualname__}.{name}>"
                self.sources[filename] = value
                value = eval(compile(value, filename, "eval"), globalns, dict(vars(self.cls)))
            out[name] = value
        return out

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
                _, meta = _split(hints.get("return"))
                if not any(isinstance(m, Action) for m in meta):
                    continue
                of = f"of {name}"
                found = next(m for m in meta if isinstance(m, Action))
                modifies = next((m.variables for m in meta if isinstance(m, Modifies)), None)
                actions[name] = _Action(
                    name=name,
                    params={p: t for p, t in hints.items() if p != "return"},
                    requires=[self.predicate(m, "Requires", of) for m in meta if isinstance(m, Requires)],
                    predicate=found.predicate and _Predicate(self, found.predicate, f"Action {of}"),
                    ensures=[self.predicate(m, "Ensures", of) for m in meta if isinstance(m, Ensures)],
                    modifies=modifies,
                    results=[self.predicate(m, "Where", f"of the result of {name}") for m in meta if isinstance(m, Where)],
                    has_body=_has_body(getattr(self.cls, name)),
                )
                if actions[name].predicate is None and not actions[name].has_body:
                    raise TypeError(f"the action {name} has neither a predicate nor a body")
        return actions

    def predicate(self, clause: Requires | Ensures | Where, kind: str, of: str) -> _Predicate:
        """``clause``'s predicate, labelled as a failure names it: ``Where 'positive' of variable x``."""
        description = f" {clause.description!r}" if clause.description else ""
        return _Predicate(self, clause.predicate, f"{kind}{description} {of}")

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

    def default(self, name: str) -> Any:
        """A constant's or variable's default, or ``self`` when it has none."""
        field = getattr(self.cls, "__dataclass_fields__", {}).get(name)
        if field and field.default_factory is not dataclasses.MISSING:
            return field.default_factory()
        for klass in self.cls.__mro__:  # a dataclass field's default is the class's attribute
            if name in vars(klass):
                return vars(klass)[name]
        return self

    # -- values -------------------------------------------------------------

    def domain(self, t: Any, of: str) -> SearchStrategy[Any]:
        """The values of ``t``, as docs/semantics.md §9 gives them, narrowed by its ``Where``."""
        values = self.given(t)
        if values is None:
            raise TypeError(f"no domain for {of}, of type {getattr(t, '__name__', t)!r}: give one in the model's domains")
        wheres = self.wheres_of(t, f"of {of}")
        if not wheres:
            return values
        return values.filter(lambda v: all(w(v) for w in wheres))

    def given(self, t: Any) -> SearchStrategy[Any] | None:
        import hypothesis.strategies as st

        try:
            if t in self.domains:
                return _strategy(self.domains[t])
        except TypeError:  # an unhashable type is not a key
            pass
        base, _ = _split(t)
        if base is not t:
            return self.given(base)
        args = get_args(t)
        if get_origin(t) in (Union, types.UnionType) and len(args) == 2 and type(None) in args:
            inner = self.given(next(a for a in args if a is not type(None)))
            return None if inner is None else st.none() | inner
        if t is bool:
            return st.sampled_from([False, True])
        if get_origin(t) is Literal:
            return st.sampled_from(args)
        if isinstance(t, type) and issubclass(t, enum.Enum):
            return st.sampled_from(list(t))
        return None

    def arguments(self, action: _Action) -> dict[str, SearchStrategy[Any]]:
        return {p: self.domain(t, f"{action.name}'s parameter {p}") for p, t in action.params.items()}

    def rules(self) -> list[_Action]:
        names = self.model.actions if self.model.actions is not None else list(self.actions)
        return [self.actions[n] for n in names if not any(s.is_empty for s in self.arguments(self.actions[n]).values())]

    def initial_values(self) -> dict[str, SearchStrategy[Any]]:
        """Each variable's initial values: its default, what an ``Init`` conjunct gives it, or its domain."""
        import hypothesis.strategies as st

        given: dict[str, list[Any]] = {}
        constants = self.instance({})
        for init in self.inits:
            try:
                node = init.spec.source(init.fn)
            except TypeError:
                continue
            state = node.args.args[0].arg if node.args.args else ""
            for e in _conjuncts(node):
                v = _variable(e.left, state)
                if v not in self.variables or any(_variable(n, state) in self.variables for n in ast.walk(e.comparators[0])):
                    continue
                try:
                    value = self.compile(init.fn, ast.Lambda(node.args, _Primitives(state).visit(e.comparators[0])))(constants)
                except Exception:
                    continue
                if isinstance(e.ops[0], (ast.Eq, ast.Is)):
                    given.setdefault(v, []).append(value)
                elif isinstance(e.ops[0], ast.In):
                    given.setdefault(v, []).extend(sorted(value, key=repr) if isinstance(value, (set, frozenset)) else value)
        out = {}
        for v, t in self.variables.items():
            default = self.default(v)
            if default is not self:
                out[v] = st.just(default)
            elif v in given:
                out[v] = _strategy(given[v])
            else:
                out[v] = self.domain(t, f"variable {v}, which has no default and no Init conjunct s.{v} == e or s.{v} in e,")
        return out

    def instance(self, values: Mapping[str, Any]) -> Any:
        """A state: the class, its constructor not run, with the constants and ``values``."""
        state = self.cls.__new__(self.cls)
        for name, value in {**self.constant_values, **values}.items():
            object.__setattr__(state, name, copy.deepcopy(value))
        return state

    def show(self, state: Any) -> str:
        return ", ".join(f"{v}={getattr(state, v, '<unset>')!r}" for v in self.variables)

    # -- checking -----------------------------------------------------------

    def check_constants(self, state: Any) -> None:
        for a in self.assumptions:
            a.holds(state)
        for name in self.constants:
            for w in self.wheres[name]:
                w.holds(getattr(state, name))

    def initial(self, state: Any) -> bool:
        return all(init(state) for init in self.inits)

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
            result = getattr(post, action.name)(*(args[p] for p in action.params))
        except Exception as e:
            if _raised(e):
                return None
            raise _Failure(f"{action.name}'s body raised {_error(e)}") from e
        if action.predicate:  # a ghost the body does not write takes the value the predicate gives it
            for v, value in action.predicate.assigns(pre, args).items():
                f = _role(self.variables.get(v))
                if f is Role.GHOST and getattr(post, v) == getattr(pre, v):
                    object.__setattr__(post, v, value)
        return post, result

    def check_step(self, pre: Any, post: Any, action: _Action, args: Mapping[str, Any], result: Any) -> None:
        if action.modifies is not None:
            for v in self.variables:
                if v not in action.modifies and getattr(post, v) != getattr(pre, v):
                    raise _Failure(f"Modifies of {action.name} does not hold: it changes {v}")
        if action.has_body:
            if action.predicate:
                action.predicate.holds(pre, args, post)
            for e in action.ensures:
                e.holds(pre, {**args, "result": result}, post)
            for w in action.results:
                w.holds(result)
        else:
            for e in action.ensures:
                if "result" not in e.params:
                    e.holds(pre, args, post)
        self.check_state(post)
        if any(getattr(post, v) != getattr(pre, v) for v in self.variables):
            for inv in self.action_invariants:
                inv.holds(pre, {}, post)

    def in_model(self, pre: Any, post: Any) -> bool:
        """Whether the model's constraints let the search go on from ``post``."""
        try:
            return (self.state_constraint is None or bool(self.state_constraint(post))) and (
                self.action_constraint is None or bool(self.action_constraint(pre, {}, post))
            )
        except Exception as e:
            raise _Failure(f"a constraint of the model raised {_error(e)}") from e

    def enabled(self, state: Any, name: str, *args: Any, **kwargs: Any) -> bool:
        """``enabled(s.name(args))``."""
        action = self.actions[name]
        names = {**dict(zip(action.params, args, strict=False)), **kwargs}
        if not all(w(names[p]) for p, t in action.params.items() for w in self.wheres_of(t, f"of {p}")):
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


__all__ = ["machine"]
