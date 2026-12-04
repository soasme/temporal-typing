import { action, assume, type Constant, ensures, init, invariant, Model, modifies, prime, requires, spec, type State } from "temporal-typing";

@spec({
  positiveCapacity: assume((s: Semaphore) => s.capacity > 0),
  init: init((s: Semaphore) => s.available === s.capacity),
  bounded: invariant((s: Semaphore) => 0 <= s.available && s.available <= s.capacity),
})
export class Semaphore {
  available: State<number>;

  constructor(readonly capacity: Constant<number>) {
    this.available = capacity;
  }

  @requires((s: Semaphore) => s.available > 0)
  @action((s: Semaphore) => prime(s.available) === s.available - 1)
  @ensures((_s: Semaphore, result: boolean) => result === true)
  @modifies("available")
  acquire(): boolean {
    this.available -= 1;
    return true;
  }

  @requires((s: Semaphore) => s.available < s.capacity)
  @action((s: Semaphore) => prime(s.available) === s.available + 1)
  @modifies("available")
  release(): void {
    this.available += 1;
  }
}

export const semaphoreModel = new Model(Semaphore, { constants: { capacity: 3 } });
