"""What each name ``temporal_typing`` exports is, to the front-end.

The one table the front-end reads library names from. Every name in
``temporal_typing.__all__`` is in exactly one group here, which
``tests/test_architecture.py`` checks; a name added to the library and not
here fails it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from enum import IntEnum
from types import MappingProxyType
from typing import Literal, TypeGuard

import temporal_typing

from .ir import ClauseKind, FieldRole


class Level(IntEnum):
    """What an expression is about (semantics.md §2): each level reads all below it."""

    CONSTANT = 0
    STATE = 1
    ACTION = 2
    TEMPORAL = 3

    @property
    def about(self) -> str:
        return ("the constants", "one state", "a step", "a behaviour")[self]


RoleName = Literal[FieldRole, "pure"]

ROLES: Mapping[str, RoleName] = MappingProxyType({"Constant": "constant", "State": "state", "Ghost": "ghost", "Pure": "pure"})
"""The roles a type takes, and the name of each."""

CLAUSES: Mapping[ClauseKind, Level] = MappingProxyType(
    {
        "Assume": Level.CONSTANT,
        "Init": Level.STATE,
        "Invariant": Level.STATE,
        "ActionInvariant": Level.ACTION,
        "Property": Level.TEMPORAL,
        "Fairness": Level.TEMPORAL,
        "Cover": Level.STATE,
    }
)
"""The class clauses of ``@spec``, and the level each is about."""

METHOD_CLAUSES = frozenset({"Action", "Requires", "Ensures", "Modifies", "Opaque"})
"""The clauses of a method or a function, in its return annotation: ``Opaque`` is a function's only."""

FUNCTION_CLAUSES = frozenset({"Requires", "Ensures", "Opaque"})
"""The clauses of a module-level function: any of them makes it a contract."""

TYPE_CLAUSES = frozenset({"Where"})
"""The clause of a type, in ``Annotated``."""

TEMPORAL_PRIMITIVES = MappingProxyType({"always": 1, "eventually": 1, "leads_to": 2})
"""The temporal operators, and how many formulas each takes."""

FAIRNESS_PRIMITIVES = frozenset({"weak_fairness", "strong_fairness"})
"""The operators of a ``Fairness`` clause."""

STEP_PRIMITIVES = frozenset({"prime", "unchanged", "enabled", "implies", "choose"})
"""The other operators of a predicate."""

MODELS = frozenset({"Model", "ModelValue", "Symmetry"})
"""What a model is made of."""

DECLARING = frozenset({"spec", "Refines"})
"""What marks a class as a specification or a method as a refinement."""

RUNTIME = frozenset({"clauses_of", "Role", "__version__"})
"""What exists for Python at runtime, and a checker never reads."""

MODEL_FIELDS = tuple(f.name for f in dataclasses.fields(temporal_typing.Model) if f.name != "spec")
"""The keywords ``Model`` takes, in its order."""

ANY_CLAUSE = frozenset(CLAUSES) | METHOD_CLAUSES | TYPE_CLAUSES


def is_clause_kind(name: str) -> TypeGuard[ClauseKind]:
    """Whether ``name`` is a class clause of ``@spec``."""
    return name in CLAUSES


def clause_list() -> str:
    """The class clauses, as a message names them: ``Assume, Init, ... or Fairness``."""
    *rest, last = CLAUSES
    return f"{', '.join(rest)} or {last}"
