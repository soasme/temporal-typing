from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, State, prime, spec


@spec(
    # Bug 1: Invariant is Level 1 -- it cannot use prime(...)!
    non_decreasing=Invariant(lambda s: prime(s.x) >= s.x),
)
@dataclass
class BrokenSpec:
    x: State[int] = 0

    # Bug 2: Action() with no predicate needs a real body, not ...
    def step(self) -> Annotated[None, Action()]: ...


broken_model = Model(BrokenSpec)
