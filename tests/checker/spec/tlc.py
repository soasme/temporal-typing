"""Equivalent Python tests for classic TLC suite in manyan/tests/spec/tlc.

Covers test1 (set equality), test2 (function equality), test6 (propositional
logic), test7 (predicate logic & choose), test8 (set operators), test9 (set
comprehensions), test10 (function definition & application), test14 (if/nested
junctions), test15 (empty set), test16 (one-tuples), test17/test29 (primes in
actions), test20 (ENABLED), test24 (UNCHANGED), test34 (model values), test35
(sequences), test37 (finite sets), test38 (EXTENDS/inheritance), test55/56/57
(refinement with ENABLED and violated abstract Init), etest3 (deadlock), and
etest14 (CHOOSE on empty set).

Expected:
    test1_set_eq: PASS
    test2_fn_eq: PASS
    test6_prop_logic: PASS
    test7_pred_choose: PASS
    test8_set_ops: PASS
    test9_set_comp: PASS
    test10_fn_def: PASS
    test14_if_nested: PASS
    test15_empty_set: PASS
    test16_one_tuple: PASS
    test17_primes: PASS
    test20_enabled: PASS
    test24_unchanged: PASS
    test34_model_values: PASS
    test35_sequences: PASS
    test37_finite_sets: PASS
    test38_extends: PASS
    test55_enabled_refinement: PASS
    test57_refinement_init_fail: FAIL refinement init
    etest3_deadlock: FAIL deadlock
    etest14_choose_empty: FAIL runtime step
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    Constant,
    Init,
    Invariant,
    Model,
    ModelValue,
    Modifies,
    Refines,
    State,
    choose,
    enabled,
    implies,
    prime,
    spec,
    unchanged,
)


@spec(
    inv=Invariant(
        lambda s: (frozenset({1, 2, 3}) == frozenset({3, 2, 1, 2}))
        and ({x for x in range(1, 4)} == frozenset({1, 2, 3}))
        and ({x for x in range(1, 6) if x <= 3} == frozenset({1, 2, 3}))
    )
)
@dataclass
class Test1SetEq:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    inv=Invariant(
        lambda s: ({1: 10, 2: 20} == {i: i * 10 for i in range(1, 3)})
        and ({"a": 1, "b": 2} == {"b": 2, "a": 1})
    )
)
@dataclass
class Test2FnEq:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    inv=Invariant(
        lambda s: all(
            implies(a and b, a or b)
            and (implies(a, b) == ((not a) or b))
            and ((not (a and b)) == ((not a) or (not b)))
            for a in (True, False)
            for b in (True, False)
        )
    )
)
@dataclass
class Test6PropLogic:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    inv=Invariant(
        lambda s: all(any(x + y == 5 for y in range(1, 6)) for x in range(1, 5))
        and (choose(range(1, 6), lambda x: x > 3) in (4, 5))
    )
)
@dataclass
class Test7PredChoose:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    inv=Invariant(
        lambda s: ((frozenset({1, 2}) | frozenset({2, 3})) == frozenset({1, 2, 3}))
        and ((frozenset({1, 2}) & frozenset({2, 3})) == frozenset({2}))
        and ((frozenset({1, 2}) - frozenset({2, 3})) == frozenset({1}))
        and (frozenset({1}) <= frozenset({1, 2}))
    )
)
@dataclass
class Test8SetOps:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    inv=Invariant(
        lambda s: ({x * 2 for x in range(1, 5) if x % 2 == 1} == frozenset({2, 6}))
        and ({(x, y) for x in (1, 2) for y in (3, 4) if x + y == 5} == frozenset({(1, 4), (2, 3)}))
    )
)
@dataclass
class Test9SetComp:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    init=Init(lambda s: s.f == {x: x * x for x in range(1, 4)}),
    inv=Invariant(lambda s: s.f[1] == 1 and s.f[2] == 4 and s.f[3] == 9),
)
@dataclass
class Test10FnDef:
    f: State[dict[int, int]]

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    inv=Invariant(
        lambda s: ((1 if s.x == 0 else (2 if s.x == 1 else 3)) == s.x + 1)
        and ((s.x == 0 and s.x < 1) or (s.x == 1 and s.x > 0) or (s.x == 2))
    )
)
@dataclass
class Test14IfNested:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 3


@spec(
    inv=Invariant(
        lambda s: (len(frozenset()) == 0)
        and (1 not in frozenset())
        and (frozenset() <= frozenset({1}))
        and (frozenset() | frozenset({1}) == frozenset({1}))
        and (frozenset() & frozenset({1}) == frozenset())
        and all(False for _ in frozenset())
        and (not any(True for _ in frozenset()))
    )
)
@dataclass
class Test15EmptySet:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(
    inv=Invariant(
        lambda s: (len((7,)) == 1) and ((7,)[0] == 7) and ((7,) + (8,) == (7, 8)) and ((7,)[1:] == ())
    )
)
@dataclass
class Test16OneTuple:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(inv=Invariant(lambda s: s.y == s.x * 2 and 0 <= s.x <= 3))
@dataclass
class Test17Primes:
    x: State[int] = 0
    y: State[int] = 0

    def step(self) -> Annotated[
        None,
        Action(lambda s: s.x < 3 and prime(s.x) == s.x + 1 and prime(s.y) == prime(s.x) * 2),
    ]:
        ...


@spec(inv=Invariant(lambda s: enabled(s.step()) == (s.x < 2)))
@dataclass
class Test20Enabled:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action(lambda s: s.x < 2 and prime(s.x) == s.x + 1)]:
        ...


@spec(inv=Invariant(lambda s: s.a == 10 and s.b == 20 and s.c in (0, 1)))
@dataclass
class Test24Unchanged:
    a: State[int] = 10
    b: State[int] = 20
    c: State[int] = 0

    def flip(self) -> Annotated[
        None,
        Action(lambda s: prime(s.c) == 1 - s.c and unchanged(s.a, s.b)),
        Modifies("c"),
    ]:
        self.c = 1 - self.c


class Tag(ModelValue):
    pass


TAGS = frozenset({Tag("t1"), Tag("t2")})


@spec(
    init=Init(lambda s: s.tag in s.tags),
    inv=Invariant(lambda s: s.tag in s.tags and s.tag == s.tag),
)
@dataclass
class Test34ModelValues:
    tags: Constant[frozenset[Tag]]
    tag: State[Tag]

    def switch(self, t: Tag) -> Annotated[None, Action()]:
        self.tag = t


@spec(
    inv=Invariant(
        lambda s: (len(s.seq) == 3)
        and (s.seq[0] == 1)
        and (s.seq[1:] == (2, 3))
        and (s.seq + (4,) == (1, 2, 3, 4))
    )
)
@dataclass
class Test35Sequences:
    seq: State[tuple[int, ...]] = (1, 2, 3)

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(inv=Invariant(lambda s: len(frozenset({1, 2, 3})) == 3 and len(s.fs) == 2))
@dataclass
class Test37FiniteSets:
    fs: State[frozenset[int]] = frozenset({1, 2})

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(inv_base=Invariant(lambda s: s.x >= 0))
@dataclass
class Test38Base:
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x < 2:
            self.x += 1


@spec(inv_sub=Invariant(lambda s: s.x <= 2))
@dataclass
class Test38Sub(Test38Base):
    pass


@spec(inv=Invariant(lambda s: s.v in (0, 1)))
@dataclass
class Test55Abs:
    v: State[int] = 0

    def flip(self) -> Annotated[None, Action()]:
        self.v = 1 - self.v


@spec(en_ok=Invariant(lambda s: enabled(s.flip())))
@dataclass
class Test55Conc:
    w: State[int] = 0

    def flip(self) -> Annotated[None, Action()]:
        self.w = 1 - self.w

    def refines_abs(self) -> Refines[Test55Abs]:
        return Refines(v=self.w)


@spec()
@dataclass
class Test57BadInit:
    w: State[int] = 1  # violates Test55Abs's Init (v == 0)

    def flip(self) -> Annotated[None, Action()]:
        self.w = 1 - self.w

    def refines_abs(self) -> Refines[Test55Abs]:
        return Refines(v=self.w)


@spec()
@dataclass
class Etest3Deadlock:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x >= 1:
            raise ValueError("deadlock")
        self.x += 1


@spec()
@dataclass
class Etest14ChooseEmpty:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action(lambda s: prime(s.x) == choose(frozenset(), lambda v: True))]:
        ...


test1_set_eq = Model(Test1SetEq)
test2_fn_eq = Model(Test2FnEq)
test6_prop_logic = Model(Test6PropLogic)
test7_pred_choose = Model(Test7PredChoose)
test8_set_ops = Model(Test8SetOps)
test9_set_comp = Model(Test9SetComp)
test10_fn_def = Model(Test10FnDef)
test14_if_nested = Model(Test14IfNested)
test15_empty_set = Model(Test15EmptySet)
test16_one_tuple = Model(Test16OneTuple)
test17_primes = Model(Test17Primes, check_deadlock=False)
test20_enabled = Model(Test20Enabled, check_deadlock=False)
test24_unchanged = Model(Test24Unchanged)
test34_model_values = Model(
    Test34ModelValues,
    constants={"tags": TAGS},
    domains={Tag: TAGS},
    invariants=["inv"],
)
test35_sequences = Model(Test35Sequences)
test37_finite_sets = Model(Test37FiniteSets)
test38_extends = Model(Test38Sub, check_deadlock=False)
test55_enabled_refinement = Model(Test55Conc)
test57_refinement_init_fail = Model(Test57BadInit)
etest3_deadlock = Model(Etest3Deadlock, check_deadlock=True)
etest14_choose_empty = Model(Etest14ChooseEmpty)
