from dataclasses import dataclass
from typing import Annotated

import temporal_typing as tt
from temporal_typing import Action, State, spec


@spec(init=tt.Init(lambda s: s.n == 0))
@dataclass
class Counter:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1


LIMIT = 3
