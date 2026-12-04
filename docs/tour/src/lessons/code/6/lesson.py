from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Constant, Ensures, Invariant, Model, Requires, State, Where, prime, spec

Positive = Annotated[int, Where(lambda x: x > 0, "positive")]
NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]


@spec(within_cap=Invariant(lambda s: s.balance <= s.capacity))
@dataclass
class Vault:
    capacity: Constant[Positive] = 4
    balance: State[NonNegative] = 0

    def deposit(self, amount: Positive) -> Annotated[
        None,
        # Exercise 1: add a Requires guard so balance never exceeds capacity
        Action(lambda s, amount: prime(s.balance) == s.balance + amount),
    ]:
        self.balance += amount

    def withdraw(self, amount: Positive) -> Annotated[
        Positive,
        Requires(lambda s, amount: amount <= s.balance),
        Action(lambda s, amount: prime(s.balance) == s.balance - amount),
        Ensures(lambda s, amount, result: result == amount),
    ]:
        # Exercise 2: fix the body so it conforms to Action and Ensures
        self.balance -= amount
        return amount - 1


vault_model = Model(Vault, domains={Positive: range(1, 4)})
