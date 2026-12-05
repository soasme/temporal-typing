---
title: Strong Fairness
---

Weak fairness is not always enough.

Suppose three processes compete for a `Mutex`. Process `p1` enters `waiting`, while `p2`
repeatedly requests, acquires, and releases the lock. Whenever `p2` holds the lock,
`acquire(p1)` is *disabled* — so `acquire(p1)` is never *continuously* enabled! Under weak
fairness alone, `p1` can starve forever.

**<code class="py">strong_fairness(s.acquire(p))</code><code class="ts">strongFairness(s.acquire(p))</code>**
— TLA⁺'s <code>SF<sub>vars</sub>(acquire(p))</code> — says: *if an action is enabled infinitely
often (even if repeatedly interrupted), it must eventually happen.*

Combined with
<code class="py">weak_fairness(s.release(p))</code><code class="ts">weakFairness(s.release(p))</code>,
strong fairness on `acquire` proves
<code class="py">starvation_free</code><code class="ts">starvationFree</code>: every waiting
process eventually becomes the holder.

<div class="callout try" markdown="span">
**Try it:** Click **Check** to verify
<code class="py">starvation_free</code><code class="ts">starvationFree</code> passes across all
20 states. Now replace <span class="py">`strong_fairness` with
`weak_fairness`</span><span class="ts">`strongFairness` with `weakFairness`</span> in the `fair`
clause and click **Check** — watch the checker produce the exact starvation cycle where `p1`
waits forever while `p2` hogs the lock!
</div>
