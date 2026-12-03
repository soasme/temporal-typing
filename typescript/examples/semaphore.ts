/**
 * A counting semaphore: each action's body conforms to its declared transition.
 *
 * Expected:
 *     semaphoreModel: PASS
 */

import {
  action,
  assume,
  type Constant,
  ensures,
  fairness,
  init,
  invariant,
  leadsTo,
  Model,
  prime,
  property,
  requires,
  spec,
  type State,
  weakFairness,
} from "temporal-typing";

@spec({
  positiveCapacity: assume((s: Semaphore) => s.capacity > 0),
  init: init((s: Semaphore) => s.available === s.capacity),
  bounded: invariant((s: Semaphore) => 0 <= s.available && s.available <= s.capacity),
  fair: fairness((s: Semaphore) => weakFairness(s.release())),
  progress: property((s: Semaphore) => leadsTo(s.available === 0, s.available > 0)),
})
export class Semaphore {
  available: State<number>;

  constructor(readonly capacity: Constant<number>) {
    this.available = capacity;
  }

  @requires((s: Semaphore) => s.available > 0)
  @action((s: Semaphore) => prime(s.available) === s.available - 1)
  @ensures((_s: Semaphore, result: boolean) => result)
  acquire(): boolean {
    this.available -= 1;
    return true;
  }

  @requires((s: Semaphore) => s.available < s.capacity)
  @action((s: Semaphore) => prime(s.available) === s.available + 1)
  release(): void {
    this.available += 1;
  }
}

export const semaphoreModel = new Model(Semaphore, { constants: { capacity: 3 } });
