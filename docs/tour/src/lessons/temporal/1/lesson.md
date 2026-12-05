---
title: Model Values & Parameterized Actions
---

Concurrent and distributed systems involve multiple processes, nodes, or clients.
<span class="py">Subclass `ModelValue`</span><span class="ts">Name a sort with
`ModelValue`</span> to declare opaque, distinct identities (TLA⁺ model values):

```py
class Proc(ModelValue):
    pass
```

```ts
type Proc = ModelValue<"Proc">;
const p1 = modelValue<Proc>("p1");
```

An action with parameters like
<code class="py">def acquire(self, p: Proc)</code><code class="ts">acquire!: (p: Proc) =&gt; void</code>
is existentially quantified in `Next`: a step may take `acquire(p)` for *any* `p` in the model's
domain for `Proc`.

Inside predicates, <span class="py">Python's `all(...)` and
`any(...)`</span><span class="ts">`forall(set, (p) => ...)` and `exists(set, (p) => ...)`</span>
over finite sets are TLA⁺'s `∀` and `∃`. You can also check whether an action is enabled in the
current state with `enabled(s.acquire(p))` — a Level-1 expression, so it is legal inside an
invariant like <code class="py">never_stuck</code><code class="ts">neverStuck</code>!

<div class="callout try" markdown="span">
**Try it:** Click **Check** to verify all 8 states of the 2-process mutex. Notice how
<span class="py">`s.waiting | {p}` and `s.waiting - {p}` use ordinary Python `frozenset`
operators.</span><span class="ts">`s.waiting.union(new Set([p]))` and
`s.waiting.difference(new Set([p]))` use JavaScript's own `Set` methods, and `equal(a, b)`
compares sets by value.</span>
</div>
