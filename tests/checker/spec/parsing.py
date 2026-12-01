"""Equivalent Python tests for manyan/tests/spec/parsing.

Covers arity errors, assume_level (state variable and Pure method in Assume),
level errors (prime in invariant, temporal in invariant/action), undefined
names, duplicate clauses, misplaced fairness, and prime_apply (indexing a
primed sequence or dict).

Expected:
    bad_arity_err: ERROR bad-arity
    assume_state_level_err: ERROR level-error
    assume_pure_method_level_err: ERROR level-error
    prime_in_inv_err: ERROR level-error
    temporal_in_inv_err: ERROR level-error
    temporal_in_action_err: ERROR level-error
    undefined_name_err: ERROR unknown-name
    duplicate_clause_err: ERROR duplicate-clause
    misplaced_fairness_err: ERROR misplaced-clause
    prime_apply_pass: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    ActionInvariant,
    Assume,
    Constant,
    Init,
    Invariant,
    Model,
    Property,
    Pure,
    State,
    always,
    eventually,
    prime,
    spec,
    weak_fairness,
)


def add_two(a: int, b: int) -> Pure[int]:
    return a + b


@spec(ok=Invariant(lambda s: add_two(s.x) > 0))  # type: ignore[call-arg]
@dataclass
class BadArity:
    x: State[int] = 1

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(bad=Assume(lambda s: s.x >= 0))
@dataclass
class AssumeState:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(bad=Assume(lambda s: s.val() in s.nodes))
@dataclass
class AssumePureMethod:
    nodes: Constant[frozenset[int]] = frozenset({1, 2})
    x: State[int] = 0

    def val(self) -> Pure[int]:
        return 2

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(bad=Invariant(lambda s: prime(s.x) >= 0))
@dataclass
class PrimeInInv:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(bad=Invariant(lambda s: eventually(s.x == 0)))
@dataclass
class TemporalInInv:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec()
@dataclass
class TemporalInAction:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action(lambda s: always(s.x == 0))]:
        ...


@spec(bad=Invariant(lambda s: s.missing == 0))  # type: ignore[attr-defined]
@dataclass
class UndefName:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(dup=Invariant(lambda s: s.x == 0))
@spec(dup=Invariant(lambda s: s.x >= 0))
@dataclass
class DupClause:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(bad=Property(lambda s: weak_fairness(s.stay())))
@dataclass
class MisplacedFairness:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    init=Init(lambda s: s.xs == (1, 2) and s.d == {"a": 1}),
    step_ok=ActionInvariant(lambda s: prime(s.xs)[0] in (1, 2) and prime(s.d)["a"] in (1, 2)),
)
@dataclass
class PrimeApply:
    xs: State[tuple[int, ...]]
    d: State[dict[str, int]]

    def swap(self) -> Annotated[None, Action()]:
        self.xs = (self.xs[1], self.xs[0])
        self.d["a"] = self.xs[0]


bad_arity_err = Model(BadArity)
assume_state_level_err = Model(AssumeState)
assume_pure_method_level_err = Model(AssumePureMethod)
prime_in_inv_err = Model(PrimeInInv)
temporal_in_inv_err = Model(TemporalInInv)
temporal_in_action_err = Model(TemporalInAction)
undefined_name_err = Model(UndefName)
duplicate_clause_err = Model(DupClause)
misplaced_fairness_err = Model(MisplacedFairness)
prime_apply_pass = Model(PrimeApply)
