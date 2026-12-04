import { action, type Constant, ensures, Model, prime, range, requires, spec, type State, type Where } from "temporal-typing";

const positive = (x: number) => x > 0;
const nonNegative = (x: number) => x >= 0;
type Positive = Where<number, typeof positive>;
type NonNegative = Where<number, typeof nonNegative>;

@spec({})
export class Wallet {
  maxBalance: Constant<Positive> = 5;
  balance: State<NonNegative> = 0;

  @requires((s: Wallet, amount: Positive) => s.balance + amount <= s.maxBalance)
  @action((s: Wallet, amount: Positive) => prime(s.balance) === s.balance + amount)
  deposit(amount: Positive): void {
    this.balance += amount;
  }

  @requires((s: Wallet, amount: Positive) => amount <= s.balance)
  @action((s: Wallet, amount: Positive) => prime(s.balance) === s.balance - amount)
  @ensures((_s: Wallet, result: Positive, amount: Positive) => result === amount)
  spend(amount: Positive): Positive {
    this.balance -= amount;
    return amount;
  }
}

export const walletModel = new Model(Wallet, { domains: { Positive: range(1, 4) } });
