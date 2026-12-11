"""temporal-typing: behavioural specifications for Python, in the semantics of TLA+.

``typing`` says what values a program takes and gives; ``temporal_typing``
says how its state may change. Declarations are passive: importing,
decorating, instantiating and calling never run a predicate. A checker reads
them from source (see ``docs/checker.md`` and ``temporal_typing.frontend``).

- Roles on types: ``Constant[T]``, ``State[T]``, ``Ghost[T]``, ``Pure[T]``,
  refined with ``Where``.
- Class clauses, named by keyword in ``@spec(...)``: ``Assume``, ``Init``,
  ``Invariant``, ``ActionInvariant``, ``Property``, ``Fairness``, ``Cover``.
- Method clauses, in the return annotation: ``Action``, ``Requires``,
  ``Ensures``, ``Modifies``; and ``Refines`` for a refinement mapping.
  ``Opaque`` marks a function whose trusted contract stands for its body.
- Expression primitives: ``prime``, ``unchanged``, ``enabled``, ``implies``,
  ``choose``, ``always``, ``eventually``, ``leads_to``, ``weak_fairness``,
  ``strong_fairness``.
- Models: ``Model``, ``ModelValue``, ``Symmetry``.
"""

from __future__ import annotations

import weakref
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field
from enum import Enum
from importlib.metadata import version
from types import MappingProxyType
from typing import Annotated, Any, Generic, TypeVar

__version__ = version("temporal-typing")

_T = TypeVar("_T")
_T_co = TypeVar("_T_co", covariant=True)
_C = TypeVar("_C", bound=type)


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------


class Role(Enum):
    """What a declared name is in TLA+: the metadata of ``Constant`` and the rest."""

    CONSTANT = "constant"
    STATE = "state"
    GHOST = "ghost"
    PURE = "pure"

    def __repr__(self) -> str:
        return f"Role.{self.name}"


Constant = Annotated[_T, Role.CONSTANT]
"""A TLA+ ``CONSTANT``: fixed by the model, the same in every state."""

State = Annotated[_T, Role.STATE]
"""A TLA+ ``VARIABLE`` the implementation keeps."""

Ghost = Annotated[_T, Role.GHOST]
"""A TLA+ ``VARIABLE`` only the specification keeps, such as a history."""

Pure = Annotated[_T, Role.PURE]
"""On a return type: the method or function is a side-effect-free operator."""


# ---------------------------------------------------------------------------
# Clauses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Clause:
    predicate: Callable[..., Any]
    description: str | None = None

    def __post_init__(self) -> None:
        if not callable(self.predicate):
            raise TypeError(f"{type(self).__name__} takes a callable, not {self.predicate!r}")
        if self.description is not None and not isinstance(self.description, str):
            raise TypeError(f"{type(self).__name__}'s description is a str, not {self.description!r}")

    def __repr__(self) -> str:
        args = [repr(self.predicate)]
        if self.description is not None:
            args.append(repr(self.description))
        return f"{type(self).__name__}({', '.join(args)})"


class _ClassClause(_Clause):
    """A clause of ``@spec``: it holds of the whole specification."""


@dataclass(frozen=True, repr=False)
class Assume(_ClassClause):
    """``ASSUME P``: a predicate of the constants."""


@dataclass(frozen=True, repr=False)
class Init(_ClassClause):
    """A predicate of the initial state; several are conjoined."""


@dataclass(frozen=True, repr=False)
class Invariant(_ClassClause):
    """``[]P``: a predicate of every reachable state."""


@dataclass(frozen=True, repr=False)
class ActionInvariant(_ClassClause):
    """``[][A]_vars``: a predicate of every step, over ``s.x`` and ``prime(s.x)``."""


@dataclass(frozen=True, repr=False)
class Property(_ClassClause):
    """A temporal formula every behaviour satisfies."""


@dataclass(frozen=True, repr=False)
class Fairness(_ClassClause):
    """A fairness assumption, of ``weak_fairness`` and ``strong_fairness``."""


@dataclass(frozen=True, repr=False)
class Cover(_ClassClause):
    """A predicate of some reachable state: a model where no state it reaches satisfies it fails."""


