"""A model's by_contract: contracts only, each once, with domains for their parameters and results."""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Ensures, Model, State, spec


def double(x: int) -> Annotated[int, Ensures(lambda x, result: result == 2 * x)]:
    return 2 * x


def name_of(x: int) -> Annotated[str, Ensures(lambda result: result != "")]:
    return "x"


def plain(x: int) -> int:
    return x


LIMIT = 3


@spec()
@dataclass
class Doubler:
    n: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.n = double(self.n) % 4


good = Model(Doubler, domains={int: range(4)}, by_contract=[double])
as_written = Model(Doubler)
not_a_contract = Model(Doubler, by_contract=[plain])  # E: bad-model
not_a_function = Model(Doubler, by_contract=[LIMIT])  # E: bad-model
twice = Model(Doubler, domains={int: range(4)}, by_contract=[double, double])  # E: duplicate-clause
no_result_domain = Model(Doubler, domains={int: range(4)}, by_contract=(name_of,))  # E: missing-domain
not_a_list = Model(Doubler, by_contract=double)  # E: bad-model
of_a_contract = Model(double, domains={int: range(4)}, by_contract=[double])  # E: bad-model
