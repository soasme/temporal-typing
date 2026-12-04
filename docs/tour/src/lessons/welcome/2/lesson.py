from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, State, spec


@spec(
    valid=Invariant(lambda s: s.on in (True, False)),
)
@dataclass
class Lamp:
    on: State[bool] = False

    def toggle(self) -> Annotated[None, Action()]:
        self.on = not self.on


lamp_model = Model(Lamp)
