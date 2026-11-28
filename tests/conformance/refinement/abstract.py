from typing import Annotated, Protocol

from temporal_typing import Action, Constant, Init, Invariant, State, prime, spec


@spec(init=Init(lambda s: s.total == 0), bounded=Invariant(lambda s: s.total <= s.cap))
class Tally(Protocol):
    cap: Constant[int]
    total: State[int]

    def add(self) -> Annotated[None, Action(lambda s: s.total < s.cap and prime(s.total) == s.total + 1)]: ...
