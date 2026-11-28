"""DieHard: measure 4 gallons with a 3-gallon jug and a 5-gallon jug.

Two forms of the same specification: ``DieHardSpec`` declares each action's
transition, and ``DieHard`` is ordinary Python whose method bodies are the
transitions. ``not_solved`` is meant to fail: its counterexample is the
solution.

Expected:
    spec_model: FAIL invariant not_solved
    impl_model: FAIL invariant not_solved
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Protocol

from temporal_typing import Action, Init, Invariant, Model, State, prime, spec


@spec(
    init=Init(lambda s: s.small == 0 and s.big == 0),
    type_ok=Invariant(lambda s: 0 <= s.small <= 3 and 0 <= s.big <= 5),
    not_solved=Invariant(lambda s: s.big != 4),
)
class DieHardSpec(Protocol):
    small: State[int]
    big: State[int]

    def fill_small(self) -> Annotated[None, Action(lambda s: prime(s.small) == 3)]: ...

    def fill_big(self) -> Annotated[None, Action(lambda s: prime(s.big) == 5)]: ...

    def empty_small(self) -> Annotated[None, Action(lambda s: prime(s.small) == 0)]: ...

    def empty_big(self) -> Annotated[None, Action(lambda s: prime(s.big) == 0)]: ...

    def pour_small_to_big(self) -> Annotated[
        None,
        Action(
            lambda s: prime(s.small) == s.small - min(s.small, 5 - s.big)
            and prime(s.big) == s.big + min(s.small, 5 - s.big)
        ),
    ]: ...

    def pour_big_to_small(self) -> Annotated[
        None,
        Action(
            lambda s: prime(s.big) == s.big - min(s.big, 3 - s.small)
            and prime(s.small) == s.small + min(s.big, 3 - s.small)
        ),
    ]: ...


@spec(
    type_ok=Invariant(lambda s: 0 <= s.small <= 3 and 0 <= s.big <= 5),
    not_solved=Invariant(lambda s: s.big != 4),
)
@dataclass
class DieHard:
    small: State[int] = 0
    big: State[int] = 0

    def fill_small(self) -> Annotated[None, Action()]:
        self.small = 3

    def fill_big(self) -> Annotated[None, Action()]:
        self.big = 5

    def empty_small(self) -> Annotated[None, Action()]:
        self.small = 0

    def empty_big(self) -> Annotated[None, Action()]:
        self.big = 0

    def pour_small_to_big(self) -> Annotated[None, Action()]:
        poured = min(self.small, 5 - self.big)
        self.small -= poured
        self.big += poured

    def pour_big_to_small(self) -> Annotated[None, Action()]:
        poured = min(self.big, 3 - self.small)
        self.big -= poured
        self.small += poured


spec_model = Model(DieHardSpec)
impl_model = Model(DieHard)
