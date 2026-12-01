"""Equivalent Python tests for manyan/tests/spec/config.

Covers constants binding, missing_constant, undeclared_constant,
undefined_invariant, undefined_property, undefined_action, no_deadlock,
no_actions, invariant_not_state, model_value_set, bad_symmetry,
bad_constant_type, and property selection.

Expected:
    constants_bound_pass: PASS
    missing_constant_err: ERROR unbound-constant
    undeclared_constant_err: ERROR unknown-name
    undefined_invariant_err: ERROR unknown-name
    undefined_property_err: ERROR unknown-name
    undefined_action_err: ERROR unknown-name
    no_deadlock_pass: PASS
    no_actions_err: ERROR no-actions
    invariant_not_state_err: ERROR level-error
    model_value_set_pass: PASS
    bad_symmetry_err: ERROR bad-domain
    bad_constant_type_err: ERROR bad-domain
    properties_selected_pass: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    Constant,
    Fairness,
    Invariant,
    Model,
    ModelValue,
    Property,
    State,
    Symmetry,
    always,
    eventually,
    spec,
    weak_fairness,
)


@spec(
    bounded=Invariant(lambda s: 0 <= s.x <= s.limit),
    fair=Fairness(lambda s: weak_fairness(s.inc())),
    reaches_limit=Property(lambda s: eventually(s.x == s.limit)),
    impossible=Property(lambda s: always(s.x == 0)),
)
@dataclass
class Configurable:
    limit: Constant[int]
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x >= self.limit:
            raise ValueError("done")
        self.x += 1


constants_bound_pass = Model(
    Configurable,
    constants={"limit": 3},
    properties=["reaches_limit"],
    check_deadlock=False,
)
missing_constant_err = Model(Configurable, properties=[])
undeclared_constant_err = Model(Configurable, constants={"limit": 3, "extra": 1}, properties=[])
undefined_invariant_err = Model(Configurable, constants={"limit": 3}, invariants=["missing"], properties=[])
undefined_property_err = Model(Configurable, constants={"limit": 3}, properties=["missing"])
undefined_action_err = Model(Configurable, constants={"limit": 3}, actions=["inc", "missing"], properties=[])
no_deadlock_pass = Model(Configurable, constants={"limit": 2}, properties=[], check_deadlock=False)
no_actions_err = Model(Configurable, constants={"limit": 2}, actions=[], properties=[])
bad_constant_type_err = Model(Configurable, constants={"limit": "three"}, properties=[])
properties_selected_pass = Model(
    Configurable,
    constants={"limit": 2},
    properties=["reaches_limit"],
    check_deadlock=False,
)


@spec(always_pos=Invariant(lambda s: always(s.x >= 0)))
@dataclass
class TemporalInv:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


invariant_not_state_err = Model(TemporalInv)


class Elem(ModelValue):
    pass


ELEMS = frozenset({Elem("e1"), Elem("e2")})


@spec(ok=Invariant(lambda s: s.cur is None or s.cur in s.elems))
@dataclass
class MvSetSpec:
    elems: Constant[frozenset[Elem]] = ELEMS
    cur: State[Elem | None] = None

    def pick(self, e: Elem) -> Annotated[None, Action()]:
        self.cur = e


model_value_set_pass = Model(
    MvSetSpec,
    constants={"elems": Symmetry(ELEMS)},
    domains={Elem: ELEMS},
)
bad_symmetry_err = Model(
    MvSetSpec,
    constants={"elems": Symmetry({1, 2})},
    domains={Elem: ELEMS},
)
