"""Mutual exclusion with starvation freedom, for a set of processes.

Strong fairness on ``acquire`` is what makes ``starvation_free`` hold: under
weak fairness a waiting process can lose the lock forever.

Expected:
    mutex_model: PASS
"""

from __future__ import annotations

from typing import Annotated, Protocol

from temporal_typing import (
    Action,
    Assume,
    Constant,
    Fairness,
    Init,
    Invariant,
    Model,
    ModelValue,
    Property,
    Requires,
    State,
    enabled,
    implies,
    leads_to,
    prime,
    spec,
    strong_fairness,
    weak_fairness,
)


class Proc(ModelValue):
    """A process."""


@spec(
    non_empty_procs=Assume(lambda s: len(s.procs) > 0),
    init=Init(lambda s: s.holder is None and s.waiting == frozenset()),
    type_ok=Invariant(
        lambda s: (
            (s.holder is None or s.holder in s.procs)
            and s.waiting <= s.procs
            and implies(s.holder is not None, s.holder not in s.waiting)
        )
    ),
    never_stuck=Invariant(
        lambda s: any(enabled(s.request(p)) or enabled(s.acquire(p)) or enabled(s.release(p)) for p in s.procs)
    ),
    fair=Fairness(lambda s: all(strong_fairness(s.acquire(p)) and weak_fairness(s.release(p)) for p in s.procs)),
    starvation_free=Property(lambda s: all(leads_to(p in s.waiting, s.holder == p) for p in s.procs)),
)
class Mutex(Protocol):
    procs: Constant[frozenset[Proc]]
    holder: State[Proc | None]
    waiting: State[frozenset[Proc]]

    def request(
        self, p: Proc
    ) -> Annotated[
        None,
        Requires(lambda s, p: p not in s.waiting and s.holder != p),
        Action(lambda s, p: prime(s.waiting) == s.waiting | {p}),
    ]: ...

    def acquire(
        self, p: Proc
    ) -> Annotated[
        None,
        Requires(lambda s, p: p in s.waiting and s.holder is None),
        Action(lambda s, p: prime(s.holder) == p and prime(s.waiting) == s.waiting - {p}),
    ]: ...

    def release(
        self, p: Proc
    ) -> Annotated[
        None,
        Requires(lambda s, p: s.holder == p),
        Action(lambda s, p: prime(s.holder) is None),
    ]: ...


PROCS = frozenset({Proc("p1"), Proc("p2"), Proc("p3")})

mutex_model = Model(Mutex, constants={"procs": PROCS}, domains={Proc: PROCS})
