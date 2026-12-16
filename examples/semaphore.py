"""A counting semaphore: each action's body conforms to its declared transition.

Expected:
    semaphore_model: PASS
"""

from __future__ import annotations

from typing import Annotated

from temporal_typing import (
    Action,
    Assume,
    Constant,
    Ensures,
    Fairness,
    Init,
    Invariant,
    Model,
    Property,
    Requires,
    State,
    leads_to,
    prime,
    spec,
    weak_fairness,
)


@spec(
    positive_capacity=Assume(lambda s: s.capacity > 0),
    init=Init(lambda s: s.available == s.capacity),
    bounded=Invariant(lambda s: 0 <= s.available <= s.capacity),
    fair=Fairness(lambda s: weak_fairness(s.release())),
    progress=Property(lambda s: leads_to(s.available == 0, s.available > 0)),
)
class Semaphore:
    capacity: Constant[int]
    available: State[int]

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.available = capacity

    def acquire(
        self,
    ) -> Annotated[
        bool,
        Requires(lambda s: s.available > 0),
        Action(lambda s: prime(s.available) == s.available - 1),
        Ensures(lambda s, result: result is True),
    ]:
        self.available -= 1
        return True

    def release(
        self,
    ) -> Annotated[
        None,
        Requires(lambda s: s.available < s.capacity),
        Action(lambda s: prime(s.available) == s.available + 1),
    ]:
        self.available += 1


semaphore_model = Model(Semaphore, constants={"capacity": 3})
