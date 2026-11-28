"""Symmetry is dropped where it would be unsound, and kept where it is not.

Expected:
    with_property: PASS (warns symmetry-dropped)
    safety_only: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    Constant,
    Fairness,
    Invariant,
    Model,
    ModelValue,
    Property,
    State,
    Symmetry,
    eventually,
    spec,
    weak_fairness,
)


class Proc(ModelValue):
    pass


PROCS = frozenset({Proc("p1"), Proc("p2")})


@spec(
    owned=Invariant(lambda s: s.owner is None or s.owner in s.procs),
    fair=Fairness(lambda s: weak_fairness(s.release())),
    freed=Property(lambda s: eventually(s.owner is None)),
)
@dataclass
class Lock:
    procs: Constant[frozenset[Proc]]
    owner: State[Proc | None] = None

    def acquire(self, p: Proc) -> Annotated[None, Action()]:
        if self.owner is not None:
            raise ValueError("held")
        self.owner = p

    def release(self) -> Annotated[None, Action()]:
        if self.owner is None:
            raise ValueError("free")
        self.owner = None


with_property = Model(Lock, constants={"procs": Symmetry(PROCS)}, domains={Proc: PROCS})
safety_only = Model(Lock, constants={"procs": Symmetry(PROCS)}, domains={Proc: PROCS}, properties=[])
