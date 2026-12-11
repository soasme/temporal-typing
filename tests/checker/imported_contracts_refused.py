"""What calls into other modules are refused: a body a checker cannot read in the module of the action, a contract outside an action's body.

Expected:
    same_module: ERROR unsupported
    in_a_predicate: ERROR unsupported
    no_result_domain: ERROR missing-domain (warns unread-body)
"""

import json
from dataclasses import dataclass
from typing import Annotated

import library

from temporal_typing import Action, Ensures, Invariant, Model, State, spec


def local_parse(text: str) -> Annotated[int, Ensures(lambda result: result >= 0)]:
    return int(text)  # int() is outside what a checker reads, and this module's own


@spec()
@dataclass
class LocalReader:
    n: State[int] = 0

    def read(self) -> Annotated[None, Action()]:
        self.n = local_parse("1")


@spec(parses=Invariant(lambda s: json.loads(s.text) >= 0))
@dataclass
class Checked:
    text: State[str] = "1"

    def stay(self) -> Annotated[None, Action()]:
        self.text = "1"


@spec()
@dataclass
class Counter:
    n: State[int] = 0

    def read(self) -> Annotated[None, Action()]:
        self.n = library.parse_count("1")


same_module = Model(LocalReader)
in_a_predicate = Model(Checked)
no_result_domain = Model(Counter)