@dataclass(frozen=True, repr=False)
class Where(_Clause):
    """On a type: ``{x \\in T : predicate(x)}``."""


@dataclass(frozen=True, repr=False)
class Requires(_Clause):
    """On a method: the guard of an action, or a function's precondition."""


@dataclass(frozen=True, repr=False)
class Ensures(_Clause):
    """On a method: a postcondition over ``s.x``, ``prime(s.x)`` and ``result``."""


@dataclass(frozen=True)
class Action:
    """On a method: the method is an action of the specification.

    ``Action(predicate)`` gives its transition over ``s.x`` and ``prime(s.x)``;
    when the method also has a body, the body must conform to it.
    ``Action()`` lets the body alone define the transition.
    """

    predicate: Callable[..., Any] | None = None
    description: str | None = None

    def __post_init__(self) -> None:
        if self.predicate is not None and not callable(self.predicate):
            raise TypeError(f"Action takes a callable, not {self.predicate!r}")
        if self.description is not None and not isinstance(self.description, str):
            raise TypeError(f"Action's description is a str, not {self.description!r}")

    def __repr__(self) -> str:
        args = [] if self.predicate is None else [repr(self.predicate)]
        if self.description is not None:
            args.append(f"description={self.description!r}")
        return f"Action({', '.join(args)})"


@dataclass(frozen=True)
class Opaque:
    """On a function's return type: a checker does not read its body, and trusts its contract.

    ``def parse(text: str) -> Annotated[int, Opaque(), Ensures(lambda result: result >= 0)]``
    may hold anything; a call from an action's body gives any value of the
    return type's domain its ``Ensures`` allow. When the program runs, the
    body runs.

    ``Opaque(json.loads)`` makes the function the contract of one a checker
    does not read, of the standard library or a package: a call to
    ``json.loads`` in an action's body, in the function's module or one that
    imports from it, is taken by the contract, trusted as ``Opaque()``'s is.
    """

    stands_for: Callable[..., Any] | None = None


@dataclass(frozen=True, init=False)
class Modifies:
    """On an action: the state it may change; every other variable is unchanged."""

    variables: tuple[str, ...]

    def __init__(self, *variables: str) -> None:
        for v in variables:
            if not isinstance(v, str) or not v.isidentifier():
                raise TypeError(f"Modifies takes variable names, not {v!r}")
        if len(set(variables)) != len(variables):
            raise TypeError(f"Modifies names a variable twice: {variables!r}")
        object.__setattr__(self, "variables", variables)

    def __repr__(self) -> str:
        return f"Modifies({', '.join(map(repr, self.variables))})"


@dataclass(frozen=True, init=False)
class Refines(Generic[_T_co]):
    """A refinement mapping: ``INSTANCE Abstract WITH v <- e``.

    Return it from a method annotated ``-> Refines[Abstract]``.
    """

    mapping: Mapping[str, Any]

    def __init__(self, **mapping: Any) -> None:
        object.__setattr__(self, "mapping", MappingProxyType(dict(mapping)))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Refines) and dict(self.mapping) == dict(other.mapping)

    def __hash__(self) -> int:
        return hash(tuple(sorted(self.mapping)))

    def __repr__(self) -> str:
        return f"Refines({', '.join(f'{k}={v!r}' for k, v in self.mapping.items())})"

    def __reduce__(self) -> tuple[Any, ...]:
        return (_refines, (dict(self.mapping),))


def _refines(mapping: dict[str, Any]) -> Refines[Any]:
    return Refines(**mapping)


_CLAUSES: weakref.WeakKeyDictionary[type, Mapping[str, _ClassClause]] = weakref.WeakKeyDictionary()


