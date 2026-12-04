from dataclasses import dataclass
from typing import Annotated, Literal

from temporal_typing import Action, ActionInvariant, Model, State, implies, prime, spec

Color = Literal["red", "green", "yellow"]


@spec(
    no_red_to_yellow=ActionInvariant(lambda s: implies(s.color == "red", prime(s.color) != "yellow")),
    no_green_to_red=ActionInvariant(lambda s: implies(s.color == "green", prime(s.color) != "red")),
)
@dataclass
class TrafficLight:
    color: State[Color] = "red"

    def advance(self) -> Annotated[None, Action()]:
        if self.color == "red":
            self.color = "green"
        elif self.color == "green":
            self.color = "yellow"
        else:
            self.color = "red"


light_model = Model(TrafficLight)
