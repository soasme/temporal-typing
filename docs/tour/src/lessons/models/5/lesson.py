from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, Requires, State, prime, spec


@spec(
    in_bounds=Invariant(lambda s: 0 <= s.count <= 10),
)
@dataclass
class Playground:
    count: State[int] = 0

    def inc(self) -> Annotated[
        None,
        Requires(lambda s: s.count < 10),
        Action(lambda s: prime(s.count) == s.count + 1),
    ]:
        self.count += 1

    def reset(self) -> Annotated[
        None,
        Action(lambda s: prime(s.count) == 0),
    ]:
        self.count = 0


playground_model = Model(Playground)
