"""Calls into other modules: a contracted function whose body a checker cannot read, and a function of a module it does not read.

An action calls ``library.parse_count``, whose body is outside what a checker
reads: the call is taken by its contract, trusted, with the warning
``unread-body``. ``library.next_up``'s body is read, as any function's.
``json.loads`` is taken by the contract ``library.loads`` gives it with
``Opaque(json.loads)``, and ``math.gcd`` by this module's ``gcd``.

Expected:
    unread_trusted: PASS (warns unread-body)
    unread_precondition: FAIL precondition parse_count (warns unread-body)
    read_checked: PASS
    stub_trusted: PASS
    stub_precondition: FAIL precondition loads
    stub_too_loose: FAIL invariant small
"""

import json
import math
from dataclasses import dataclass
from typing import Annotated

import library

from temporal_typing import Action, Ensures, Invariant, Model, Opaque, State, spec


def gcd(a: int, b: int) -> Annotated[int, Opaque(math.gcd), Ensures(lambda result: result >= 0)]:
    """Too loose a contract of math.gcd: any count."""
    raise NotImplementedError


@spec(small=Invariant(lambda s: 0 <= s.n <= 2))
@dataclass
class Counter:
    n: State[int] = 0
    text: State[str] = "1"

    def read(self) -> Annotated[None, Action()]:
        self.n = library.parse_count(self.text)

    def clear(self) -> Annotated[None, Action()]:
        self.text = ""


@spec(bounded=Invariant(lambda s: s.n <= 3))
@dataclass
class Climber:
    n: State[int] = 0

    def up(self) -> Annotated[None, Action()]:
        if self.n < 3:
            self.n = library.next_up(self.n)


@spec(small=Invariant(lambda s: 0 <= s.n <= 2))
@dataclass
class JsonReader:
    n: State[int] = 0
    text: State[str] = "1"

    def read(self) -> Annotated[None, Action()]:
        self.n = json.loads(self.text)

    def clear(self) -> Annotated[None, Action()]:
        self.text = ""


@spec(small=Invariant(lambda s: 0 <= s.n <= 2))
@dataclass
class Divisor:
    n: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.n = math.gcd(4, 6)


unread_trusted = Model(Counter, domains={int: range(0, 4)}, actions=["read"])  # parse_count's contract keeps n in 0..2
unread_precondition = Model(Counter, domains={int: range(0, 4)})  # after clear, parse_count("") breaks its precondition
read_checked = Model(Climber)  # next_up's body is read: no domain for its result
stub_trusted = Model(JsonReader, domains={int: range(0, 4)}, actions=["read"])
stub_precondition = Model(JsonReader, domains={int: range(0, 4)})  # after clear, json.loads("")
stub_too_loose = Model(Divisor, domains={int: range(0, 4)})  # gcd's contract allows 3
