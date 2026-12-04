import { action, assume, type Constant, fairness, init, invariant, leadsTo, Model, prime, property, requires, spec, type State, weakFairness } from "temporal-typing";

@spec({
  positiveCapacity: assume((s: FairSemaphore) => s.capacity > 0),
  init: init((s: FairSemaphore) => s.available === s.capacity),
  bounded: invariant((s: FairSemaphore) => 0 <= s.available && s.available <= s.capacity),
  fair: fairness((s: FairSemaphore) => weakFairness(s.release())),
  progress: property((s: FairSemaphore) => leadsTo(s.available === 0, s.available > 0)),
})
export class FairSemaphore {
  capacity!: Constant<number>;
  available!: State<number>;

  @requires((s: FairSemaphore) => s.available > 0)
  @action((s: FairSemaphore) => prime(s.available) === s.available - 1)
  acquire(): void {
    this.available -= 1;
  }

  @requires((s: FairSemaphore) => s.available < s.capacity)
  @action((s: FairSemaphore) => prime(s.available) === s.available + 1)
  release(): void {
    this.available += 1;
  }
}

export const fairModel = new Model(FairSemaphore, { constants: { capacity: 2 } });
