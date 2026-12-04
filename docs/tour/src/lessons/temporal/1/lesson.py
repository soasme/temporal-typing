from typing import Annotated, Protocol

from temporal_typing import (
    Action,
    Assume,
    Constant,
    Init,
    Invariant,
    Model,
    ModelValue,
    Requires,
    State,
    enabled,
    implies,
    prime,
    spec,
)


class Proc(ModelValue):
    """A process identity."""


@spec(
    non_empty=Assume(lambda s: len(s.procs) > 0),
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
)
class MutexSafety(Protocol):
    procs: Constant[frozenset[Proc]]
    holder: State[Proc | None]
    waiting: State[frozenset[Proc]]

    def request(self, p: Proc) -> Annotated[
        None,
        Requires(lambda s, p: p not in s.waiting and s.holder != p),
        Action(lambda s, p: prime(s.waiting) == s.waiting | {p}),
    ]: ...

    def acquire(self, p: Proc) -> Annotated[
        None,
        Requires(lambda s, p: p in s.waiting and s.holder is None),
        Action(lambda s, p: prime(s.holder) == p and prime(s.waiting) == s.waiting - {p}),
    ]: ...

    def release(self, p: Proc) -> Annotated[
        None,
        Requires(lambda s, p: s.holder == p),
        Action(lambda s, p: prime(s.holder) is None),
    ]: ...


PROCS = frozenset({Proc("p1"), Proc("p2")})
mutex_safety_model = Model(MutexSafety, constants={"procs": PROCS}, domains={Proc: PROCS})
