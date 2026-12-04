from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, ActionInvariant, Model, State, prime, spec


@spec(
    non_decreasing=ActionInvariant(lambda s: prime(s.x) >= s.x),
)
@dataclass
class FixedSpec:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x < 5:
            self.x += 1


fixed_model = Model(FixedSpec)
