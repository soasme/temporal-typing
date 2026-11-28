"""The abstract side of refinement.py: a counter that must eventually reach its limit."""

from typing import Annotated, Protocol

from temporal_typing import Action, Constant, Fairness, Init, Property, State, eventually, prime, spec, weak_fairness


@spec(
    init=Init(lambda s: s.total == 0),
    fair=Fairness(lambda s: weak_fairness(s.add())),
    done=Property(lambda s: eventually(s.total == s.cap)),
)
class Tally(Protocol):
    cap: Constant[int]
    total: State[int]

    def add(self) -> Annotated[None, Action(lambda s: s.total < s.cap and prime(s.total) == s.total + 1)]: ...
