"""What the front-end gives a checker: the declarations, resolved and checked.

Expressions and bodies stay Python ``ast`` nodes, which a checker translates;
everything around them (names, types, levels, frames, domains, models) is
resolved here once, the same way for every checker.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

Severity = Literal["error", "warning"]

Code = Literal[
    "syntax-error",
    "unresolved-import",
    "duplicate-module",
    "unknown-name",
    "bad-binding",
    "bad-clause",
    "role-conflict",
    "level-error",
    "misplaced-clause",
    "duplicate-clause",
    "no-init",
    "no-actions",
    "no-transition",
    "missing-type",
    "missing-domain",
    "unbound-constant",
    "vacuous",
    "bad-domain",
    "bad-model",
    "unsupported",
    "bad-write",
    "missing-mapping",
    "bad-arity",
    "unannotated-mutator",
    "symmetry-dropped",
    "unused-domain",
    "unread-body",
]
"""Every diagnostic code, in the order of checker.md §9."""

WARNINGS: frozenset[Code] = frozenset({"unannotated-mutator", "symmetry-dropped", "unused-domain", "unread-body"})
"""The codes that are warnings; every other code is an error."""


@dataclass(frozen=True, order=True)
class Location:
    """A place in a source file; lines and columns count from 1."""

    path: str
    line: int
    column: int

    def __str__(self) -> str:
        return f"{self.path}:{self.line}:{self.column}"


@dataclass(frozen=True)
class Diagnostic:
    """Something wrong with a declaration: an error stops a check, a warning does not."""

    location: Location
    code: Code
    message: str
    severity: Severity = "error"

    def __str__(self) -> str:
        return f"{self.location}: {self.severity}[{self.code}]: {self.message}"


# ---------------------------------------------------------------------------
# Values a model gives
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelValueRef:
    """A model value, ``Proc("p1")``, of the sort ``Proc`` names."""

    sort: str
    name: str

    def __repr__(self) -> str:
        return f"{self.sort.rpartition('.')[2]}({self.name!r})"


class SymmetrySet(frozenset[ModelValueRef]):
    """A ``Symmetry(...)`` set of model values."""

    def __repr__(self) -> str:
        return f"Symmetry({{{', '.join(sorted(map(repr, self)))}}})" if self else "Symmetry()"


@dataclass(frozen=True)
class FunctionValue:
    """A ``dict`` value: a finite function, hashable, in insertion order."""

    items: tuple[tuple[object, object], ...]

    def __repr__(self) -> str:
        return "{" + ", ".join(f"{k!r}: {v!r}" for k, v in self.items) + "}"


Value = object
"""An int, bool, str, None, tuple, frozenset, range, FunctionValue, ModelValueRef or SymmetrySet."""


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

TypeKind = Literal[
    "int", "bool", "str", "none", "seq", "tuple", "set", "dict", "union", "literal", "enum", "sort", "typevar", "class"
]


ARITY: Mapping[str, int] = MappingProxyType(
    {"seq": 1, "set": 1, "dict": 2, "int": 0, "bool": 0, "str": 0, "none": 0, "literal": 0, "enum": 0, "sort": 0, "typevar": 0}
)
"""How many type arguments a type of each kind has; a ``tuple``, ``union`` or ``class`` has its own count."""


@dataclass(frozen=True)
class Predicate:
    """A predicate as written: a lambda, or a module-level function."""

    node: ast.Lambda | ast.FunctionDef
    params: tuple[str, ...]
    description: str | None
    location: Location
    module: str

    @property
    def body(self) -> ast.expr | list[ast.stmt]:
        """The lambda's expression, or the function's statements."""
        return self.node.body


@dataclass(frozen=True)
class TypeRef:
    """A declared type, its ``Where`` clauses, and the alias it was written as.

    ``kind`` is one of: ``int``, ``bool``, ``str``, ``none``, ``seq``
    (``tuple[T, ...]``, ``list[T]``), ``tuple`` (``tuple[A, B]``), ``set``
    (``frozenset``, ``set``), ``dict``, ``union`` (``Optional`` too),
    ``literal``, ``enum``, ``sort`` (a ``ModelValue`` subclass),
    ``typevar`` and ``class`` (any other class).
    """

    kind: TypeKind
    args: tuple[TypeRef, ...] = ()
    name: str | None = None
    values: tuple[object, ...] = ()
    wheres: tuple[Predicate, ...] = field(default=(), compare=False)
    aliases: tuple[str, ...] = field(default=(), compare=False)

    def __post_init__(self) -> None:
        want = ARITY.get(self.kind)
        if want is not None and len(self.args) != want:
            raise ValueError(f"a {self.kind} type has {want} type arguments, not {len(self.args)}")
        if self.kind == "union" and len(self.args) < 2:
            raise ValueError("a union has two members or more")

    def bare(self) -> TypeRef:
        """The type without its ``Where`` clauses and alias."""
        return TypeRef(self.kind, self.args, self.name, self.values)

    def __str__(self) -> str:
        if self.aliases:
            return self.aliases[0].rpartition(".")[2]
        if self.kind in ("int", "bool", "str"):
            return self.kind
        if self.kind == "none":
            return "None"
        if self.kind == "seq":
            return f"tuple[{self.args[0]}, ...]"
        if self.kind == "tuple":
            return f"tuple[{', '.join(map(str, self.args))}]"
        if self.kind == "set":
            return f"frozenset[{self.args[0]}]"
        if self.kind == "dict":
            return f"dict[{self.args[0]}, {self.args[1]}]"
        if self.kind == "union":
            return " | ".join(map(str, self.args))
        if self.kind == "literal":
            return f"Literal[{', '.join(map(repr, self.values))}]"
        return (self.name or "?").rpartition(".")[2]


# ---------------------------------------------------------------------------
# Declarations
# ---------------------------------------------------------------------------

FieldRole = Literal["constant", "state", "ghost"]

ClauseKind = Literal["Assume", "Init", "Invariant", "ActionInvariant", "Property", "Fairness", "Cover"]


@dataclass(frozen=True)
class Clause:
    """A named clause of ``@spec``."""

    kind: ClauseKind
    name: str
    predicate: Predicate


@dataclass(frozen=True)
class Field:
    """A ``Constant``, ``State`` or ``Ghost`` field."""

    name: str
    role: FieldRole
    type: TypeRef
    location: Location
    has_default: bool = False
    default: Value = None


@dataclass(frozen=True)
class Param:
    name: str
    type: TypeRef
    location: Location


@dataclass(frozen=True)
class Action:
    """An action: its guard, transition, obligations and frame.

    ``body`` is ``None`` when the method's body is ``...``. ``frame`` is the
    variables the action may change, by semantics.md §5's rule.
    ``opaque_calls`` are the opaque functions its body calls, directly or
    through the methods it calls.
    """

    name: str
    params: tuple[Param, ...]
    returns: TypeRef
    requires: tuple[Predicate, ...]
    predicate: Predicate | None
    ensures: tuple[Predicate, ...]
    modifies: tuple[str, ...] | None
    body: tuple[ast.stmt, ...] | None
    frame: tuple[str, ...]
    node: ast.FunctionDef
    location: Location
    module: str
    opaque_calls: tuple[Contract, ...] = ()


@dataclass(frozen=True)
class Operator:
    """A ``Pure`` method, property or helper method a predicate or body may use."""

    name: str
    params: tuple[Param, ...]
    returns: TypeRef | None
    node: ast.FunctionDef
    is_property: bool
    is_pure: bool
    location: Location
    module: str


@dataclass(frozen=True)
class Refinement:
    """``-> Refines[target]``: each of the target's constants and variables, as an expression."""

    name: str
    target: str
    mapping: Mapping[str, ast.expr]
    location: Location
    module: str


