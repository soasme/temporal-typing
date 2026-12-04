import { action, invariant, Model, spec, type State } from "temporal-typing";

@spec({
  typeOk: invariant((s: DieHard) => 0 <= s.small && s.small <= 3 && 0 <= s.big && s.big <= 5),
  notSolved: invariant((s: DieHard) => s.big !== 4),
})
export class DieHard {
  small: State<number> = 0;
  big: State<number> = 0;

  @action()
  fillSmall(): void {
    this.small = 3;
  }

  @action()
  fillBig(): void {
    this.big = 5;
  }

  @action()
  emptySmall(): void {
    this.small = 0;
  }

  @action()
  emptyBig(): void {
    this.big = 0;
  }

  @action()
  pourSmallToBig(): void {
    const poured = Math.min(this.small, 5 - this.big);
    this.small -= poured;
    this.big += poured;
  }

  @action()
  pourBigToSmall(): void {
    const poured = Math.min(this.big, 3 - this.small);
    this.big -= poured;
    this.small += poured;
  }
}

export const dieHardModel = new Model(DieHard);
