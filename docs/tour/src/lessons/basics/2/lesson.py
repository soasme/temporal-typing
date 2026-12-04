from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Init, Invariant, Model, Requires, State, spec


@spec(
    init=Init(lambda s: s.current in range(18, 23)),
    comfortable=Invariant(lambda s: 18 <= s.current <= 22),
)
@dataclass
class Thermostat:
    current: State[int]
    target: State[int] = 20

    def warm(self) -> Annotated[None, Requires(lambda s: s.current < s.target), Action()]:
        self.current += 1

    def cool(self) -> Annotated[None, Requires(lambda s: s.current > s.target), Action()]:
        self.current -= 1


thermostat_model = Model(Thermostat, check_deadlock=False)
