import { action, assume, type Constant, invariant, Model, prime, requires, spec, type State } from "temporal-typing";

@spec({
  positiveLimit: assume((s: RateLimiter) => s.limit > 0),
  withinLimit: invariant((s: RateLimiter) => 0 <= s.used && s.used <= s.limit),
})
export class RateLimiter {
  limit!: Constant<number>;
  used: State<number> = 0;

  @requires((s: RateLimiter) => s.used < s.limit)
  @action()
  allow(): void {
    this.used += 1;
  }

  @action()
  resetWindow(): void {
    this.used = 0;
  }
}

export const limiterModel = new Model(RateLimiter, { constants: { limit: 3 } });
