from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, Requires, State, spec


@spec(bounded=Invariant(lambda s: 0 <= s.x <= 5))
@dataclass
class Counter:
    x: State[int] = 0

    def increment(self) -> Annotated[None, Requires(lambda s: s.x < 5), Action()]:
        self.x += 1

    def decrement(self) -> Annotated[None, Requires(lambda s: s.x > 0), Action()]:
        self.x -= 1
        assert self.x >= 0


counter_model = Model(Counter)
