import { contract, implies, Model, range, type Where } from "temporal-typing";

const nonNegative = (x: number) => x >= 0;
type NonNegative = Where<number, typeof nonNegative>;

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

export const clampModel = new Model(clamp, { domains: { number: range(-3, 4) } });
export const sqrtModel = new Model(integerSqrt, { domains: { NonNegative: range(0, 50) } });
