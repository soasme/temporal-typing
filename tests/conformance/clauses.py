"""Class clauses: levels, names, bindings and placement."""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    ActionInvariant,
    Assume,
    Constant,
    Cover,
    Fairness,
    Init,
    Invariant,
    Model,
    Property,
    State,
    always,
    enabled,
    eventually,
    leads_to,
    prime,
    spec,
    unchanged,
    weak_fairness,
)


@spec(
    sane=Assume(lambda s: s.limit > 0),
    sane_state=Assume(lambda s: s.x > 0),  # E: level-error
    init=Init(lambda s: s.x == 0),
    small=Invariant(lambda s: s.x <= s.limit),
    stepping=Invariant(lambda s: prime(s.x) >= s.x),  # E: level-error
    grows=ActionInvariant(lambda s: prime(s.x) >= s.x),
    grows_too=ActionInvariant(lambda s: unchanged(s.x) or prime(s.x) > s.x),
    temporal_step=ActionInvariant(lambda s: eventually(s.x > 0)),  # E: level-error
    reaches=Property(lambda s: eventually(s.x == s.limit)),
    always_small=Property(lambda s: always(s.x <= s.limit)),
    leads=Property(lambda s: leads_to(s.x == 0, s.x > 0)),
    can_step=Invariant(lambda s: enabled(s.inc()) or s.x == s.limit),
    fair=Fairness(lambda s: weak_fairness(s.inc())),
    unfair=Property(lambda s: weak_fairness(s.inc())),  # E: misplaced-clause
    typo=Invariant(lambda s: s.y > 0),  # E: unknown-name
    two=Invariant(lambda s, t: s.x > 0),  # E: bad-binding
    none=Invariant(lambda: True),  # E: bad-binding
    enabled_value=Invariant(lambda s: enabled(s.x)),  # E: unsupported
    not_a_lambda=Invariant(3),  # E: bad-clause
    calls_action=Invariant(lambda s: s.inc()),  # E: misplaced-clause
    double_prime=ActionInvariant(lambda s: prime(prime(s.x)) == 0),  # E: level-error
    full=Cover(lambda s: s.x == s.limit),
    moving=Cover(lambda s: prime(s.x) > s.x),  # E: level-error
    ever=Cover(lambda s: eventually(s.x == 0)),  # E: level-error
    two_covers=Cover(lambda s, t: s.x > 0),  # E: bad-binding
)
@dataclass
class Counter:
    limit: Constant[int] = 3
    x: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        if self.x < self.limit:
            self.x += 1
        else:
            raise ValueError("full")

    def bare(self) -> Action():  # E: misplaced-clause  W: unannotated-mutator
        self.x = 0


model = Model(Counter, properties=["reaches", "always_small", "leads"])
