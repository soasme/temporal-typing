import { action, invariant, Model, prime, spec, type State } from "temporal-typing";

@spec({
  // Bug 1: invariant is Level 1 -- it cannot use prime(...)!
  nonDecreasing: invariant((s: BrokenSpec) => prime(s.x) >= s.x),
})
export class BrokenSpec {
  x: State<number> = 0;

  // Bug 2: @action() with no predicate needs a real method body, not a declaration
  @action()
  step!: () => void;
}

export const brokenModel = new Model(BrokenSpec);
