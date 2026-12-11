/**
 * A bounded FIFO queue, and a ring buffer that refines it.
 *
 * `BoundedQueue` declares the abstract behaviour. `RingBuffer` is ordinary
 * TypeScript; `refinesQueue` maps its state onto the queue's, and the checker
 * checks every behaviour of the ring buffer is one of the queue, fairness
 * included.
 *
 * Expected:
 *     ringBufferModel: PASS
 */

import {
  action,
  assert,
  type Constant,
  cover,
  ensures,
  equal,
  fairness,
  forall,
  init,
  invariant,
  leadsTo,
  Model,
  type ModelValue,
  modelValue,
  modifies,
  prime,
  property,
  range,
  refines,
  requires,
  spec,
  type State,
  type Where,
  weakFairness,
} from "temporal-typing";

const positive = (x: number) => x > 0;
type Positive = Where<number, typeof positive>;

@spec({
  init: init((s: BoundedQueue<unknown>) => equal(s.items, [])),
  bounded: invariant((s: BoundedQueue<unknown>) => s.items.length <= s.capacity),
  fair: fairness((s: BoundedQueue<unknown>) => weakFairness(s.pop())),
  makesSpace: property((s: BoundedQueue<unknown>) => leadsTo(s.items.length === s.capacity, s.items.length < s.capacity)),
})
export abstract class BoundedQueue<T> {
  capacity!: Constant<Positive>;
  items!: State<readonly T[]>;

  @requires((s: BoundedQueue<T>, _item: T) => s.items.length < s.capacity)
  @action((s: BoundedQueue<T>, item: T) => equal(prime(s.items), [...s.items, item]))
  push!: (item: T) => void;

  @requires((s: BoundedQueue<T>) => s.items.length > 0)
  @action((s: BoundedQueue<T>) => equal(prime(s.items), s.items.slice(1)))
  @ensures((s: BoundedQueue<T>, result: T) => equal(result, s.items[0]))
  pop!: () => T;
}

@spec({
  init: init((s: RingBuffer<unknown>) => equal(s.buf, range(0, s.capacity).map(() => undefined)) && s.head === 0 && s.size === 0),
  shape: invariant(
    (s: RingBuffer<unknown>) => s.buf.length === s.capacity && 0 <= s.head && s.head < s.capacity && 0 <= s.size && s.size <= s.capacity,
  ),
  slots: invariant((s: RingBuffer<unknown>) =>
    forall(range(0, s.capacity), (i) => (s.buf[(s.head + i) % s.capacity] === undefined) === (i >= s.size)),
  ),
  fair: fairness((s: RingBuffer<unknown>) => weakFairness(s.pop())),
  fills: cover((s: RingBuffer<unknown>) => s.size === s.capacity),
})
export class RingBuffer<T> {
  buf: State<readonly (T | undefined)[]>;
  head: State<number> = 0;
  size: State<number> = 0;

  constructor(readonly capacity: Constant<Positive>) {
    this.buf = range(0, capacity).map(() => undefined);
  }

  @requires((s: RingBuffer<T>, _item: T) => s.size < s.capacity)
  @action()
  push(item: T): void {
    const buf = [...this.buf];
    buf[(this.head + this.size) % this.capacity] = item;
    this.buf = buf;
    this.size += 1;
  }

  @requires((s: RingBuffer<T>) => s.size > 0)
  @action()
  @modifies("buf", "head", "size")
  @ensures((s: RingBuffer<T>, result: T) => equal(result, s.buf[s.head]))
  pop(): T {
    const item = this.buf[this.head];
    assert(item !== undefined);
    const buf = [...this.buf];
    buf[this.head] = undefined;
    this.buf = buf;
    this.head = (this.head + 1) % this.capacity;
    this.size -= 1;
    return item;
  }

  @refines(BoundedQueue)
  refinesQueue() {
    return {
      capacity: this.capacity,
      items: range(0, this.size).map((i) => this.buf[(this.head + i) % this.capacity]),
    };
  }
}

/** A queue element. */
type Elem = ModelValue<"Elem">;

export const ringBufferModel = new Model(RingBuffer, {
  constants: { capacity: 3 },
  domains: { T: new Set([modelValue<Elem>("e1"), modelValue<Elem>("e2")]) },
});
