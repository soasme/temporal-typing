import { action, invariant, Model, requires, spec, type State } from "temporal-typing";

@spec({
  strictlyPositive: invariant((s: Countdown) => s.n > 0),
})
export class Countdown {
  n: State<number> = 3;

  @requires((s: Countdown) => s.n > 0)
  @action()
  step(): void {
    this.n -= 1;
  }
}

export const countdownModel = new Model(Countdown, { checkDeadlock: false });
