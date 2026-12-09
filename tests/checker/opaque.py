"""An opaque function: its body is not read, and its trusted contract stands for each call from an action's body.

Expected:
    trusted: PASS
    precondition: FAIL precondition parse
    too_loose: FAIL invariant bounded
    domain_lacks: FAIL contract parse
    no_result_domain: ERROR missing-domain
    of_opaque: ERROR bad-model
"""

import json
from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Ensures, Invariant, Model, Opaque, Requires, State, spec


def parse(text: str) -> Annotated[int, Opaque(), Requires(lambda text: text != ""), Ensures(lambda result: 0 <= result <= 2)]:
    try:  # outside what a checker reads: no checker reads it
        with open(text) as f:
            return int(json.load(f)["n"])
    except OSError:
        return 0


def loose(text: str) -> Annotated[int, Opaque(), Ensures(lambda result: result >= 0)]:
    return len(text)


@spec(bounded=Invariant(lambda s: 0 <= s.n <= 2))
@dataclass
class Reader:
    n: State[int] = 0
    source: State[str] = "a.json"

    def load(self) -> Annotated[None, Action()]:
        self.n = parse(self.source)

    def forget(self) -> Annotated[None, Action()]:
        self.source = ""


@spec(bounded=Invariant(lambda s: 0 <= s.n <= 2))
@dataclass
class Loose:
    n: State[int] = 0

    def load(self) -> Annotated[None, Action()]:
        self.n = loose("abc")


trusted = Model(Reader, domains={int: range(0, 4)}, actions=["load"])  # n is 0, 1 or 2: parse's contract says so
precondition = Model(Reader, domains={int: range(0, 4)})  # after forget, parse("") breaks its precondition
too_loose = Model(Loose, domains={int: range(0, 4)})  # loose may give 3
domain_lacks = Model(Reader, domains={int: range(3, 6)}, actions=["load"])  # no value of 3..5 is in 0..2
no_result_domain = Model(Reader, actions=["load"])
of_opaque = Model(parse, domains={str: ["a.json"]})
