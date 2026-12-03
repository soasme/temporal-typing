/**
 * Function contracts: each body is checked against its requires and ensures.
 *
 * A function contract is checked over the domains its model gives; the result
 * holds for those arguments only.
 *
 * Expected:
 *     sqrtModel: PASS
 *     searchModel: PASS
 *     clampModel: PASS
 */

import { contract, implies, Model, range, type Where } from "temporal-typing";

const nonNegative = (x: number) => x >= 0;
type NonNegative = Where<number, typeof nonNegative>;

const sorted = (xs: readonly number[]) => range(0, xs.length - 1).every((i) => xs[i]! <= xs[i + 1]!);
type SortedInts = Where<readonly number[], typeof sorted>;

/** The largest r with r * r <= n. */
export const integerSqrt = contract(
  { ensures: [(result: NonNegative, n: NonNegative) => result * result <= n && n < (result + 1) * (result + 1)] },
  function integerSqrt(n: NonNegative): NonNegative {
    let lo = 0;
    let hi = n;
    while (lo <= hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (mid * mid <= n) lo = mid + 1;
      else hi = mid - 1;
    }
    return hi;
  },
);

/** An index of target in xs, or undefined. */
export const binarySearch = contract(
  {
    ensures: [
      (result: NonNegative | undefined, xs: SortedInts, target: number) =>
        (result === undefined && !xs.includes(target)) || (result !== undefined && xs[result] === target),
    ],
  },
  function binarySearch(xs: SortedInts, target: number): NonNegative | undefined {
    let lo = 0;
    let hi = xs.length - 1;
    while (lo <= hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (xs[mid] === target) return mid;
      if (xs[mid]! < target) lo = mid + 1;
      else hi = mid - 1;
    }
    return undefined;
  },
);

/** value, moved into [low, high]. */
export const clamp = contract(
  {
    requires: [(_value: number, low: number, high: number) => low <= high],
    ensures: [(result: number, value: number, low: number, high: number) => low <= result && result <= high && implies(low <= value && value <= high, result === value)],
  },
  function clamp(value: number, low: number, high: number): number {
    if (value < low) return low;
    if (value > high) return high;
    return value;
  },
);

export const sqrtModel = new Model(integerSqrt, { domains: { NonNegative: range(0, 50) } });
export const searchModel = new Model(binarySearch, {
  domains: { SortedInts: [[], [1], [1, 3], [1, 3, 5], [2, 2, 4], [-1, 0, 0, 7]], number: range(-2, 8) },
});
export const clampModel = new Model(clamp, { domains: { number: range(-3, 4) } });
