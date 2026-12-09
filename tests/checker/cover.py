"""A Cover is a state the model must reach: decided once the search is complete with no other failure.

Expected:
    reached: PASS
    guarded_away: FAIL cover can_fill
    constrained_away: FAIL cover can_fill
    initial: PASS
    failure_first: FAIL invariant small
    primed: ERROR level-error
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Constant, Cover, Init, Invariant, Model, Requires, State, prime, spec


@spec(can_fill=Cover(lambda s: s.n == s.cap), can_empty=Cover(lambda s: s.n == 0))
@dataclass
class Tank:
    cap: Constant[int] = 3
    limit: Constant[int] = 3
    n: State[int] = 0

    def fill(self) -> Annotated[None, Action(), Requires(lambda s: s.n < s.limit)]:
        self.n += 1

    def drain(self) -> Annotated[None, Action(), Requires(lambda s: s.n > 0)]:
        self.n -= 1


@spec(small=Invariant(lambda s: s.n < 2), never=Cover(lambda s: s.n == 9))
@dataclass
class Counter:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n = (self.n + 1) % 3


@spec(init=Init(lambda s: s.n in (0, 4)), at_four=Cover(lambda s: s.n == 4))
@dataclass
class Start:
    n: State[int]

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(changes=Cover(lambda s: prime(s.n) != s.n))
@dataclass
class Primed:
    n: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


reached = Model(Tank)
guarded_away = Model(Tank, constants={"limit": 2})  # the guard stops at 2: never full
constrained_away = Model(Tank, state_constraint=lambda s: s.n < 3)  # full is checked, but not reached
initial = Model(Start)
failure_first = Model(Counter)  # n == 2 breaks small before the search could decide never
primed = Model(Primed)
