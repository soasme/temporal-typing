"""A refined specification no search root holds is an error, not a PASS.

Expected:
    lost_import: ERROR unresolved-import
"""

from dataclasses import dataclass
from typing import Annotated

from vanished_package import Abstract

from temporal_typing import Action, Model, Refines, State, spec


@spec()
@dataclass
class Lost:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n = 1

    def refines_abstract(self) -> Refines[Abstract]:
        return Refines(n=self.n)


lost_import = Model(Lost, check_deadlock=False)
