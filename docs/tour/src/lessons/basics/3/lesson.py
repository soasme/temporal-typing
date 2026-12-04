from typing import Annotated, Protocol

from temporal_typing import Action, Init, Invariant, Model, Requires, State, prime, spec, unchanged


@spec(
    init=Init(lambda s: s.level == 0 and s.valve_open is False),
    within_capacity=Invariant(lambda s: 0 <= s.level <= 5),
)
class WaterTank(Protocol):
    level: State[int]
    valve_open: State[bool]

    def open_valve(self) -> Annotated[
        None,
        Requires(lambda s: not s.valve_open),
        Action(lambda s: prime(s.valve_open) is True and unchanged(s.level)),
    ]: ...

    def close_valve(self) -> Annotated[
        None,
        Requires(lambda s: s.valve_open),
        Action(lambda s: prime(s.valve_open) is False),
    ]: ...

    def fill(self) -> Annotated[
        None,
        Requires(lambda s: s.valve_open and s.level < 5),
        Action(lambda s: prime(s.level) == s.level + 1),
    ]: ...

    def drain(self) -> Annotated[
        None,
        Requires(lambda s: s.level > 0),
        Action(lambda s: prime(s.level) == s.level - 1),
    ]: ...


tank_model = Model(WaterTank)
