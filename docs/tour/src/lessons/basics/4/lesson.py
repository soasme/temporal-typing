from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, State, spec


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


die_hard_model = Model(DieHard)
