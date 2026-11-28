"""Models: constants, domains, selections and symmetry."""

from dataclasses import dataclass, replace
from enum import Enum
from typing import Annotated, Literal, Optional

from temporal_typing import (
    Action,
    Constant,
    Init,
    Invariant,
    Model,
    ModelValue,
    Property,
    State,
    Symmetry,
    Where,
    eventually,
    spec,
)


class Proc(ModelValue):
    pass


class Color(Enum):
    RED = 1
    BLUE = 2


Small = Annotated[int, Where(lambda n: 0 <= n < 3)]
PROCS = frozenset({Proc("p1"), Proc("p2")})


@spec(
    init=Init(lambda s: s.owner is None),
    owned=Invariant(lambda s: s.owner is None or s.owner in s.procs),
    settles=Property(lambda s: eventually(s.owner is None)),
)
@dataclass
class Lock:
    procs: Constant[frozenset[Proc]]
    limit: Constant[int] = 2
    owner: State[Optional[Proc]] = None
    hits: State[int] = 0

    def take(self, p: Proc) -> Annotated[None, Action()]:
        self.owner = p

    def bump(self, n: Small, flag: bool, c: Color, mode: Literal["a", "b"]) -> Annotated[None, Action()]:
        self.hits += n

    def free(self) -> Annotated[None, Action()]:
        self.owner = None


good = Model(Lock, constants={"procs": PROCS}, domains={Proc: PROCS, Small: range(3)})
narrowed = replace(good, actions=["free"])
unbound = Model(Lock, domains={Proc: PROCS, Small: range(3)})  # E: unbound-constant
missing = Model(Lock, constants={"procs": PROCS}, domains={Small: range(3)})  # E: missing-domain
unused = Model(Lock, constants={"procs": PROCS}, domains={Proc: PROCS, Small: range(3), str: ["x"]})  # W: unused-domain
empty = Model(Lock, constants={"procs": PROCS}, domains={Proc: PROCS, Small: []})  # E: vacuous
wrong = Model(Lock, constants={"procs": PROCS, "limit": "two"}, domains={Proc: [1], Small: range(3)})  # E: bad-domain bad-domain
by_name = Model(Lock, constants={"procs": PROCS}, domains={"take.p": PROCS, Small: range(3)})  # E: bad-model missing-domain
no_actions = Model(Lock, constants={"procs": PROCS}, actions=[])  # E: no-actions
selections = Model(
    Lock,
    constants={"procs": PROCS, "owner": None},  # E: unknown-name
    domains={Proc: PROCS, Small: range(3)},  # W: unused-domain
    actions=["take", "tak"],  # E: unknown-name
    invariants=["owned", "settles"],  # E: unknown-name
    properties=["settles", "settles"],  # E: duplicate-clause
    colour=1,  # E: bad-model
)
symmetric = Model(Lock, constants={"procs": Symmetry(PROCS)}, domains={Proc: PROCS, Small: range(3)})  # W: symmetry-dropped
safe_symmetric = Model(Lock, constants={"procs": Symmetry(PROCS)}, domains={Proc: PROCS, Small: range(3)}, properties=[])
not_a_spec = Model(PROCS)  # E: bad-model
deadlock = Model(Lock, constants={"procs": PROCS}, domains={Proc: PROCS, Small: range(3)}, check_deadlock=1)  # E: bad-model
