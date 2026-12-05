---
title: Exercise: Conforming Vault
---

Let's put refined types, guards, invariants, and conformance together.

`Vault` holds a non-negative balance up to `capacity = 4`. Right now it has **two bugs**:

1. `deposit` has no guard preventing `balance` from exceeding `capacity` (violating
   <code class="py">within_cap</code><code class="ts">withinCap</code>).
2. `withdraw` returns `amount - 1` instead of `amount` (violating its
   <span class="py">`Ensures`</span><span class="ts">`@ensures`</span> and return type
   `Positive`).

<div class="callout exercise" markdown="span">
**Exercise:** Click **Check** to inspect the failure, then: <br>1. Add
<span class="py">`Requires(lambda s, amount: s.balance + amount <= s.capacity),` to
`deposit`</span><span class="ts">`@requires((s: Vault, amount: Positive) => s.balance + amount <= s.capacity)`
above `deposit`</span>. <br>2. Fix `withdraw` so it returns `amount`. <br>Click **Check** until
you see <span class="badge pass">PASS (5 states)</span>.
</div>
