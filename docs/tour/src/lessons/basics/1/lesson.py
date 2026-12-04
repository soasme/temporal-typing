from typing import Annotated, Protocol

from temporal_typing import Action, Init, Invariant, Model, Requires, State, prime, spec


@spec(
    init=Init(lambda s: s.x == 0),
    bounded=Invariant(lambda s: 0 <= s.x <= 10),
)
class Counter(Protocol):
    x: State[int]

    def increment(self) -> Annotated[
        None,
        Requires(lambda s: s.x < 10),
        Action(lambda s: prime(s.x) == s.x + 1),
    ]: ...

    def reset(self) -> Annotated[
        None,
        Action(lambda s: prime(s.x) == 0),
    ]: ...


counter_model = Model(Counter)
