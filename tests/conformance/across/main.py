"""Calls into other modules: parse's body is not read, so its contract is trusted; json.loads is taken by lib.loads."""

import json
from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, State, spec

from . import lib


@spec(ok=Invariant(lambda s: s.n >= 0))
@dataclass
class Reader:
    n: State[int] = 0

    def read(self) -> Annotated[None, Action()]:
        self.n = lib.parse("x")  # W: unread-body

    def load(self) -> Annotated[None, Action()]:
        self.n = json.loads("1")

    def by_keyword(self) -> Annotated[None, Action()]:
        self.n = json.loads(text="1")  # E: unsupported  E: bad-arity

    def too_many(self) -> Annotated[None, Action()]:
        self.n = json.loads("1", "2")  # E: bad-arity

    def no_contract(self) -> Annotated[None, Action()]:
        self.n = len(json.dumps(1))  # E: unsupported


@spec(parses=Invariant(lambda s: json.loads(s.text) >= 0))  # E: unsupported
@dataclass
class Checked:
    text: State[str] = "1"

    def stay(self) -> Annotated[None, Action()]:
        self.text = "1"


reader = Model(Reader, domains={int: range(0, 3)})
checked = Model(Checked)
