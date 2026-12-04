import { action, init, invariant, Model, prime, requires, spec, type State } from "temporal-typing";

@spec({
  init: init((s: Counter) => s.x === 0),
  bounded: invariant((s: Counter) => 0 <= s.x && s.x <= 10),
})
export abstract class Counter {
  x!: State<number>;

  @requires((s: Counter) => s.x < 10)
  @action((s: Counter) => prime(s.x) === s.x + 1)
  increment!: () => void;

  @action((s: Counter) => prime(s.x) === 0)
  reset!: () => void;
}

export const counterModel = new Model(Counter);
