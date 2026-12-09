/**
 * A model's byContract: each contract it names is checked first, then its calls in action bodies are taken by it.
 *
 * Expected:
 *     asWritten: PASS
 *     byContract: PASS
 *     contractFirst: FAIL contract wrong
 *     precondition: FAIL precondition bump
 *     domainLacks: FAIL contract bump
 *     notAContract: ERROR bad-model
 *     noResultDomain: ERROR missing-domain
 */

import { action, contract, invariant, Model, range, requires, spec, type State } from "temporal-typing";

// by its contract, a call may also give x + 2
export const bump = contract(
  { requires: [(x: number) => x >= 0], ensures: [(result: number, x: number) => x < result && result <= x + 2] },
  function bump(x: number): number {
    return x + 1;
  },
);

// breaks its own contract: no model takes its calls by it
export const wrong = contract({ ensures: [(result: number, x: number) => result > x] }, function wrong(x: number): number {
  return x;
});

export const plain = contract({}, function plain(x: number): number {
  return x;
});

export const label = contract({ ensures: [(result: string, _x: number) => result !== ""] }, function label(x: number): string {
  return x > 0 ? "n" : "z";
});

// a predicate runs bump
@spec({ small: invariant((s: Climb) => s.n <= 5), runsBody: invariant((s: Climb) => bump(s.n) === s.n + 1) })
export class Climb {
  n: State<number> = 0;

  @requires((s: Climb) => s.n < 4)
  @action()
  step(): void {
    this.n = bump(this.n);
  }

  @action()
  reset(): void {
    this.n = 0;
  }
}

@spec({})
export class Fall {
  n: State<number> = 0;

  // bump(-1) breaks its precondition
  @action()
  step(): void {
    this.n = bump(this.n - 1);
  }
}

@spec({})
export class Copy {
  n: State<number> = 0;

  @action()
  step(): void {
    this.n = wrong(this.n);
  }
}

// bump's body runs: 0, 1, 2, 3, 4
export const asWritten = new Model(Climb);
// 5 is reached too
export const byContract = new Model(Climb, { domains: { number: range(0, 7) }, byContract: [bump] });
export const contractFirst = new Model(Copy, { domains: { number: range(0, 3) }, byContract: [wrong] });
export const precondition = new Model(Fall, { domains: { number: range(-1, 3) }, byContract: [bump] });
// from 2, bump gives 3 or 4
export const domainLacks = new Model(Climb, { domains: { number: range(0, 3) }, byContract: [bump] });
export const notAContract = new Model(Climb, { byContract: [plain] });
export const noResultDomain = new Model(Climb, { domains: { number: range(0, 7) }, byContract: [label] });
