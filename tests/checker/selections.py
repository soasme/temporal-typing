"""A model names only what its specification has.

Expected:
    counter: PASS
    typo_invariant: ERROR unknown-name
    typo_constant: ERROR unknown-name
    named_domain: ERROR bad-model
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Constant, Invariant, Model, State, spec


@spec(bounded=Invariant(lambda s: 0 <= s.n <= s.limit))
@dataclass
class Counter:
    limit: Constant[int] = 3
    n: State[int] = 0

    def inc(self, by: bool) -> Annotated[None, Action()]:
        if self.n < self.limit:
            self.n += 1 if by else 0


counter = Model(Counter)
typo_invariant = Model(Counter, invariants=["bounde"])
typo_constant = Model(Counter, constants={"limt": 3})
named_domain = Model(Counter, domains={"inc.by": [True]})
