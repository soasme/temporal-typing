import { action, assert, invariant, Model, requires, spec, type State } from "temporal-typing";

@spec({ bounded: invariant((s: Counter) => 0 <= s.x && s.x <= 5) })
export class Counter {
  x: State<number> = 0;

  @requires((s: Counter) => s.x < 5)
  @action()
  increment(): void {
    this.x += 1;
  }

  @requires((s: Counter) => s.x > 0)
  @action()
  decrement(): void {
    this.x -= 1;
    assert(this.x >= 0);
  }
}

export const counterModel = new Model(Counter);
