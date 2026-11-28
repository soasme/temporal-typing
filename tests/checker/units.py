"""An error refuses the unit it is in; the rest of the file is checked.

Expected:
    broken_model: ERROR unsupported
    conflicted_model: ERROR role-conflict
    fine_model: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Constant, Invariant, Model, State, spec


@spec()
@dataclass
class Broken:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n = self.n / 2  # a float: unsupported


@spec()
@dataclass
class Conflicted:
    n: State[Constant[int]] = 0

    def inc(self) -> Annotated[None, Action()]:
        pass


@spec(small=Invariant(lambda s: s.n <= 2))
@dataclass
class Fine:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.n < 2:
            self.n += 1


broken_model = Model(Broken)
conflicted_model = Model(Conflicted)
fine_model = Model(Fine)
