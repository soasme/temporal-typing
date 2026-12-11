"""Property tests from a specification: its model, run as a Hypothesis state machine.

    from temporal_typing.testing import machine

    TestClock = machine(hour_clock_model).TestCase

``machine(model)`` runs the class's own code on random sequences of actions
and checks each step as docs/semantics.md says: the initial state satisfies
``Init``, and after every step each ``Invariant``, each variable's ``Where``,
the action's predicate, ``Ensures``, ``Modifies`` and the result's ``Where``,
and each ``ActionInvariant``. A ``raise`` in a body means the step is not
taken, and the body must not have changed the state before it. It samples behaviours, so a pass is no proof; ``Property`` and
``Fairness`` are about whole behaviours and are not checked.

It needs Hypothesis: ``pip install 'temporal-typing[testing]'``.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import enum
import inspect
import sys
import types
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Annotated, Any, Literal, Union, get_args, get_origin, get_type_hints

from . import Ensures, Model, Opaque, Requires
from ._clauses import Spec, _Action, _conjuncts, _error, _Failure, _Predicate, _Primitives, _split, _variable, call, fail_with

if TYPE_CHECKING:
    from hypothesis.stateful import RuleBasedStateMachine
    from hypothesis.strategies import SearchStrategy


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
        fail_with(spec.check_constants, state, context="of the constants")
        assume(spec.initial(state))
        fail_with(spec.check_state, state, context=f"in the initial state\n  state: {spec.show(state)}")
        self.state = state

    # each drawn as one dict: a name such as ``target`` is Hypothesis's own keyword
    namespace: dict[str, Any] = {"init": initialize(variables=st.fixed_dictionaries(spec.initial_values()))(init)}
    trusted = _opaque(spec.cls)
    for action in spec.rules():
        namespace[action.name] = rule(args=st.fixed_dictionaries(spec.arguments(action)))(_take(spec, action, trusted))
    return type(f"{spec.cls.__name__}Machine", (RuleBasedStateMachine,), namespace)


def _opaque(cls: type) -> list[Any]:
    """The functions a checker may trust the contract of, where ``cls``'s actions call them.

    Those marked ``Opaque`` in ``cls``'s module or a module it imports from,
    and those with a contract of a module it imports from, whose body a
    checker may not read. A checker trusts their contracts; a step runs their
    bodies, and the guard checks each call against its contract, which tests
    what is trusted.
    """
    module = sys.modules.get(cls.__module__)
    if module is None:
        return []
    modules = {module.__name__: module}
    for value in vars(module).values():
        imported = value if isinstance(value, types.ModuleType) else sys.modules.get(getattr(value, "__module__", None) or "")
        if imported is not None and imported.__name__ not in modules and not imported.__name__.startswith("temporal_typing"):
            modules[imported.__name__] = imported
    found = []
    for mod in modules.values():
        for fn in vars(mod).values():
            if not (inspect.isfunction(fn) and fn.__module__ == mod.__name__):
                continue
            try:
                returns = get_type_hints(fn, include_extras=True).get("return")
            except Exception:  # an annotation that does not evaluate: no contract read here
                continue
            marks = get_args(returns)[1:] if get_origin(returns) is Annotated else ()
            opaque = any(isinstance(m, Opaque) for m in marks)
            if any(isinstance(m, Requires | Ensures) for m in marks) and (opaque or mod is not module) and fn not in found:
                found.append(fn)
    return found


def _take(spec: _Spec, action: _Action, trusted: list[Any]) -> Any:
    def take(self: Any, args: dict[str, Any]) -> None:
        pre = self.state
        label = call(action.name, args)
        from .guard import guard  # only where a step runs: importing testing loads no guard

        with guard(*trusted):
            step = fail_with(spec.step, pre, action, args, context=f"in {label}\n  before: {spec.show(pre)}")
        if step is None:
            return  # not enabled: no step is taken
        post, result = step
        context = f"after {label}\n  before: {spec.show(pre)}\n  after:  {spec.show(post)}"
        fail_with(spec.check_step, pre, post, action, args, result, context=context)
        if fail_with(spec.in_model, pre, post, context=context):
            self.state = post

    take.__name__ = take.__qualname__ = action.name
    return take


# ---------------------------------------------------------------------------
# Types and domains
# ---------------------------------------------------------------------------


def _strategy(values: Any) -> SearchStrategy[Any]:
    import hypothesis.strategies as st
    from hypothesis.strategies import SearchStrategy

    if isinstance(values, SearchStrategy):
        return values
    if isinstance(values, (set, frozenset)):
        values = sorted(values, key=repr)
    values = list(values)
    return st.sampled_from(values) if values else st.nothing()


class _Spec(Spec):
    """What ``machine`` runs: the class's declarations, its model's values, and each step."""

    def __init__(self, model: Model, domains: Mapping[Any, Any]) -> None:
        if not isinstance(model.spec, type):
            raise TypeError(f"machine runs a model of a specification class, not of {model.spec!r}")
        super().__init__(model.spec, model.invariants)
        self.model = model
        self.domains = {**model.domains, **domains}
        constraint = model.state_constraint
        self.state_constraint = constraint and _Predicate(self, constraint, "the model's state_constraint")
        constraint = model.action_constraint
        self.action_constraint = constraint and _Predicate(self, constraint, "the model's action_constraint")
        self.constant_values = {name: self.default(name) for name in self.constants if name not in model.constants}
        self.constant_values.update(model.constants)
        unset = [name for name in self.constants if self.constant_values.get(name, self) is self]
        if unset:
            raise TypeError(f"the model gives the constant {unset[0]} no value")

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
                node = init.reader.source(init.fn)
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

    # -- checking -----------------------------------------------------------

    def check_constants(self, state: Any) -> None:
        for a in self.assumptions:
            a.holds(state)
        for name in self.constants:
            for w in self.wheres[name]:
                w.holds(getattr(state, name))

    def initial(self, state: Any) -> bool:
        return all(init(state) for init in self.inits)

    def in_model(self, pre: Any, post: Any) -> bool:
        """Whether the model's constraints let the search go on from ``post``."""
        try:
            return (self.state_constraint is None or bool(self.state_constraint(post))) and (
                self.action_constraint is None or bool(self.action_constraint(pre, {}, post))
            )
        except Exception as e:
            raise _Failure(f"a constraint of the model raised {_error(e)}") from e


__all__ = ["machine"]
