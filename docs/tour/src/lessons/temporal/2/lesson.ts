import { action, assume, type Constant, init, invariant, leadsTo, Model, prime, property, requires, spec, type State } from "temporal-typing";

@spec({
  positiveCapacity: assume((s: UnfairSemaphore) => s.capacity > 0),
  init: init((s: UnfairSemaphore) => s.available === s.capacity),
  bounded: invariant((s: UnfairSemaphore) => 0 <= s.available && s.available <= s.capacity),
  progress: property((s: UnfairSemaphore) => leadsTo(s.available === 0, s.available > 0)),
})
export class UnfairSemaphore {
  capacity!: Constant<number>;
  available!: State<number>;

  @requires((s: UnfairSemaphore) => s.available > 0)
  @action((s: UnfairSemaphore) => prime(s.available) === s.available - 1)
  acquire(): void {
    this.available -= 1;
  }

  @requires((s: UnfairSemaphore) => s.available < s.capacity)
  @action((s: UnfairSemaphore) => prime(s.available) === s.available + 1)
  release(): void {
    this.available += 1;
  }
}

export const unfairModel = new Model(UnfairSemaphore, { constants: { capacity: 2 } });