def spec(**clauses: _ClassClause) -> Callable[[_C], _C]:
    """Give a class named class clauses, leaving the class as it is.

    >>> @spec(init=Init(lambda s: s.x == 0), small=Invariant(lambda s: s.x < 5))
    ... class Counter:
    ...     x: State[int]
    >>> list(clauses_of(Counter))
    ['init', 'small']

    The names identify clauses in a checker's report and in ``Model``.
    Nothing is added to the class, so a Protocol stays a Protocol whose
    members are the ones written in it.
    """
    for name, clause in clauses.items():
        if not isinstance(clause, _ClassClause):
            *kinds, last = (c.__name__ for c in _ClassClause.__subclasses__())
            raise TypeError(f"spec({name}=...) takes {', '.join(kinds)} or {last}, not {clause!r}")
    frozen = MappingProxyType(dict(clauses))

    def attach(cls: _C) -> _C:
        if not isinstance(cls, type):
            raise TypeError(f"@spec decorates a class, not {cls!r}")
        if cls in _CLAUSES:
            raise TypeError(f"@spec is applied to {cls.__qualname__} twice")
        _CLAUSES[cls] = frozen
        return cls

    return attach


def clauses_of(cls: type) -> Mapping[str, _ClassClause]:
    """The clauses ``@spec`` gave ``cls`` itself, by name; those of its bases are theirs.

    A decorator that replaces the class, as ``@dataclass(slots=True)`` does,
    goes under ``@spec``, so that ``@spec`` sees the class that is kept.
    """
    return _CLAUSES.get(cls, MappingProxyType({}))


# ---------------------------------------------------------------------------
# Expression primitives
# ---------------------------------------------------------------------------


def _declarative(name: str) -> NotImplementedError:
    return NotImplementedError(f"{name}() is a temporal-typing primitive; a checker reads it, Python does not run it")


def implies(antecedent: bool, consequent: bool) -> bool:
    """``antecedent => consequent``."""
    raise _declarative("implies")


def choose(domain: Iterable[_T], predicate: Callable[[_T], bool] | None = None) -> _T:
    """``CHOOSE x \\in domain : predicate(x)``: some fixed element, not a random one."""
    raise _declarative("choose")


def prime(value: _T) -> _T:
    """``value'``: the value in the next state."""
    raise _declarative("prime")


def unchanged(*values: Any) -> bool:
    """``UNCHANGED <<v1, v2, ...>>``."""
    raise _declarative("unchanged")


def enabled(action: Any) -> bool:
    """``ENABLED action``, of an action call such as ``s.acquire(p)``."""
    raise _declarative("enabled")


def always(formula: bool) -> bool:
    """``[]formula``."""
    raise _declarative("always")


def eventually(formula: bool) -> bool:
    """``<>formula``."""
    raise _declarative("eventually")


def leads_to(cause: bool, effect: bool) -> bool:
    """``cause ~> effect``."""
    raise _declarative("leads_to")


def weak_fairness(action: Any, *, on: Any = None) -> bool:
    """``WF_on(action)``, ``on`` being all variables when omitted."""
    raise _declarative("weak_fairness")


def strong_fairness(action: Any, *, on: Any = None) -> bool:
    """``SF_on(action)``, ``on`` being all variables when omitted."""
    raise _declarative("strong_fairness")


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelValue:
    """A TLA+ model value: equal only to itself. Subclass it for a sort."""

    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.isidentifier():
            raise TypeError(f"a model value's name is an identifier, not {self.name!r}")

    def __eq__(self, other: object) -> bool:
        return type(self) is type(other) and isinstance(other, ModelValue) and self.name == other.name

    def __hash__(self) -> int:
        return hash((type(self).__qualname__, self.name))

    def __str__(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name!r})"


class Symmetry(frozenset[_T_co]):
    """A set of model values whose permutations are symmetries (TLA+ ``SYMMETRY``)."""

    def __new__(cls, values: Iterable[_T_co] = ()) -> Symmetry[_T_co]:
        self = super().__new__(cls, values)
        for v in self:
            if not isinstance(v, ModelValue):
                raise TypeError(f"Symmetry holds model values, not {v!r}")
        return self

    def __repr__(self) -> str:
        if not self:
            return "Symmetry()"
        return f"Symmetry({{{', '.join(sorted(map(repr, self)))}}})"

    def __reduce__(self) -> tuple[Any, ...]:
        return (type(self), (tuple(self),))


def _empty() -> Mapping[Any, Any]:
    return MappingProxyType({})


