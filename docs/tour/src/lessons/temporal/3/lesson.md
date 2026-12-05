---
title: Weak Fairness
---

A <span class="py">`Fairness`</span><span class="ts">`fairness`</span> clause tells the checker
what we assume about the scheduler.

<code class="py">weak_fairness(s.release())</code><code class="ts">weakFairness(s.release())</code>
— TLA⁺'s <code>WF<sub>vars</sub>(release)</code> — says: *if `release()` stays continuously
enabled, it must eventually happen.*

Notice the syntax: inside a fairness clause (and `enabled`), actions are written like method
calls on `s` — `s.release()`. <span class="py">You can optionally pass `on=e` to specify a
different TLA⁺ subscript (<code>WF<sub>e</sub>(A)</code>), defaulting to all state and ghost
variables.</span><span class="ts">The subscript is all state and ghost variables.</span>

When `available = 0`, `acquire()` is disabled and `release()` stays continuously enabled until
it fires. So weak fairness on `release()` eliminates the stuttering loop and makes `progress`
hold!

<div class="callout try" markdown="span">
**Try it:** Click **Check** to verify `progress` passes. Then comment out the
<code class="py">fair=Fairness(...)</code><code class="ts">fair: fairness(...)</code> line and
check again to watch the stuttering counterexample return!
</div>
