"""Equivalent Python tests for manyan/tests/spec/modules.

Covers two-level Assume inheritance and refinement (assume_instance),
inheritance/MRO (extends), refinement with computed state mappings
(instance_mapping, instance_mapping_violated), nested two-level refinement
(instance_property_nested, instance_spec_nested), stuttering under a mapping
(unchanged_substituted), enabled with inheritance (enabled_instance), and
local bindings / Pure operators (let, let_scope, operators_user).

Expected:
    assume_instance_inherited: PASS
    assume_instance_inherited_fail: FAIL assumption leader_in
    assume_instance_refined: PASS
    extends_pass: PASS
    extends_override_drift: FAIL conformance step
    instance_mapping_pass: PASS
    instance_mapping_violated: FAIL refinement step
    mid_refines_top: PASS
    instance_nested_pass: PASS
    instance_nested_fail: FAIL refinement step
    unchanged_substituted_pass: PASS
    enabled_inherited_pass: PASS
    let_and_pure_ops_pass: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from assume_outer import AssumeOuter, AssumeOuterRefines

from temporal_typing import (
    Action,
    Constant,
    Fairness,
    Init,
    Invariant,
    Model,
    Modifies,
    Property,
    Pure,
    Refines,
    Requires,
    State,
    enabled,
    eventually,
    prime,
    spec,
    unchanged,
    weak_fairness,
)


# -- assume_instance (inherited two deep & refined two deep) ----------------


@spec()
@dataclass
class AssumeInstanceInherited(AssumeOuter):
    pass


@spec()
@dataclass
class AssumeInstanceRefined:
    nodes: Constant[frozenset[int]]
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x < 2:
            self.x += 1

    def refines_outer(self) -> Refines[AssumeOuterRefines]:
        return Refines(nodes=self.nodes, x=self.x)


assume_instance_inherited = Model(
    AssumeInstanceInherited,
    constants={"nodes": frozenset({1, 2})},
    check_deadlock=False,
)
assume_instance_inherited_fail = Model(
    AssumeInstanceInherited,
    constants={"nodes": frozenset({1, 3})},
    check_deadlock=False,
)
assume_instance_refined = Model(
    AssumeInstanceRefined,
    constants={"nodes": frozenset({1, 2})},
    check_deadlock=False,
)


# -- extends (inheritance and override conformance) -------------------------


@spec(non_neg=Invariant(lambda s: s.x >= 0))
@dataclass
class BaseCounter:
    cap: Constant[int] = 3
    x: State[int] = 0

    def step(self) -> Annotated[None, Action(lambda s: s.x < s.cap and prime(s.x) == s.x + 1)]:
        if self.x >= self.cap:
            raise ValueError("done")
        self.x += 1


@spec(bounded=Invariant(lambda s: s.x <= s.cap))
@dataclass
class SubCounter(BaseCounter):
    pass


@spec()
@dataclass
class BadSubCounter(BaseCounter):
    def step(self) -> None:
        if self.x >= self.cap:
            raise ValueError("done")
        self.x += 2


extends_pass = Model(SubCounter, check_deadlock=False)
extends_override_drift = Model(BadSubCounter, check_deadlock=False)


# -- instance_mapping & instance_mapping_violated ---------------------------


@spec(
    type_ok=Invariant(lambda s: len(s.q) <= s.max_len),
)
@dataclass
class AbstractQueue:
    max_len: Constant[int] = 3
    q: State[tuple[int, ...]] = ()

    def size(self) -> Pure[int]:
        return len(self.q)

    def put(self, m: int) -> Annotated[
        None,
        Requires(lambda s: len(s.q) < s.max_len),
        Action(lambda s, m: prime(s.q) == s.q + (m,)),
    ]:
        self.q = self.q + (m,)

    def get(self) -> Annotated[
        None,
        Requires(lambda s: len(s.q) > 0),
        Action(lambda s: prime(s.q) == s.q[1:]),
    ]:
        self.q = self.q[1:]


@spec(
    valid_len=Invariant(lambda s: 0 <= s.length <= 3),
)
@dataclass
class BufQueue:
    buf: State[tuple[int, ...]] = (0, 0, 0)
    length: State[int] = 0

    def put(self, m: int) -> Annotated[None, Action()]:
        if self.length >= 3:
            raise ValueError("full")
        items = list(self.buf)
        items[self.length] = m
        self.buf = tuple(items)
        self.length += 1

    def get(self) -> Annotated[None, Action()]:
        if self.length <= 0:
            raise ValueError("empty")
        self.buf = (self.buf[1], self.buf[2], 0)
        self.length -= 1

    def refines_queue(self) -> Refines[AbstractQueue]:
        return Refines(q=self.buf[: self.length], max_len=3)


@spec()
@dataclass
class BuggyBufQueue:
    buf: State[tuple[int, ...]] = (0, 0, 0)
    length: State[int] = 0

    def put(self, m: int) -> Annotated[None, Action()]:
        if self.length >= 3:
            raise ValueError("full")
        items = list(self.buf)
        items[self.length] = m
        self.buf = tuple(items)
        self.length += 1

    def get(self) -> Annotated[None, Action()]:
        if self.length <= 0:
            raise ValueError("empty")
        # Bug: drops the last element instead of the first
        self.length -= 1

    def refines_queue(self) -> Refines[AbstractQueue]:
        return Refines(q=self.buf[: self.length], max_len=3)


instance_mapping_pass = Model(BufQueue, domains={int: [1, 2]})
instance_mapping_violated = Model(BuggyBufQueue, domains={int: [1, 2]})


# -- instance_property_nested & instance_spec_nested (two-level Refines) ----


@spec(
    bounded=Invariant(lambda s: 0 <= s.a <= 2),
    fair=Fairness(lambda s: weak_fairness(s.inc())),
    reaches=Property(lambda s: eventually(s.a == 2)),
)
@dataclass
class TopSpec:
    a: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.a >= 2:
            raise ValueError("done")
        self.a += 1


@spec(
    fair=Fairness(lambda s: weak_fairness(s.inc())),
)
@dataclass
class MidSpec:
    b: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.b >= 2:
            raise ValueError("done")
        self.b += 1

    def refines_top(self) -> Refines[TopSpec]:
        return Refines(a=self.b)


@spec(
    fair=Fairness(lambda s: weak_fairness(s.step())),
)
@dataclass
class BottomSpec:
    c: State[int] = 0
    extra: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.c >= 2:
            raise ValueError("done")
        self.c += 1
        self.extra = (self.extra + 1) % 2

    def refines_mid(self) -> Refines[MidSpec]:
        return Refines(b=self.c)


@spec()
@dataclass
class BadBottomSpec:
    c: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.c >= 2:
            raise ValueError("done")
        self.c += 2  # jumps by 2, violating MidSpec's step

    def refines_mid(self) -> Refines[MidSpec]:
        return Refines(b=self.c)


mid_refines_top = Model(MidSpec, check_deadlock=False)
instance_nested_pass = Model(BottomSpec, check_deadlock=False)
instance_nested_fail = Model(BadBottomSpec, check_deadlock=False)


# -- unchanged_substituted (concrete step stutters on abstract view) --------


@spec(bounded=Invariant(lambda s: 0 <= s.v <= 2))
@dataclass
class AbstractCycle:
    v: State[int] = 0

    def advance(self) -> Annotated[None, Action()]:
        self.v = (self.v + 1) % 3


@spec()
@dataclass
class ConcreteWithPause:
    x: State[int] = 0
    y: State[int] = 0
    paused: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.y = self.x
        self.x = (self.x + 1) % 3

    def pause(self) -> Annotated[None, Action(lambda s: prime(s.paused) == 1 - s.paused and unchanged(s.x, s.y)), Modifies("paused")]:
        self.paused = 1 - self.paused

    def refines_cycle(self) -> Refines[AbstractCycle]:
        return Refines(v=self.x)


unchanged_substituted_pass = Model(ConcreteWithPause)


# -- enabled_instance (enabled on inherited action) -------------------------


@spec(
    enabled_iff_lt2=Invariant(lambda s: enabled(s.step()) == (s.x < 2)),
)
@dataclass
class EnabledBase:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x >= 2:
            raise ValueError("done")
        self.x += 1


@spec()
@dataclass
class EnabledSub(EnabledBase):
    pass


enabled_inherited_pass = Model(EnabledSub, check_deadlock=False)


# -- let / let_scope / operators_user ---------------------------------------


def double_val(n: int) -> Pure[int]:
    t = n + n
    return t


@spec(
    init=Init(lambda s: s.x == 0),
    inv=Invariant(lambda s: s.calc(s.x) == s.x * 2 + 1 and s.y == double_val(s.x)),
)
@dataclass
class LetAndOps:
    x: State[int] = 0
    y: State[int] = 0

    def calc(self, v: int) -> Pure[int]:
        local = v + v
        return local + 1

    def step(self) -> Annotated[None, Action()]:
        if self.x < 3:
            nxt = self.x + 1
            self.x = nxt
            self.y = double_val(nxt)


let_and_pure_ops_pass = Model(LetAndOps)