@dataclass(frozen=True)
class Spec:
    """A specification class, its bases' declarations merged in."""

    name: str
    qualname: str
    module: str
    is_protocol: bool
    constants: Mapping[str, Field]
    variables: Mapping[str, Field]
    clauses: Mapping[str, Clause]
    actions: Mapping[str, Action]
    operators: Mapping[str, Operator]
    refinements: Mapping[str, Refinement]
    location: Location

    def clauses_of(self, kind: ClauseKind) -> tuple[Clause, ...]:
        return tuple(c for c in self.clauses.values() if c.kind == kind)


@dataclass(frozen=True)
class Contract:
    """A module-level function with ``Requires``, ``Ensures`` or ``Opaque``.

    An ``opaque`` one's body is not read: its contract is trusted. It is
    opaque if marked ``Opaque()``; if marked ``Opaque(f)``, where
    ``stands_for`` is ``f``'s qualified name, a function of a module the
    front-end does not read; or if an action of another module calls it and
    its body is not one a checker reads, which ``unread`` says why.
    """

    name: str
    qualname: str
    module: str
    params: tuple[Param, ...]
    returns: TypeRef
    requires: tuple[Predicate, ...]
    ensures: tuple[Predicate, ...]
    node: ast.FunctionDef
    location: Location
    opaque: bool = False
    stands_for: str | None = None
    unread: str | None = None


@dataclass(frozen=True)
class ContractCall:
    """A function whose calls in a model's action bodies its contract stands for (semantics.md §9).

    ``domains`` gives each of its parameters, and its result as ``"return"``,
    the model's collection, before ``Where`` narrows it.
    """

    contract: Contract
    domains: Mapping[str, tuple[Value, ...]]


@dataclass(frozen=True)
class Model:
    """A ``Model``, everything resolved: what a checker checks.

    ``domains`` gives each quantified parameter (``"action.param"`` or the
    contract's ``"param"``) its collection, before ``Where`` narrows it.
    ``symmetry`` names the constants whose ``Symmetry`` the check may use,
    and ``dropped_symmetry`` those it may not. ``by_contract`` holds the
    functions whose calls in the action bodies are taken by their contract,
    in the order the model names them. ``spec`` is None only for a
    model whose specification could not be read, which has errors.
    """

    name: str
    qualname: str
    spec: Spec | Contract | None
    constants: Mapping[str, Value]
    domains: Mapping[str, tuple[Value, ...]]
    actions: tuple[str, ...]
    invariants: tuple[str, ...]
    properties: tuple[str, ...]
    state_constraint: Predicate | None
    action_constraint: Predicate | None
    check_deadlock: bool
    symmetry: tuple[str, ...]
    dropped_symmetry: tuple[str, ...]
    location: Location
    sources: tuple[str, ...] = ()
    """The files the model is read from: its own and every local module it imports."""
    by_contract: tuple[ContractCall, ...] = ()