@dataclass(frozen=True)
class Model:
    """A finite model of a specification: the Python form of a TLC ``.cfg``.

    - ``spec``: a class decorated with ``@spec`` or a function with a contract.
    - ``constants``: a value for each ``Constant``, by name.
    - ``domains``: a finite collection for each type that is quantified over
      (action parameters, function arguments, type variables), by the type:
      a class, a ``TypeVar``, a type alias such as ``Positive``, or ``int``.
    - ``actions``, ``invariants``, ``properties``: names to check, all when
      ``None``.
    - ``state_constraint``, ``action_constraint``: bound the search.
    - ``check_deadlock``: whether a state with no successor is an error.
    - ``by_contract``: functions with a contract whose calls in the action
      bodies the check takes by that contract, which it checks first.
    """

    spec: Any
    _: KW_ONLY
    constants: Mapping[str, Any] = field(default_factory=_empty)
    domains: Mapping[Any, Iterable[Any]] = field(default_factory=_empty)
    actions: Sequence[str] | None = None
    invariants: Sequence[str] | None = None
    properties: Sequence[str] | None = None
    state_constraint: Callable[..., bool] | None = None
    action_constraint: Callable[..., bool] | None = None
    check_deadlock: bool = True
    by_contract: Sequence[Callable[..., Any]] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.constants, Mapping) or not all(isinstance(k, str) for k in self.constants):
            raise TypeError(f"Model's constants map names to values, not {self.constants!r}")
        if not isinstance(self.domains, Mapping):
            raise TypeError(f"Model's domains map types to collections, not {self.domains!r}")
        for key, values in self.domains.items():
            if isinstance(key, str):
                raise TypeError(f"Model's domains are keyed by types, not by the name {key!r}")
            if isinstance(values, (str, bytes)) or not isinstance(values, Iterable):
                raise TypeError(f"the domain of {key!r} is a finite collection, not {values!r}")
        object.__setattr__(self, "constants", MappingProxyType(dict(self.constants)))
        object.__setattr__(self, "domains", MappingProxyType(dict(self.domains)))
        for attr in ("actions", "invariants", "properties"):
            names = getattr(self, attr)
            if names is None:
                continue
            if isinstance(names, str) or not all(isinstance(n, str) for n in names):
                raise TypeError(f"Model's {attr} is a sequence of names, not {names!r}")
            object.__setattr__(self, attr, tuple(names))
        for attr in ("state_constraint", "action_constraint"):
            value = getattr(self, attr)
            if value is not None and not callable(value):
                raise TypeError(f"Model's {attr} is a callable, not {value!r}")
        if not isinstance(self.check_deadlock, bool):
            raise TypeError(f"Model's check_deadlock is a bool, not {self.check_deadlock!r}")
        if isinstance(self.by_contract, str) or not all(callable(f) for f in self.by_contract):
            raise TypeError(f"Model's by_contract is a sequence of functions, not {self.by_contract!r}")
        object.__setattr__(self, "by_contract", tuple(self.by_contract))

    def __repr__(self) -> str:
        parts = [repr(self.spec)]
        for attr in ("constants", "domains"):
            if getattr(self, attr):
                parts.append(f"{attr}={dict(getattr(self, attr))!r}")
        for attr in ("actions", "invariants", "properties", "state_constraint", "action_constraint"):
            if getattr(self, attr) is not None:
                parts.append(f"{attr}={getattr(self, attr)!r}")
        if not self.check_deadlock:
            parts.append("check_deadlock=False")
        if self.by_contract:
            parts.append(f"by_contract={self.by_contract!r}")
        return f"Model({', '.join(parts)})"


__all__ = [
    "Action",
    "ActionInvariant",
    "Assume",
    "Constant",
    "Cover",
    "Ensures",
    "Fairness",
    "Ghost",
    "Init",
    "Invariant",
    "Model",
    "ModelValue",
    "Modifies",
    "Opaque",
    "Property",
    "Pure",
    "Refines",
    "Requires",
    "Role",
    "State",
    "Symmetry",
    "Where",
    "__version__",
    "always",
    "choose",
    "clauses_of",
    "enabled",
    "eventually",
    "implies",
    "leads_to",
    "prime",
    "spec",
    "strong_fairness",
    "unchanged",
    "weak_fairness",
]
