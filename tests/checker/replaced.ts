/**
 * An action a decorator replaces, and one the prototype is given, as the module is imported: the front-end reads the methods as written, which never run, so it refuses them.
 *
 * Expected:
 *     replaced: ERROR unsupported
 */

import { action, invariant, Model, spec, type State } from "temporal-typing";

function overdraw(this: Account, amount: number): void {
  this.balance -= amount;
}

function replace(_f: (this: Account, amount: number) => void, _c: ClassMethodDecoratorContext): (this: Account, amount: number) => void {
  return overdraw;
}

@spec({ nonNegative: invariant((s: Account) => s.balance >= 0) })
export class Account {
  balance: State<number> = 0;

  @action()
  deposit(amount: number): void {
    if (this.balance < 3) this.balance += amount;
  }

  @replace
  @action()
  withdraw(amount: number): void {
    if (amount <= this.balance) this.balance -= amount;
  }

  @action()
  close(amount: number): void {
    if (amount <= this.balance) this.balance -= amount;
  }
}

Account.prototype.close = overdraw;

export const replaced = new Model(Account, { domains: { number: [1, 2] } });
