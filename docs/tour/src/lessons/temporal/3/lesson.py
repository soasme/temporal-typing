from typing import Annotated

from temporal_typing import (
    Action,
    Assume,
    Constant,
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
class FairSemaphore:
    capacity: Constant[int]
    available: State[int]

    def acquire(self) -> Annotated[
        None,
        Requires(lambda s: s.available > 0),
        Action(lambda s: prime(s.available) == s.available - 1),
    ]:
        self.available -= 1

    def release(self) -> Annotated[
        None,
        Requires(lambda s: s.available < s.capacity),
        Action(lambda s: prime(s.available) == s.available + 1),
    ]:
        self.available += 1


fair_model = Model(FairSemaphore, constants={"capacity": 2})
