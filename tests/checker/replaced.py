"""An action a decorator replaces as Python imports the module: the front-end reads the def, a body Python never runs, so it refuses it.

Expected:
    replaced: ERROR unsupported
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, State, spec


def overdraw(self, amount):
    self.balance -= amount


def replace(f):
    return overdraw


@spec(non_negative=Invariant(lambda s: s.balance >= 0))
@dataclass
class Account:
    balance: State[int] = 0

    def deposit(self, amount: int) -> Annotated[None, Action()]:
        if self.balance < 3:
            self.balance += amount

    @replace
    def withdraw(self, amount: int) -> Annotated[None, Action()]:
        if amount <= self.balance:
            self.balance -= amount


replaced = Model(Account, domains={int: range(1, 3)})
