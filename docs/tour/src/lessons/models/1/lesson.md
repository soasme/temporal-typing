---
title: Refinement (Refines[A])
---

A ring buffer is an efficient circular-array implementation of a bounded FIFO queue. How do we
prove every behaviour of
<code class="py">RingBuffer[T]</code><code class="ts">RingBuffer&lt;T&gt;</code> is a legal
behaviour of
<code class="py">BoundedQueue[T]</code><code class="ts">BoundedQueue&lt;T&gt;</code>?

Write a **refinement mapping** method annotated `-> Refines[BoundedQueue[T]]` returning
`Refines(v=e, ...)` for each abstract constant and variable:
{: .py }

Write a **refinement mapping**: a method decorated `@refines(BoundedQueue)` returning an object
with each abstract constant and variable:
{: .ts }

```py
def refines_queue(self) -> Refines[BoundedQueue[T]]:
    return Refines(
        capacity=self.capacity,
        items=tuple(self.buf[(self.head + i) % self.capacity] for i in range(self.size)),
    )
```

```ts
@refines(BoundedQueue)
refinesQueue() {
  return {
    capacity: this.capacity,
    items: range(0, this.size).map((i) => this.buf[(this.head + i) % this.capacity]),
  };
}
```

The checker verifies `C!Spec => A!Spec` under that mapping: abstract `Init`, stuttering-allowed
`□[A!Next]`, abstract fairness, and every abstract invariant and property (including
<code class="py">makes_space</code><code class="ts">makesSpace</code>!). And because
<code class="py">refines_queue</code><code class="ts">refinesQueue</code> is real code, unit
tests can call it directly too.

<div class="callout try" markdown="span">
**Try it:** Click **Check** to verify all 45 states of `RingBuffer` refine `BoundedQueue`. Then
introduce a wrap-around bug in `pop` — change <span class="py">`(self.head + 1) % self.capacity`
to `(self.head + 2) % self.capacity`</span><span class="ts">`(this.head + 1) % this.capacity` to
`(this.head + 2) % this.capacity`</span> — and watch `FAIL refinement` catch it!
</div>
