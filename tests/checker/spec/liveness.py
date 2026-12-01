"""Equivalent Python tests for manyan/tests/spec/liveness.

Covers always_property, action_property, wf_holds, no_fairness, partial_fairness,
weak_fails, strong_fairness, sf_refine, leads_to, infinitely_often,
eventually_always, cycle, self_loop, back_into_root, nested_leadsto,
if_temporal, forall_fairness, fairness_implies, tautology,
counter_example_weak_disabled, counter_example_strong_disabled,
counter_example_nested_box, scc_resize, enabled_primed, instance_fairness,
instance_tableau, and symmetry with liveness.

Expected:
    always_property_fail: FAIL property bounded
    action_property_fail: FAIL action-invariant increasing
    wf_holds_pass: PASS
    no_fairness_fail: FAIL property done
    partial_fairness_fail: FAIL property done
    weak_fails: FAIL property finished
    strong_fairness_pass: PASS
    sf_refine_fail: FAIL property fired
    leads_to_pass: PASS
    leads_to_fail: FAIL property reaches
    infinitely_often_pass: PASS
    eventually_always_pass: PASS
    eventually_always_fail: FAIL property unsettled
    cycle_fail: FAIL property reach
    self_loop_fail: FAIL property reaches2
    back_into_root_fail: FAIL property p
    nested_leadsto_fail: FAIL property prop
    if_temporal_pass: PASS
    if_temporal_fail: FAIL property fails
    forall_fairness_pass: PASS
    fairness_implies_pass: PASS
    fairness_implies_false_fail: FAIL property two
    tautology_pass: PASS
    weak_disabled_fail: FAIL property p
    strong_disabled_fail: FAIL property p
    nested_box_fail: FAIL property p
    scc_resize_fail: FAIL property prop
    enabled_primed_liveness_pass: PASS
    instance_fairness_pass: PASS
    instance_fairness_fail: FAIL refinement fair
    instance_tableau_fail: FAIL refinement always_one
    symmetry_liveness_pass: PASS (warns symmetry-dropped)
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    ActionInvariant,
    Constant,
    Fairness,
    Init,
    Invariant,
    Model,
    ModelValue,
    Property,
    Refines,
    State,
    Symmetry,
    always,
    enabled,
    eventually,
    implies,
    leads_to,
    prime,
    spec,
    strong_fairness,
    weak_fairness,
)


# -- always_property & action_property --------------------------------------


@spec(
    bounded=Property(lambda s: always(s.x < 3)),
    increasing=ActionInvariant(lambda s: prime(s.x) >= s.x),
)
@dataclass
class UpDown:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 4


always_property_fail = Model(UpDown, invariants=[], properties=["bounded"])
action_property_fail = Model(UpDown, invariants=["increasing"], properties=[])


# -- wf_holds & no_fairness -------------------------------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.inc())),
    done=Property(lambda s: eventually(s.x == 3)),
)
@dataclass
class FairInc:
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x >= 3:
            raise ValueError("done")
        self.x += 1


@spec(done=Property(lambda s: eventually(s.x == 3)))
@dataclass
class UnfairInc:
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x >= 3:
            raise ValueError("done")
        self.x += 1


wf_holds_pass = Model(FairInc, check_deadlock=False)
no_fairness_fail = Model(UnfairInc, check_deadlock=False)


# -- partial_fairness -------------------------------------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step_a())),
    done=Property(lambda s: eventually(s.x == 2)),
)
@dataclass
class PartialFair:
    x: State[int] = 0

    def step_a(self) -> Annotated[None, Action()]:
        if self.x != 0:
            raise ValueError("only from 0")
        self.x = 1

    def step_b(self) -> Annotated[None, Action()]:
        if self.x != 1:
            raise ValueError("only from 1")
        self.x = 2


partial_fairness_fail = Model(PartialFair, check_deadlock=False)


# -- weak_fails vs strong_fairness ------------------------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.toggle()) and weak_fairness(s.finish())),
    finished=Property(lambda s: eventually(s.y == 1)),
)
@dataclass
class WeakToggle:
    x: State[int] = 0
    y: State[int] = 0

    def toggle(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x

    def finish(self) -> Annotated[None, Action()]:
        if self.x != 1 or self.y != 0:
            raise ValueError("not ready")
        self.y = 1


@spec(
    fair=Fairness(lambda s: weak_fairness(s.toggle()) and strong_fairness(s.finish())),
    finished=Property(lambda s: eventually(s.y == 1)),
)
@dataclass
class StrongToggle:
    x: State[int] = 0
    y: State[int] = 0

    def toggle(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x

    def finish(self) -> Annotated[None, Action()]:
        if self.x != 1 or self.y != 0:
            raise ValueError("not ready")
        self.y = 1


weak_fails = Model(WeakToggle)
strong_fairness_pass = Model(StrongToggle)


# -- sf_refine --------------------------------------------------------------


@spec(
    fair=Fairness(lambda s: all(weak_fairness(s.move(d)) for d in (0, 1, 2)) and strong_fairness(s.fire())),
    fired=Property(lambda s: eventually(s.y == 1)),
)
@dataclass
class SfRefine:
    x: State[int] = 0
    y: State[int] = 0

    def move(self, dest: int) -> Annotated[None, Action()]:
        if self.x == 0:
            if dest not in (1, 2):
                raise ValueError("bad dest")
            self.x = dest
        else:
            if dest != 0:
                raise ValueError("back to 0")
            self.x = 0

    def fire(self) -> Annotated[None, Action()]:
        if self.x != 2:
            raise ValueError("not 2")
        self.y = 1


sf_refine_fail = Model(SfRefine, domains={int: [0, 1, 2]})


# -- leads_to, infinitely_often, eventually_always --------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
    reaches=Property(lambda s: leads_to(s.x == 1, s.x == 3)),
    often_zero=Property(lambda s: always(eventually(s.x == 0))),
    unsettled=Property(lambda s: eventually(always(s.x == 2))),
)
@dataclass
class Ring4:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 4


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
    reaches=Property(lambda s: leads_to(s.x == 1, s.x == 3)),
)
@dataclass
class StuckRing:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x == 0:
            self.x = 1
        elif self.x == 1:
            self.x = 2
        else:
            self.x = 1


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
    settled=Property(lambda s: eventually(always(s.x == 2))),
)
@dataclass
class Settle2:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x < 2:
            self.x += 1


leads_to_pass = Model(Ring4, properties=["reaches"])
leads_to_fail = Model(StuckRing)
infinitely_often_pass = Model(Ring4, properties=["often_zero"])
eventually_always_pass = Model(Settle2)
eventually_always_fail = Model(Ring4, properties=["unsettled"])


# -- cycle, self_loop, back_into_root ---------------------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
    reach=Property(lambda s: eventually(s.x == 2)),
)
@dataclass
class Cycle01:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x


@spec(
    fair=Fairness(lambda s: weak_fairness(s.stay()) and weak_fairness(s.go())),
    reaches2=Property(lambda s: eventually(s.x == 2)),
)
@dataclass
class SelfLoop:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        self.x = self.x

    def go(self) -> Annotated[None, Action()]:
        if self.x == 0:
            self.x = 1
        else:
            raise ValueError("stuck")


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
    p=Property(lambda s: eventually(s.x == 2)),
)
@dataclass
class BackIntoRoot:
    x: State[int] = 4

    def step(self) -> Annotated[None, Action()]:
        if self.x == 4:
            self.x = 3
        elif self.x == 3:
            self.x = 1
        else:
            self.x = 4


cycle_fail = Model(Cycle01)
self_loop_fail = Model(SelfLoop, check_deadlock=False)
back_into_root_fail = Model(BackIntoRoot)


# -- nested_leadsto ---------------------------------------------------------


@spec(
    prop=Property(
        lambda s: leads_to(
            leads_to(
                leads_to(
                    leads_to(
                        leads_to(leads_to(s.x == 1, s.x == 2), False),
                        False,
                    ),
                    False,
                ),
                False,
            ),
            False,
        )
    )
)
@dataclass
class NestedLeadsto:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x >= 3:
            raise ValueError("done")
        self.x += 1


nested_leadsto_fail = Model(NestedLeadsto, check_deadlock=False)


# -- if_temporal ------------------------------------------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
    holds=Property(lambda s: eventually(s.x == 2) if s.x == 0 else eventually(s.x == 5)),
    fails=Property(lambda s: eventually(s.x == 2) if s.x != 0 else eventually(s.x == 5)),
)
@dataclass
class IfTemporal:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x >= 2:
            raise ValueError("done")
        self.x += 1


if_temporal_pass = Model(IfTemporal, properties=["holds"], check_deadlock=False)
if_temporal_fail = Model(IfTemporal, properties=["fails"], check_deadlock=False)


# -- forall_fairness --------------------------------------------------------


class Agent(ModelValue):
    pass


AGENTS = frozenset({Agent("a"), Agent("b")})


@spec(
    init=Init(lambda s: s.c == {p: 0 for p in s.procs}),
    fair=Fairness(lambda s: all(weak_fairness(s.inc(p)) for p in s.procs)),
    done=Property(lambda s: all(eventually(s.c[p] == 2) for p in s.procs)),
)
@dataclass
class ForallFairness:
    procs: Constant[frozenset[Agent]]
    c: State[dict[Agent, int]]

    def inc(self, p: Agent) -> Annotated[None, Action()]:
        if self.c[p] >= 2:
            raise ValueError("done")
        self.c[p] += 1


forall_fairness_pass = Model(
    ForallFairness,
    constants={"procs": AGENTS},
    domains={Agent: AGENTS},
    check_deadlock=False,
)


# -- fairness_implies & fairness_implies_false ------------------------------


@spec(
    fair=Fairness(lambda s: all(implies(i != 1, weak_fairness(s.step())) for i in (1, 2))),
    zero=Property(lambda s: always(eventually(s.x == 0))),
)
@dataclass
class FairnessImpliesTrue:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 3


@spec(
    fair=Fairness(lambda s: all(implies(i != i, weak_fairness(s.step())) for i in (1, 2))),
    two=Property(lambda s: eventually(s.x == 2)),
)
@dataclass
class FairnessImpliesFalse:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 3


fairness_implies_pass = Model(FairnessImpliesTrue)
fairness_implies_false_fail = Model(FairnessImpliesFalse)


# -- tautology --------------------------------------------------------------


@spec(
    ev_true=Property(lambda s: eventually(True)),
    al_true=Property(lambda s: always(True)),
    self_leads=Property(lambda s: leads_to(s.x == 0, s.x == 0)),
)
@dataclass
class Tautology:
    x: State[int] = 0

    def flip(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x


tautology_pass = Model(Tautology)


# -- counter_example_weak_disabled & strong_disabled & nested_box -----------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.to_c())),
    p=Property(lambda s: eventually(s.x == "c")),
)
@dataclass
class WeakDisabled:
    x: State[str] = "a"

    def to_c(self) -> Annotated[None, Action()]:
        if self.x != "a":
            raise ValueError("not a")
        self.x = "c"

    def flip_ab(self) -> Annotated[None, Action()]:
        if self.x == "a":
            self.x = "b"
        elif self.x == "b":
            self.x = "a"
        else:
            raise ValueError("at c")

    def stay_c(self) -> Annotated[None, Action()]:
        if self.x != "c":
            raise ValueError("not c")


weak_disabled_fail = Model(WeakDisabled)


@spec(
    init=Init(lambda s: s.v in (1, 3, 4, 5)),
    fair=Fairness(lambda s: strong_fairness(s.act_a()) and strong_fairness(s.act_b())),
    p=Property(lambda s: always(eventually(s.v in frozenset()))),
)
@dataclass
class StrongDisabled:
    v: State[int]

    def move(self, nxt: int) -> Annotated[None, Action()]:
        allowed = {1: (3,), 2: (2, 3, 5), 3: (2, 3), 4: (2,), 5: (1, 3, 5)}
        if nxt not in allowed[self.v]:
            raise ValueError("no edge")
        self.v = nxt

    def act_a(self) -> Annotated[None, Action()]:
        if self.v in (3, 5):
            self.v = 3
        elif self.v == 4:
            self.v = 2
        else:
            raise ValueError("disabled")

    def act_b(self) -> Annotated[None, Action()]:
        if self.v in (1, 3):
            self.v = 3
        elif self.v == 2:
            self.v = 2
        elif self.v == 5:
            self.v = 3
        else:
            raise ValueError("disabled")


strong_disabled_fail = Model(StrongDisabled, domains={int: [1, 2, 3, 4, 5]})


@spec(
    p=Property(lambda s: always(always(s.x == 0)) and eventually(eventually(s.x == 1))),
)
@dataclass
class NestedBox:
    x: State[int] = 0

    def flip(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x


nested_box_fail = Model(NestedBox)


# -- scc_resize (96-state cycle) --------------------------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
    prop=Property(lambda s: eventually(always(s.x != 0))),
)
@dataclass
class SccResize:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 96


scc_resize_fail = Model(SccResize, check_deadlock=False)


# -- enabled_primed in ActionInvariant --------------------------------------


@spec(
    prop=ActionInvariant(lambda s: (not prime(enabled(s.step()))) == (prime(s.x) == 2)),
)
@dataclass
class EnabledPrimedLiveness:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x >= 2:
            raise ValueError("done")
        self.x += 1


enabled_primed_liveness_pass = Model(EnabledPrimedLiveness, check_deadlock=False)


# -- instance_fairness & instance_tableau -----------------------------------


@spec(
    fair=Fairness(lambda s: weak_fairness(s.inc())),
)
@dataclass
class AbsLive:
    d: State[int] = 0
    e: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.e >= 2:
            raise ValueError("done")
        self.e += 1


@spec(fair=Fairness(lambda s: weak_fairness(s.inc())))
@dataclass
class ConcLivePass:
    a: State[int] = 0
    b: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.a >= 2:
            raise ValueError("done")
        self.a += 1

    def refines_abs(self) -> Refines[AbsLive]:
        return Refines(d=self.b + 0, e=self.a)


@spec()
@dataclass
class ConcLiveFail:
    a: State[int] = 0
    b: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.a >= 2:
            raise ValueError("done")
        self.a += 1

    def refines_abs(self) -> Refines[AbsLive]:
        return Refines(d=self.b + 0, e=self.a)


instance_fairness_pass = Model(ConcLivePass, check_deadlock=False)
instance_fairness_fail = Model(ConcLiveFail, check_deadlock=False)


@spec(always_one=Property(lambda s: always(s.v == 1)))
@dataclass
class SubAlwaysOne:
    v: State[int] = 1

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec()
@dataclass
class TwoInstances:
    x: State[int] = 1
    y: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass

    def refines_first(self) -> Refines[SubAlwaysOne]:
        return Refines(v=self.x)

    def refines_second(self) -> Refines[SubAlwaysOne]:
        return Refines(v=self.y)


instance_tableau_fail = Model(TwoInstances)


# -- symmetry with liveness (symmetry-dropped) ------------------------------


@spec(
    valid=Invariant(lambda s: s.holder is None or s.holder in s.agents),
    fair=Fairness(lambda s: weak_fairness(s.release())),
    live=Property(lambda s: always(eventually(s.holder is None))),
)
@dataclass
class SymLive:
    agents: Constant[frozenset[Agent]]
    holder: State[Agent | None] = None

    def take(self, a: Agent) -> Annotated[None, Action()]:
        if self.holder is not None:
            raise ValueError("busy")
        self.holder = a

    def release(self) -> Annotated[None, Action()]:
        if self.holder is None:
            raise ValueError("idle")
        self.holder = None


symmetry_liveness_pass = Model(
    SymLive,
    constants={"agents": Symmetry(AGENTS)},
    domains={Agent: AGENTS},
)
