/**
 * DieHard: measure 4 gallons with a 3-gallon jug and a 5-gallon jug.
 *
 * Two forms of one specification: `DieHardSpec` declares each action's
 * transition, and `DieHard` is ordinary TypeScript whose method bodies are
 * the transitions. `notSolved` is meant to fail: its counterexample is the
 * solution.
 *
 * Expected:
 *     specModel: FAIL invariant notSolved
 *     implModel: FAIL invariant notSolved
 */

import { action, init, invariant, Model, prime, spec, type State } from "temporal-typing";

@spec({
  init: init((s: DieHardSpec) => s.small === 0 && s.big === 0),
  typeOk: invariant((s: DieHardSpec) => 0 <= s.small && s.small <= 3 && 0 <= s.big && s.big <= 5),
  notSolved: invariant((s: DieHardSpec) => s.big !== 4),
})
export abstract class DieHardSpec {
  small!: State<number>;
  big!: State<number>;

  @action((s: DieHardSpec) => prime(s.small) === 3)
  fillSmall!: () => void;

  @action((s: DieHardSpec) => prime(s.big) === 5)
  fillBig!: () => void;

  @action((s: DieHardSpec) => prime(s.small) === 0)
  emptySmall!: () => void;

  @action((s: DieHardSpec) => prime(s.big) === 0)
  emptyBig!: () => void;

  @action(
    (s: DieHardSpec) =>
      prime(s.small) === s.small - Math.min(s.small, 5 - s.big) && prime(s.big) === s.big + Math.min(s.small, 5 - s.big),
  )
  pourSmallToBig!: () => void;

  @action(
    (s: DieHardSpec) =>
      prime(s.big) === s.big - Math.min(s.big, 3 - s.small) && prime(s.small) === s.small + Math.min(s.big, 3 - s.small),
  )
  pourBigToSmall!: () => void;
}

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

export const specModel = new Model(DieHardSpec);
export const implModel = new Model(DieHard);
