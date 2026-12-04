from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Assume, Constant, Invariant, Model, Requires, State, prime, spec


@spec(
    positive_limit=Assume(lambda s: s.limit > 0),
    within_limit=Invariant(lambda s: 0 <= s.used <= s.limit),
)
@dataclass
class RateLimiter:
    limit: Constant[int]
    used: State[int] = 0

    def allow(self) -> Annotated[None, Requires(lambda s: s.used < s.limit), Action()]:
        self.used += 1

    def reset_window(self) -> Annotated[None, Action()]:
        self.used = 0


limiter_model = Model(RateLimiter, constants={"limit": 3})
