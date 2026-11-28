"""The other file of the module name ``spec``, refused: Python has one."""  # E: duplicate-module

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Model, State, spec


@spec()
@dataclass
class Counter:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1


counted = Model(Counter)
