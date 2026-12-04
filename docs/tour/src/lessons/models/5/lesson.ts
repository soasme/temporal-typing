import { action, invariant, Model, prime, requires, spec, type State } from "temporal-typing";

@spec({
  inBounds: invariant((s: Playground) => 0 <= s.count && s.count <= 10),
})
export class Playground {
  count: State<number> = 0;

  @requires((s: Playground) => s.count < 10)
  @action((s: Playground) => prime(s.count) === s.count + 1)
  inc(): void {
    this.count += 1;
  }

  @action((s: Playground) => prime(s.count) === 0)
  reset(): void {
    this.count = 0;
  }
}

export const playgroundModel = new Model(Playground);
