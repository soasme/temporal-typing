---
title: Refined Types (Where)
---

<span class="py">`Annotated[T, Where(predicate, "name")]`</span><span class="ts">`Where<T, typeof predicate>`</span>
defines a refined type — the set comprehension `{x ∈ T : predicate(x)}`. Define it once, and its
meaning adapts to wherever you use it:

| Position | Meaning |
|---|---|
| <code class="py">c: Constant[Positive]</code><code class="ts">c: Constant&lt;Positive&gt;</code> | An assumption: `ASSUME p(c)` |
| <code class="py">v: State[NonNegative]</code><code class="ts">v: State&lt;NonNegative&gt;</code> | An invariant: `□p(v)` |
| <code class="py">def f(self, x: Positive)</code><code class="ts">f(x: Positive)</code> | A parameter guard: only matching inputs are explored |
| <code class="py">-&gt; Annotated[Positive, ...]</code><code class="ts">f(...): Positive</code> | A return obligation on `result` |

Look at `Wallet` on the right: <code>@spec(<span class="ts">{}</span>)</code> doesn't even need
an explicit invariant for `balance >= 0` — the type
<span class="py">`State[NonNegative]`</span><span class="ts">`State<NonNegative>`</span> carries
that invariant automatically!

<div class="callout try" markdown="span">
**Try it:** Remove
<span class="py">`Requires(lambda s, amount: amount <= s.balance),`</span><span class="ts">`@requires((s: Wallet, amount: Positive) => amount <= s.balance)`</span>
from `spend` and click **Check**. Even with an empty
<code>@spec(<span class="ts">{}</span>)</code>,
<span class="py">`State[NonNegative]`</span><span class="ts">`State<NonNegative>`</span> catches
the negative balance!
</div>
