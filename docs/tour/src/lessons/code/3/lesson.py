from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Constant, Ensures, Model, Requires, State, Where, prime, spec

Positive = Annotated[int, Where(lambda x: x > 0, "positive")]
NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]


@spec()
@dataclass
class Wallet:
    max_balance: Constant[Positive] = 5
    balance: State[NonNegative] = 0

    def deposit(self, amount: Positive) -> Annotated[
        None,
        Requires(lambda s, amount: s.balance + amount <= s.max_balance),
        Action(lambda s, amount: prime(s.balance) == s.balance + amount),
    ]:
        self.balance += amount

    def spend(self, amount: Positive) -> Annotated[
        Positive,
        Requires(lambda s, amount: amount <= s.balance),
        Action(lambda s, amount: prime(s.balance) == s.balance - amount),
        Ensures(lambda s, amount, result: result == amount),
    ]:
        self.balance -= amount
        return amount


wallet_model = Model(Wallet, domains={Positive: range(1, 4)})
