from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, Requires, State, spec


@spec(
    strictly_positive=Invariant(lambda s: s.n > 0),
)
@dataclass
class Countdown:
    n: State[int] = 3

    def step(self) -> Annotated[None, Requires(lambda s: s.n > 0), Action()]:
        self.n -= 1


countdown_model = Model(Countdown, check_deadlock=False)
