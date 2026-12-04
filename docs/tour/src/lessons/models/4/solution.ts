import { action, actionInvariant, Model, prime, spec, type State } from "temporal-typing";

@spec({
  nonDecreasing: actionInvariant((s: FixedSpec) => prime(s.x) >= s.x),
})
export class FixedSpec {
  x: State<number> = 0;

  @action()
  step(): void {
    if (this.x < 5) {
      this.x += 1;
    }
  }
}

export const fixedModel = new Model(FixedSpec);
