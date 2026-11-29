"""What a body's assert, raise and implicit failures mean.

Expected:
    asserted: FAIL assertion take
    guarded: PASS
    indexed: FAIL runtime pop
    mutated: PASS (warns unannotated-mutator)
"""

from dataclasses import dataclass, field
from typing import Annotated

from temporal_typing import Action, Constant, Invariant, Model, State, spec


@spec(bounded=Invariant(lambda s: 0 <= s.n <= s.cap))
@dataclass
class Asserted:
    cap: Constant[int] = 2
    n: State[int] = 0

    def take(self) -> Annotated[None, Action()]:
        assert self.n < self.cap  # fails once n reaches cap: an obligation, never dropped
        self.n += 1


@spec(bounded=Invariant(lambda s: 0 <= s.n <= s.cap))
@dataclass
class Guarded:
    cap: Constant[int] = 2
    n: State[int] = 0

    def take(self) -> Annotated[None, Action()]:
        if self.n >= self.cap:
            raise ValueError("full")  # no successor on this path
        self.n += 1


@spec()
@dataclass
class Indexed:
    items: State[tuple[int, ...]] = (1,)

    def pop(self) -> Annotated[int, Action()]:
        first = self.items[0]  # out of range once items is empty
        self.items = self.items[1:]
        return first


@spec(bounded=Invariant(lambda s: s.n <= 1))
@dataclass
class Mutated:
    n: State[int] = 0

    def reset(self) -> Annotated[None, Action()]:
        self.n = 0

    def bump(self) -> None:  # writes state but is no action: no check covers it
        self.n += 5


asserted = Model(Asserted)
guarded = Model(Guarded, check_deadlock=False)  # at n == cap no step is enabled
indexed = Model(Indexed, check_deadlock=False)
mutated = Model(Mutated)
