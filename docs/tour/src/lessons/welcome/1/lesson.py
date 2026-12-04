from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Init, Invariant, Model, State, prime, spec


@spec(
    init=Init(lambda s: s.hr in range(1, 13)),
    type_ok=Invariant(lambda s: s.hr in range(1, 13)),
)
@dataclass
class HourClock:
    hr: State[int]

    def tick(self) -> Annotated[
        None,
        Action(lambda s: prime(s.hr) == (s.hr + 1 if s.hr != 12 else 1)),
    ]:
        self.hr = self.hr + 1 if self.hr != 12 else 1


hour_clock_model = Model(HourClock)
