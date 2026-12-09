/**
 * A cover is a state the model must reach: decided once the search is complete with no other failure.
 *
 * Expected:
 *     reached: PASS
 *     guardedAway: FAIL cover canFill
 *     constrainedAway: FAIL cover canFill
 *     initial: PASS
 *     failureFirst: FAIL invariant small
 *     primed: ERROR level-error
 */

import { action, type Constant, cover, init, invariant, Model, prime, requires, spec, type State } from "temporal-typing";

@spec({ canFill: cover((s: Tank) => s.n === s.cap), canEmpty: cover((s: Tank) => s.n === 0) })
export class Tank {
  cap: Constant<number> = 3;
  limit: Constant<number> = 3;
  n: State<number> = 0;

  @requires((s: Tank) => s.n < s.limit)
  @action()
  fill(): void {
    this.n += 1;
  }

  @requires((s: Tank) => s.n > 0)
  @action()
  drain(): void {
    this.n -= 1;
  }
}

@spec({ small: invariant((s: Counter) => s.n < 2), never: cover((s: Counter) => s.n === 9) })
export class Counter {
  n: State<number> = 0;

  @action()
  inc(): void {
    this.n = (this.n + 1) % 3;
  }
}

@spec({ start: init((s: Start) => s.n === 0 || s.n === 4), atFour: cover((s: Start) => s.n === 4) })
export class Start {
  n!: State<number>;

  @action()
  stay(): void {}
}

@spec({ changes: cover((s: Primed) => prime(s.n) !== s.n) })
export class Primed {
  n: State<number> = 0;

  @action()
  stay(): void {}
}

export const reached = new Model(Tank);
// the guard stops at 2: never full
export const guardedAway = new Model(Tank, { constants: { limit: 2 } });
// full is checked, but not reached
export const constrainedAway = new Model(Tank, { stateConstraint: (s) => s.n < 3 });
export const initial = new Model(Start);
// n === 2 breaks small before the search could decide never
export const failureFirst = new Model(Counter);
export const primed = new Model(Primed);
