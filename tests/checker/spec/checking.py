"""Equivalent Python tests for manyan/tests/spec/checking.

Covers counter, deadlock, nondeterminism, init_duplicates, no_initial (vacuous),
invariant_init, invariant_trace, constant_invariant, state_constraint and
constraint_outside_initial / constraint_outside_invariant, action_constraint and
action_constraint_outside_property, enabled / enabled_primed_allow /
enabled_primed_disallow / enabled_primed_timer, forall_action, if_action,
implies_action, primed_expressions, unchanged_tuple, property_box_false,
implied_init, and symmetry.

Expected:
    counter_pass: PASS
    deadlock_fail: FAIL deadlock
    nondeterminism_pass: PASS
    init_duplicates_pass: PASS
    no_initial_vacuous: ERROR vacuous
    invariant_init_fail: FAIL invariant small
    invariant_trace_fail: FAIL invariant small
    constant_invariant_pass: PASS
    constant_invariant_fail: FAIL invariant ok
    constraint_pass: PASS
    constraint_outside_initial_fail: FAIL invariant no_nine
    constraint_outside_invariant_fail: FAIL invariant safe
    action_constraint_pass: PASS
    action_constraint_outside_property_fail: FAIL action-invariant no_seven
    enabled_basic_pass: PASS
    enabled_primed_allow_pass: PASS
    enabled_primed_disallow_fail: FAIL deadlock
    enabled_primed_timer_pass: PASS
    forall_action_pass: PASS
    if_action_pass: PASS
    implies_action_pass: PASS
    primed_expressions_pass: PASS
    unchanged_tuple_pass: PASS
    property_box_false_fail: FAIL property never
    implied_init_pass: PASS
    implied_init_fail: FAIL property starts_one
    symmetry_basic_pass: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    ActionInvariant,
    Constant,
    Init,
    Invariant,
    Model,
    ModelValue,
    Modifies,
    Property,
    State,
    Symmetry,
    always,
    enabled,
    implies,
    prime,
    spec,
    unchanged,
)


# -- counter & deadlock -----------------------------------------------------


@spec(bounded=Invariant(lambda s: 0 <= s.x <= 3))
@dataclass
class Counter:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x < 3:
            self.x += 1
        else:
            raise ValueError("stopped")


counter_pass = Model(Counter, check_deadlock=False)
deadlock_fail = Model(Counter, check_deadlock=True)


# -- nondeterminism & init_duplicates ---------------------------------------


@spec(
    init=Init(lambda s: s.x in (0, 1, 1, 2)),
    bounded=Invariant(lambda s: 0 <= s.x <= 3),
)
@dataclass
class Nondet:
    x: State[int]

    def pick(self, v: int) -> Annotated[None, Action(lambda s, v: prime(s.x) == v)]:
        ...


nondeterminism_pass = Model(Nondet, domains={int: [0, 1, 2, 3]})
init_duplicates_pass = Model(Nondet, domains={int: [0, 1, 2]})


# -- no_initial (vacuous) ---------------------------------------------------


@spec(init=Init(lambda s: s.x in (1, 2, 3) and s.x > 5))
@dataclass
class NoInitial:
    x: State[int]

    def stay(self) -> Annotated[None, Action(lambda s: unchanged(s.x))]:
        ...


no_initial_vacuous = Model(NoInitial)


# -- invariant_init, invariant_trace, constant_invariant --------------------


@spec(
    init=Init(lambda s: s.x == 5),
    small=Invariant(lambda s: s.x < 3),
)
@dataclass
class InvInit:
    x: State[int]

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(small=Invariant(lambda s: s.x < 3))
@dataclass
class InvTrace:
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x < 5:
            self.x += 1


@spec(ok=Invariant(lambda s: s.k > 0))
@dataclass
class ConstInv:
    k: Constant[int]
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


invariant_init_fail = Model(InvInit)
invariant_trace_fail = Model(InvTrace, check_deadlock=False)
constant_invariant_pass = Model(ConstInv, constants={"k": 1})
constant_invariant_fail = Model(ConstInv, constants={"k": 0})


# -- state_constraint & constraint_outside_* --------------------------------


@spec(bounded=Invariant(lambda s: s.x <= 4))
@dataclass
class UnboundedInc:
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.x += 1


constraint_pass = Model(UnboundedInc, state_constraint=lambda s: s.x < 4)


@spec(
    init=Init(lambda s: s.x in (0, 9)),
    no_nine=Invariant(lambda s: s.x != 9),
)
@dataclass
class ConstraintOutsideInit:
    x: State[int]

    def inc(self) -> Annotated[None, Action()]:
        if self.x < 3:
            self.x += 1


constraint_outside_initial_fail = Model(
    ConstraintOutsideInit,
    state_constraint=lambda s: s.x != 9,
    check_deadlock=False,
)


@spec(safe=Invariant(lambda s: implies(s.x == 9, s.y < 3)))
@dataclass
class ConstraintOutsideInv:
    x: State[int] = 0
    y: State[int] = 0

    def inc_x(self) -> Annotated[None, Action()]:
        if self.x >= 4:
            raise ValueError("max")
        self.x += 1

    def inc_y(self) -> Annotated[None, Action()]:
        if self.y >= 4:
            raise ValueError("max")
        self.y += 1

    def jump(self) -> Annotated[None, Action()]:
        self.x = 9
        self.y = self.y % 4


constraint_outside_invariant_fail = Model(
    ConstraintOutsideInv,
    state_constraint=lambda s: s.x != 9,
    check_deadlock=False,
)


# -- action_constraint & action_constraint_outside_property -----------------


@spec(bounded=Invariant(lambda s: s.x <= 5))
@dataclass
class ActionConstrained:
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.x += 1


action_constraint_pass = Model(
    ActionConstrained,
    action_constraint=lambda s: prime(s.x) <= 4,
    check_deadlock=False,
)


@spec(no_seven=ActionInvariant(lambda s: prime(s.y) != 7))
@dataclass
class ActionConstraintOutsideProp:
    x: State[int] = 0
    y: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x >= 4:
            raise ValueError("max")
        self.x += 1

    def jump(self) -> Annotated[None, Action()]:
        self.x = 9
        self.y = 7


action_constraint_outside_property_fail = Model(
    ActionConstraintOutsideProp,
    action_constraint=lambda s: prime(s.x) != 9,
    check_deadlock=False,
)


# -- enabled & prime(enabled(...)) ------------------------------------------


@spec(
    check_en=Invariant(lambda s: enabled(s.inc()) == (s.x < 2)),
)
@dataclass
class EnabledBasic:
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x >= 2:
            raise ValueError("done")
        self.x += 1


enabled_basic_pass = Model(EnabledBasic, check_deadlock=False)


@spec()
@dataclass
class EnabledPrimedAllow:
    x: State[int] = 0

    def target(self) -> Annotated[None, Action(lambda s: s.x == 1 and prime(s.x) == 2)]:
        ...

    def step(self) -> Annotated[None, Action(lambda s: prime(s.x) == 1 and prime(enabled(s.target())))]:
        ...


enabled_primed_allow_pass = Model(EnabledPrimedAllow, actions=["step"])


@spec()
@dataclass
class EnabledPrimedDisallow:
    x: State[int] = 0

    def target(self) -> Annotated[None, Action(lambda s: s.x == 0 and prime(s.x) == 0)]:
        ...

    def step(self) -> Annotated[None, Action(lambda s: prime(s.x) == 1 and prime(enabled(s.target())))]:
        ...


enabled_primed_disallow_fail = Model(EnabledPrimedDisallow, actions=["step"], check_deadlock=True)


@spec(
    idle_zero=Invariant(lambda s: implies(s.phase in ("idle", "done", "cancelled"), s.t == 0)),
    pending_bound=Invariant(lambda s: implies(s.phase == "pending", s.t <= s.now)),
    non_neg=Invariant(lambda s: s.t >= 0),
)
@dataclass
class EnabledPrimedTimer:
    phase: State[str] = "idle"
    now: State[int] = 0
    t: State[int] = 0

    def respond_cond(self) -> Annotated[
        None,
        Action(lambda s: s.phase == "pending" and prime(s.phase) == "done" and unchanged(s.now)),
        Modifies("phase", "t"),
    ]:
        ...

    def request(self) -> Annotated[
        None,
        Action(
            lambda s: s.phase == "idle"
            and prime(s.phase) == "pending"
            and unchanged(s.now)
            and prime(s.t) == (0 if not prime(enabled(s.respond_cond())) else s.t)
        ),
    ]:
        ...

    def respond(self) -> Annotated[
        None,
        Action(
            lambda s: s.phase == "pending"
            and prime(s.phase) == "done"
            and unchanged(s.now)
            and prime(s.t) == 0
        ),
    ]:
        ...

    def cancel(self) -> Annotated[
        None,
        Action(
            lambda s: s.phase == "pending"
            and prime(s.phase) == "cancelled"
            and unchanged(s.now)
            and prime(s.t) == (0 if not prime(enabled(s.respond_cond())) else s.t)
        ),
    ]:
        ...

    def tick(self) -> Annotated[
        None,
        Action(
            lambda s: s.now < 3
            and prime(s.now) == s.now + 1
            and unchanged(s.phase)
            and prime(s.t) == (0 if not prime(enabled(s.respond_cond())) else s.t + 1)
        ),
    ]:
        ...


enabled_primed_timer_pass = Model(
    EnabledPrimedTimer,
    actions=["request", "respond", "cancel", "tick"],
    check_deadlock=False,
)


# -- forall_action, if_action, implies_action, primed_expressions, unchanged -


@spec(ok=Invariant(lambda s: s.x in (0, 1, 2)))
@dataclass
class ForallAction:
    x: State[int] = 0

    def step(self) -> Annotated[
        None,
        Action(lambda s: s.x < 2 and all(s.x + k >= k for k in (0, 1)) and prime(s.x) == s.x + 1),
    ]:
        ...


forall_action_pass = Model(ForallAction, check_deadlock=False)


@spec(ok=Invariant(lambda s: s.x in (0, 1, 2)))
@dataclass
class IfAction:
    x: State[int] = 0

    def step(self) -> Annotated[
        None,
        Action(lambda s: (prime(s.x) == s.x + 1) if s.x < 2 else (prime(s.x) == 0)),
    ]:
        ...


if_action_pass = Model(IfAction)


@spec(ok=Invariant(lambda s: 0 <= s.x <= 2))
@dataclass
class ImpliesAction:
    x: State[int] = 0

    def step(self) -> Annotated[
        None,
        Action(
            lambda s: prime(s.x) in (0, 1, 2)
            and implies(s.x == 0, prime(s.x) == 1)
            and implies(s.x == 1, prime(s.x) == 2)
            and implies(s.x == 2, prime(s.x) == 0)
        ),
    ]:
        ...


implies_action_pass = Model(ImpliesAction)


@spec(
    sum_ok=Invariant(lambda s: s.x + s.y == 4),
    sum_step=ActionInvariant(lambda s: prime(s.x + s.y) == s.x + s.y),
)
@dataclass
class PrimedExpressions:
    x: State[int] = 0
    y: State[int] = 4

    def shift(self) -> Annotated[None, Action()]:
        if self.y > 0:
            self.x += 1
            self.y -= 1
        else:
            self.x = 0
            self.y = 4


primed_expressions_pass = Model(PrimedExpressions)


@spec(stay=Invariant(lambda s: s.a == 1 and s.b == 2))
@dataclass
class UnchangedTuple:
    a: State[int] = 1
    b: State[int] = 2
    c: State[int] = 0

    def flip(self) -> Annotated[
        None,
        Action(lambda s: prime(s.c) == 1 - s.c and unchanged(s.a, s.b)),
        Modifies("c"),
    ]:
        self.c = 1 - self.c


unchanged_tuple_pass = Model(UnchangedTuple)


# -- property_box_false & implied_init --------------------------------------


@spec(never=Property(lambda s: always(False)))
@dataclass
class PropBoxFalse:
    s: State[int] = 1

    def stay(self) -> Annotated[None, Action()]:
        pass


property_box_false_fail = Model(PropBoxFalse)


@spec(
    init=Init(lambda s: s.x in (0, 1)),
    lt_five=Property(lambda s: s.x < 5),
    starts_one=Property(lambda s: s.x == 1),
)
@dataclass
class ImpliedInit:
    x: State[int]

    def flip(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x


implied_init_pass = Model(ImpliedInit, properties=["lt_five"])
implied_init_fail = Model(ImpliedInit, properties=["starts_one"])


# -- symmetry ---------------------------------------------------------------


class Worker(ModelValue):
    pass


WORKERS = frozenset({Worker("w1"), Worker("w2"), Worker("w3")})


@spec(valid=Invariant(lambda s: s.active <= s.workers))
@dataclass
class SymSpec:
    workers: Constant[frozenset[Worker]]
    active: State[frozenset[Worker]] = frozenset()

    def join(self, w: Worker) -> Annotated[None, Action()]:
        self.active = self.active | frozenset({w})

    def leave(self, w: Worker) -> Annotated[None, Action()]:
        self.active = self.active - frozenset({w})


symmetry_basic_pass = Model(
    SymSpec,
    constants={"workers": Symmetry(WORKERS)},
    domains={Worker: WORKERS},
)
