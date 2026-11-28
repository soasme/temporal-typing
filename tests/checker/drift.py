"""A body that drifts from its declared transition fails conformance.

Expected:
    value_drift: FAIL conformance inc
    frame_drift: FAIL conformance move
    agreeing: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Model, Modifies, State, prime, spec


@spec()
@dataclass
class ValueDrift:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action(lambda s: s.n < 3 and prime(s.n) == s.n + 1)]:
        if self.n < 3:
            self.n += 2  # the declared transition says + 1
        else:
            raise ValueError("done")


@spec()
@dataclass
class FrameDrift:
    x: State[int] = 0
    y: State[int] = 0

    def move(self) -> Annotated[None, Action(lambda s: s.x < 2 and prime(s.x) == s.x + 1), Modifies("x")]:
        if self.x >= 2:
            raise ValueError("done")
        self.x += 1
        self.y += 1  # outside its declared frame


@spec()
@dataclass
class Agreeing:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action(lambda s: s.n < 3 and prime(s.n) == s.n + 1)]:
        if self.n >= 3:
            raise ValueError("done")
        self.n += 1


value_drift = Model(ValueDrift, check_deadlock=False)
frame_drift = Model(FrameDrift, check_deadlock=False)
agreeing = Model(Agreeing, check_deadlock=False)
