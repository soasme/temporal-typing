---
title: Temporal Properties & Stuttering
---

An invariant expresses **safety**: nothing bad ever happens. A property expresses **liveness**:
something good eventually happens.

Level-3 temporal primitives work inside
<span class="py">`Property`</span><span class="ts">`property`</span>:

- `always(p)` — `□p`: `p` holds in every state of the behaviour.
- `eventually(p)` — `◇p`: `p` holds in some state of the behaviour.
- <code class="py">leads_to(p, q)</code><code class="ts">leadsTo(p, q)</code> — `p ~> q`: whenever
  `p` holds, `q` eventually holds.

Now look at `UnfairSemaphore` on the right. It claims
<code class="py">leads_to(s.available == 0, s.available &gt; 0)</code><code class="ts">leadsTo(s.available === 0, s.available &gt; 0)</code>
— whenever the semaphore runs out of permits, a permit will eventually be released. Why does it
**FAIL**?

Because in TLA⁺, <code>□[Next]<sub>vars</sub></code> always permits **stuttering**: the system
is allowed to stop taking steps forever! Without a fairness assumption, the behaviour can reach
`available = 0` and simply sit there forever.

<div class="callout try" markdown="span">
**Try it:** Click **Check** to see the stuttering lasso counterexample. On the next page we'll
fix it with <code class="py">weak_fairness</code><code class="ts">weakFairness</code>!
</div>
