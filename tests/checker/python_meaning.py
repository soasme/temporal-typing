"""Values mean what they mean in Python: each invariant holds only under Python's rules.

Expected:
    meaning: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, State, spec


@spec(
    mod_follows_divisor=Invariant(lambda s: (s.n % -3) <= 0),
    floor_division=Invariant(lambda s: (-s.n - 1) // 2 < 0),
    truthiness=Invariant(lambda s: (not s.xs) == (len(s.xs) == 0)),
    or_gives_an_operand=Invariant(lambda s: (s.n or 7) == (s.n if s.n != 0 else 7)),
    bool_is_an_int=Invariant(lambda s: (True == 1) and (True + True == 2)),
    negative_index=Invariant(lambda s: not s.xs or s.xs[-1] == s.xs[len(s.xs) - 1]),
    slices_clamp=Invariant(lambda s: s.xs[1:100] == s.xs[1:] and s.xs[5:2] == ()),
)
@dataclass
class Meaning:
    n: State[int] = 0
    xs: State[tuple[int, ...]] = ()

    def step(self, v: bool) -> Annotated[None, Action()]:
        if self.n < 3:
            self.n += 1
        if v and len(self.xs) < 3:
            self.xs = self.xs + (self.n,)


meaning = Model(Meaning)
