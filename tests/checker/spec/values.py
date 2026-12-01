"""Equivalent Python tests for manyan/tests/spec/values.

Covers function/dict equality, model values, domain-before-value equality
(veq_domain_before_val), integer bounds, string ordering, and large set
filtering.

Expected:
    function_equality_pass: PASS
    model_values_pass: PASS
    veq_domain_before_val_pass: PASS
    integer_bounds_pass: PASS
    string_values_pass: PASS
    large_sets_pass: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Constant, Init, Invariant, Model, ModelValue, State, spec


# -- function_equality ------------------------------------------------------


@spec(
    init=Init(lambda s: s.v == 1 and s.m == {1: 1}),
    eq_ok=Invariant(
        lambda s: ({1: "a"} == {x: "a" for x in (1,)})
        and ({"a": 1, "b": 2} == {"b": 2, "a": 1})
        and ({} == {x: 1 for x in ()})
        and (() + (1,) == (1,))
        and s.m == {1: s.v}
    ),
)
@dataclass
class FuncEqInitSpec:
    v: State[int]
    m: State[dict[int, int]]

    def flip(self) -> Annotated[None, Action()]:
        self.v = 3 - self.v
        self.m = {1: self.v}


function_equality_pass = Model(FuncEqInitSpec)


# -- model_values -----------------------------------------------------------


class Proc(ModelValue):
    pass


PROCS = frozenset({Proc("p1"), Proc("p2"), Proc("p3")})
NO_VAL = Proc("no_val")


@spec(
    init=Init(lambda s: s.assign == {p: p for p in s.procs}),
    mv_ok=Invariant(
        lambda s: (s.no_val == s.no_val)
        and (s.no_val not in s.procs)
        and (s.val == 42)
        and all(s.assign[p] == p for p in s.procs)
    ),
)
@dataclass
class ModelValuesSpec:
    procs: Constant[frozenset[Proc]]
    no_val: Constant[Proc]
    val: Constant[int]
    assign: State[dict[Proc, Proc]]

    def stay(self) -> Annotated[None, Action()]:
        pass


model_values_pass = Model(
    ModelValuesSpec,
    constants={"procs": PROCS, "no_val": NO_VAL, "val": 42},
)


# -- veq_domain_before_val --------------------------------------------------


@spec(
    init=Init(lambda s: s.eq == ({"a": 1, "b": 2} == {"a": 1, "c": 2})),
    inv=Invariant(
        lambda s: (s.eq is False)
        and ({1: 1, 2: 2} != {1: 1, 3: 2})
        and ({k: (1 if k == 1 else 2) for k in (1, 2)} != {k: (1 if k == 1 else 2) for k in (1, 3)})
    ),
)
@dataclass
class VeqDomainSpec:
    eq: State[bool]

    def stay(self) -> Annotated[None, Action()]:
        pass


veq_domain_before_val_pass = Model(VeqDomainSpec)


# -- integer_bounds ---------------------------------------------------------


@spec(
    bounds_ok=Invariant(
        lambda s: (2147483647 - 1 == 2147483646)
        and ((-2147483647) - 1 < -2147483646)
        and s.n <= 2147483647
    ),
)
@dataclass
class IntBoundsSpec:
    n: State[int] = 2147483646

    def step(self) -> Annotated[None, Action()]:
        if self.n < 2147483647:
            self.n += 1


integer_bounds_pass = Model(IntBoundsSpec, check_deadlock=False)


# -- string_values ----------------------------------------------------------


@spec(
    str_ok=Invariant(
        lambda s: ("a" != "b")
        and ("a" == "a")
        and (s.cur in frozenset({"a", "b", "c"}))
        and ({"a": 1, "b": 2, "c": 3}[s.cur] in (1, 2, 3))
    ),
)
@dataclass
class StringValuesSpec:
    cur: State[str] = "a"

    def cycle(self) -> Annotated[None, Action()]:
        if self.cur == "a":
            self.cur = "b"
        elif self.cur == "b":
            self.cur = "c"
        else:
            self.cur = "a"


string_values_pass = Model(StringValuesSpec)


# -- large_sets -------------------------------------------------------------


@spec(
    filter_ok=Invariant(
        lambda s: len({x for x in range(1, 201) if x % 25 == 0}) == 8
        and sum(x for x in range(1, 21)) == 210
        and s.x in range(0, 4)
    ),
)
@dataclass
class LargeSetsSpec:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 4


large_sets_pass = Model(LargeSetsSpec)
