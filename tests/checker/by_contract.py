"""A model's by_contract: each contract it names is checked first, then its calls in action bodies are taken by it.

Expected:
    as_written: PASS
    by_contract: PASS
    contract_first: FAIL contract wrong
    precondition: FAIL precondition bump
    domain_lacks: FAIL contract bump
    not_a_contract: ERROR bad-model
    no_result_domain: ERROR missing-domain
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Ensures, Invariant, Model, Requires, State, spec


def bump(x: int) -> Annotated[int, Requires(lambda x: x >= 0), Ensures(lambda x, result: x < result <= x + 2)]:
    return x + 1  # by its contract, a call may also give x + 2


def wrong(x: int) -> Annotated[int, Ensures(lambda x, result: result > x)]:
    return x  # breaks its own contract: no model takes its calls by it


def plain(x: int) -> int:
    return x


def label(x: int) -> Annotated[str, Ensures(lambda result: result != "")]:
    return "n"


@spec(small=Invariant(lambda s: s.n <= 5), runs_body=Invariant(lambda s: bump(s.n) == s.n + 1))  # a predicate runs bump
@dataclass
class Climb:
    n: State[int] = 0

    def step(self) -> Annotated[None, Action(), Requires(lambda s: s.n < 4)]:
        self.n = bump(self.n)

    def reset(self) -> Annotated[None, Action()]:
        self.n = 0


@spec()
@dataclass
class Fall:
    n: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.n = bump(self.n - 1)  # bump(-1) breaks its precondition


@spec()
@dataclass
class Copy:
    n: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.n = wrong(self.n)


as_written = Model(Climb)  # bump's body runs: 0, 1, 2, 3, 4
by_contract = Model(Climb, domains={int: range(0, 7)}, by_contract=[bump])  # 5 is reached too
contract_first = Model(Copy, domains={int: range(0, 3)}, by_contract=[wrong])
precondition = Model(Fall, domains={int: range(-1, 3)}, by_contract=[bump])
domain_lacks = Model(Climb, domains={int: range(0, 3)}, by_contract=[bump])  # from 2, bump gives 3 or 4
not_a_contract = Model(Climb, by_contract=[plain])
no_result_domain = Model(Climb, domains={int: range(0, 7)}, by_contract=[label])
