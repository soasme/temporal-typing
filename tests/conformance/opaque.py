"""Opaque functions: the body is not read, and only an action's body calls one."""

import random
from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Ensures, Invariant, Model, Opaque, Pure, State, spec


def roll() -> Annotated[int, Opaque(), Ensures(lambda result: 1 <= result <= 6)]:
    try:
        with open("/dev/urandom", "rb") as f:
            return f.read(1)[0] % 6 + 1
    except OSError:
        return random.randint(1, 6)


def anything() -> Annotated[int, Opaque()]:
    return random.randint(0, 9)


def twice() -> Annotated[int, Opaque(), Opaque()]:  # E: duplicate-clause
    return 0


def with_argument() -> Annotated[int, Opaque(1)]:  # E: bad-clause
    return 0


def typed(n: Annotated[int, Opaque()]) -> Annotated[int, Ensures(lambda result: True)]:  # E: misplaced-clause
    return n


def plain() -> int:
    return roll()  # E: unsupported


def checked(n: int) -> Annotated[int, Ensures(lambda n, result: result != roll())]:  # E: unsupported
    return n


@spec(
    rolled=Invariant(lambda s: 0 <= s.n <= 6),
    rerolled=Invariant(lambda s: s.n != roll()),  # E: unsupported
)
@dataclass
class Dice:
    n: State[int] = 0

    def throw(self) -> Annotated[None, Action()]:
        self.n = roll() + anything() * 0

    def throw_twice(self) -> Annotated[None, Action()]:
        self._set(roll())

    def throw_plain(self) -> Annotated[None, Action()]:
        self.n = plain()

    def _set(self, v: int) -> None:
        self.n = min(v + roll(), 6)

    def opaque_action(self) -> Annotated[None, Action(), Opaque()]:  # E: misplaced-clause
        self.n = 0

    def peek(self) -> Pure[int]:
        return roll()  # E: unsupported

    def via_helper(self) -> Pure[int]:  # E: unsupported
        return self._roll()

    def _roll(self) -> int:
        return roll()

    def marked(self) -> Annotated[int, Opaque()]:  # E: misplaced-clause
        return 0


good = Model(Dice, domains={int: range(10)}, actions=["throw", "throw_twice"])
constrained = Model(Dice, domains={int: range(10)}, state_constraint=lambda s: s.n < roll())  # E: unsupported
of_opaque = Model(roll)  # E: bad-model
named = Model(Dice, domains={int: range(10)}, by_contract=[roll])  # E: bad-model
