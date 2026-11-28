"""A bank account with refined types, a ghost ledger and an action invariant.

Expected:
    small_account_model: PASS
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    ActionInvariant,
    Assume,
    Constant,
    Ensures,
    Ghost,
    Init,
    Invariant,
    Model,
    Modifies,
    Pure,
    Requires,
    State,
    Where,
    prime,
    spec,
)

Positive = Annotated[int, Where(lambda x: x > 0, "positive")]
NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]


@spec(
    valid_owner=Assume(lambda s: s.owner != ""),
    init=Init(lambda s: s.balance == 0 and s.ledger == ()),
    within_limit=Invariant(lambda s: s.balance >= -s.credit_limit),
    ledger_matches_balance=Invariant(lambda s: sum(s.ledger) == s.balance),
    ledger_append_only=ActionInvariant(lambda s: prime(s.ledger)[: len(s.ledger)] == s.ledger),
)
@dataclass
class BankAccount:
    owner: Constant[str]
    credit_limit: Constant[NonNegative] = 0
    balance: State[int] = 0
    ledger: Ghost[tuple[int, ...]] = ()

    @property
    def available(self) -> Pure[NonNegative]:
        return self.balance + self.credit_limit

    def deposit(self, amount: Positive) -> Annotated[
        None,
        Action(
            lambda s, amount: prime(s.balance) == s.balance + amount
            and prime(s.ledger) == s.ledger + (amount,)
        ),
        Modifies("balance", "ledger"),
    ]:
        self.balance += amount

    def withdraw(self, amount: Positive) -> Annotated[
        Positive,
        Requires(lambda s, amount: amount <= s.available, "sufficient funds"),
        Action(
            lambda s, amount: prime(s.balance) == s.balance - amount
            and prime(s.ledger) == s.ledger + (-amount,)
        ),
        Ensures(lambda s, amount, result: result == amount),
        Modifies("balance", "ledger"),
    ]:
        self.balance -= amount
        return amount


small_account_model = Model(
    BankAccount,
    constants={"owner": "alice", "credit_limit": 2},
    domains={Positive: range(1, 4)},
    state_constraint=lambda s: len(s.ledger) <= 4,
)
