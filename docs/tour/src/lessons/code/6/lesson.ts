import { action, type Constant, ensures, invariant, Model, prime, range, requires, spec, type State, type Where } from "temporal-typing";

const positive = (x: number) => x > 0;
const nonNegative = (x: number) => x >= 0;
type Positive = Where<number, typeof positive>;
type NonNegative = Where<number, typeof nonNegative>;

@spec({ withinCap: invariant((s: Vault) => s.balance <= s.capacity) })
export class Vault {
  capacity: Constant<Positive> = 4;
  balance: State<NonNegative> = 0;

  // Exercise 1: add a @requires guard so balance never exceeds capacity
  @action((s: Vault, amount: Positive) => prime(s.balance) === s.balance + amount)
  deposit(amount: Positive): void {
    this.balance += amount;
  }

  @requires((s: Vault, amount: Positive) => amount <= s.balance)
  @action((s: Vault, amount: Positive) => prime(s.balance) === s.balance - amount)
  @ensures((_s: Vault, result: Positive, amount: Positive) => result === amount)
  withdraw(amount: Positive): Positive {
    // Exercise 2: fix the body so it conforms to @action and @ensures
    this.balance -= amount;
    return amount - 1;
  }
}

export const vaultModel = new Model(Vault, { domains: { Positive: range(1, 4) } });
