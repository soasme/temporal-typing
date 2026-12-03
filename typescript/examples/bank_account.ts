/**
 * A bank account with refined types, a ghost ledger and an action invariant.
 *
 * Expected:
 *     smallAccountModel: PASS
 */

import {
  action,
  actionInvariant,
  assume,
  type Constant,
  ensures,
  equal,
  type Ghost,
  init,
  invariant,
  Model,
  modifies,
  prime,
  type Pure,
  requires,
  spec,
  type State,
  type Where,
} from "temporal-typing";

const positive = (x: number) => x > 0;
const nonNegative = (x: number) => x >= 0;
type Positive = Where<number, typeof positive>;
type NonNegative = Where<number, typeof nonNegative>;

@spec({
  validOwner: assume((s: BankAccount) => s.owner !== ""),
  init: init((s: BankAccount) => s.balance === 0 && equal(s.ledger, [])),
  withinLimit: invariant((s: BankAccount) => s.balance >= -s.creditLimit),
  ledgerMatchesBalance: invariant((s: BankAccount) => s.ledger.reduce((a, b) => a + b, 0) === s.balance),
  ledgerAppendOnly: actionInvariant((s: BankAccount) => equal(prime(s.ledger).slice(0, s.ledger.length), s.ledger)),
})
export class BankAccount {
  owner!: Constant<string>;
  creditLimit: Constant<NonNegative> = 0;
  balance: State<number> = 0;
  ledger: Ghost<readonly number[]> = [];

  get available(): Pure<NonNegative> {
    return this.balance + this.creditLimit;
  }

  @action((s: BankAccount, amount: Positive) => prime(s.balance) === s.balance + amount && equal(prime(s.ledger), [...s.ledger, amount]))
  @modifies("balance", "ledger")
  deposit(amount: Positive): void {
    this.balance += amount;
  }

  @requires((s: BankAccount, amount: Positive) => amount <= s.available)
  @action((s: BankAccount, amount: Positive) => prime(s.balance) === s.balance - amount && equal(prime(s.ledger), [...s.ledger, -amount]))
  @ensures((s: BankAccount, result: Positive, amount: Positive) => result === amount)
  @modifies("balance", "ledger")
  withdraw(amount: Positive): Positive {
    this.balance -= amount;
    return amount;
  }
}

export const smallAccountModel = new Model(BankAccount, {
  constants: { owner: "alice", creditLimit: 2 },
  domains: { Positive: [1, 2, 3] },
  stateConstraint: (s) => s.ledger.length <= 4,
});
