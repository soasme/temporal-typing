"""Equivalent Python tests for manyan/tests/spec/expressions.

Covers arithmetic, choose, conditionals, except/updates, functions/dicts,
logic (including short-circuiting), quantifiers, sets, tuples, strings, and
Pure operators.

Expected:
    arithmetic_pass: PASS
    choose_pass: PASS
    conditionals_pass: PASS
    logic_pass: PASS
    quantifiers_pass: PASS
    sets_pass: PASS
    tuples_pass: PASS
    dicts_and_except_pass: PASS
    strings_and_ops_pass: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Init, Invariant, Model, Pure, State, choose, implies, prime, spec


# -- arithmetic -------------------------------------------------------------


@spec(
    arith_ok=Invariant(
        lambda s: (1 + 2 * 3 == 7)
        and ((1 + 2) * 3 == 9)
        and (2**10 == 1024)
        and (10 - 3 - 2 == 5)
        and (7 // 2 == 3)
        and (-7 // 2 == -4)
        and (7 % 3 == 1)
        and (-7 % 3 == 2)
        and (7 % -3 == -2)
        and ((-2) ** 3 == -8)
        and (-(3) == -3)
        and (-(-3) == 3)
        and (1 < 2 <= 2 < 3)
        and (s.n == 0 or s.n == 1)
    ),
)
@dataclass
class ArithmeticSpec:
    n: State[int] = 0

    def flip(self) -> Annotated[None, Action()]:
        self.n = 1 - self.n


arithmetic_pass = Model(ArithmeticSpec)


# -- choose -----------------------------------------------------------------


@spec(
    choose_ok=Invariant(
        lambda s: choose(range(1, 11), lambda x: x * x > 20) == 5
        and choose(frozenset({"b", "a"})) in frozenset({"a", "b"})
        and choose([(a, b) for a in range(1, 4) for b in range(1, 4)], lambda p: p[0] + p[1] == 5)
        in ((2, 3), (3, 2))
        and s.picked in (2, 3)
    ),
)
@dataclass
class ChooseSpec:
    picked: State[int] = 2

    def pick(self) -> Annotated[None, Action(lambda s: prime(s.picked) == choose((1, 2, 3), lambda x: x >= 2))]:
        ...


choose_pass = Model(ChooseSpec)


# -- conditionals -----------------------------------------------------------


def sign(n: int) -> Pure[int]:
    if n > 0:
        return 1
    elif n == 0:
        return 0
    else:
        return -1


@spec(
    cond_ok=Invariant(
        lambda s: ("yes" if 1 < 2 else "no") == "yes"
        and (1 if False else (2 if True else 3)) == 2
        and sign(5) == 1
        and sign(0) == 0
        and sign(-4) == -1
        and sign(s.x) == s.s
    ),
)
@dataclass
class CondSpec:
    x: State[int] = -1
    s: State[int] = -1

    def step(self) -> Annotated[None, Action()]:
        self.x = self.x + 1 if self.x < 1 else -1
        self.s = sign(self.x)


conditionals_pass = Model(CondSpec)


# -- logic (short-circuiting & implies) -------------------------------------


@spec(
    logic_ok=Invariant(
        lambda s: (not (True and False))
        and (True or False)
        and (not False)
        and implies(False, True)
        and (not implies(True, False))
        and implies(False, 1 // 0 == 0)
        and (not (False and (1 // 0 == 0)))
        and (True or (1 // 0 == 0))
        and implies(s.x == 0, s.x < 1)
    ),
)
@dataclass
class LogicSpec:
    x: State[int] = 0

    def flip(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x


logic_pass = Model(LogicSpec)


# -- quantifiers ------------------------------------------------------------


@spec(
    quant_ok=Invariant(
        lambda s: all(x > 0 for x in range(1, 5))
        and any(x > 3 for x in range(1, 5))
        and (not any(x > 4 for x in range(1, 5)))
        and all(x + y > 1 for x in range(1, 5) for y in range(1, 5))
        and any(x + y == 13 for x in range(1, 5) for y in (10,))
        and any(a * b == 12 for a in range(1, 5) for b in range(1, 5))
        and all(False for _ in ())
        and (not any(True for _ in ()))
        and s.x in range(0, 3)
    ),
)
@dataclass
class QuantSpec:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.x = (self.x + 1) % 3


quantifiers_pass = Model(QuantSpec)


# -- sets -------------------------------------------------------------------


@spec(
    sets_ok=Invariant(
        lambda s: frozenset({3, 1, 2, 1}) == frozenset({1, 2, 3})
        and (2 in frozenset({1, 2}))
        and (3 not in frozenset({1, 2}))
        and (frozenset({1, 2}) | frozenset({2, 3}) == frozenset({1, 2, 3}))
        and (frozenset({1, 2}) & frozenset({2, 3}) == frozenset({2}))
        and (frozenset({1, 2, 3}) - frozenset({2}) == frozenset({1, 3}))
        and (frozenset({1, 2}) ^ frozenset({2, 3}) == frozenset({1, 3}))
        and (frozenset({1}) <= frozenset({1, 2}))
        and (not (frozenset({1, 3}) <= frozenset({1, 2})))
        and (frozenset() <= frozenset())
        and ({x for x in range(1, 11) if x % 3 == 0} == frozenset({3, 6, 9}))
        and ({x * x for x in range(1, 5)} == frozenset({1, 4, 9, 16}))
        and ({x + y for x in (1, 2) for y in (10, 20)} == frozenset({11, 12, 21, 22}))
        and (len(s.items) <= 2)
    ),
)
@dataclass
class SetsSpec:
    items: State[frozenset[int]] = frozenset()

    def toggle(self, v: int) -> Annotated[None, Action()]:
        if v in self.items:
            self.items = self.items - frozenset({v})
        else:
            self.items = self.items | frozenset({v})


sets_pass = Model(SetsSpec, domains={int: [1, 2]})


# -- tuples -----------------------------------------------------------------


@spec(
    tuples_ok=Invariant(
        lambda s: (1, 2, 3)[0] == 1
        and (1, 2, 3)[-1] == 3
        and (1, 2, 3)[1:] == (2, 3)
        and (1, 2) + (3,) == (1, 2, 3)
        and len(()) == 0
        and len((42,)) == 1
        and s.t == (s.t[0], s.t[1])
    ),
)
@dataclass
class TuplesSpec:
    t: State[tuple[int, ...]] = (1, 2)

    def swap(self) -> Annotated[None, Action()]:
        a, b = self.t
        self.t = (b, a)


tuples_pass = Model(TuplesSpec)


# -- dicts & except-style updates -------------------------------------------


@spec(
    init=Init(lambda s: s.d == {"a": 1, "b": 2} and s.nested == {1: {1: 0, 2: 0}, 2: {1: 0, 2: 0}}),
    dicts_ok=Invariant(
        lambda s: ("a" in s.d)
        and ("z" not in s.d)
        and s.d.get("z", 99) == 99
        and s.d.get("a", 99) == s.d["a"]
        and frozenset(s.d.keys()) == frozenset({"a", "b"})
        and len(s.d) == 2
        and {x: x * 10 for x in range(1, 4)} == {1: 10, 2: 20, 3: 30}
        and {k: v for k, v in s.d.items()} == s.d
        and s.nested[1][2] in (0, 1)
    ),
)
@dataclass
class DictsSpec:
    d: State[dict[str, int]]
    nested: State[dict[int, dict[int, int]]]

    def update_keys(self) -> Annotated[None, Action()]:
        self.d["a"] = 2 if self.d["a"] == 1 else 1
        inner = self.nested[1].copy()
        inner[2] = 1 - inner[2]
        self.nested[1] = inner


dicts_and_except_pass = Model(DictsSpec)


# -- strings & Pure operators -----------------------------------------------


def tag_for(n: int) -> Pure[str]:
    return "zero" if n == 0 else "one"


@spec(
    str_ok=Invariant(
        lambda s: s.label == tag_for(s.n)
        and s.describe() == s.label
        and s.label in frozenset({"zero", "one"})
    ),
)
@dataclass
class StringsSpec:
    n: State[int] = 0
    label: State[str] = "zero"

    def describe(self) -> Pure[str]:
        return tag_for(self.n)

    def flip(self) -> Annotated[None, Action()]:
        self.n = 1 - self.n
        self.label = tag_for(self.n)


strings_and_ops_pass = Model(StringsSpec)
