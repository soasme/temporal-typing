---
title: Case Study: Two-Phase Commit
---

Here is a complete distributed protocol in ~90 lines of code: Lamport's **Two-Phase Commit**.

A transaction manager (`tm_state`) coordinates a set of resource managers (`rms`), each stored
in a finite map `dict[RM, RMState]` updated with Python's dict spread syntax
`{**s.rm_state, r: "prepared"}`:
{: .py }

A transaction manager (`tmState`) coordinates a set of resource managers (`rms`), each stored in
a finite map `ReadonlyMap<RM, RMState>` updated as a copy,
`new Map(s.rmState).set(r, "prepared")`, and compared with `equal`:
{: .ts }

- **Safety (`consistent`)**: no resource manager commits while another aborts.
- **Safety
  (<code class="py">commit_requires_all_prepared</code><code class="ts">commitRequiresAllPrepared</code>)**:
  the TM never commits unless every RM has prepared.
- **Liveness
  (<code class="py">decision_propagates</code><code class="ts">decisionPropagates</code>)**:
  once the TM commits, every RM eventually commits.

Because a finished transaction has no more actions enabled, we set
<code class="py">check_deadlock=False</code><code class="ts">checkDeadlock: false</code> on the
model.

<div class="callout exercise" markdown="span">
**Explore &amp; Break It:** First click **Check** to verify all 38 states pass. Then try
weakening <span class="py">`tm_commit`'s guard by removing
`and s.tm_prepared == s.rms`</span><span class="ts">`tmCommit`'s guard by removing
`&& equal(s.tmPrepared, s.rms)`</span> — click **Check** to see the checker find a premature
commit! (Or remove <span class="py">`rm_rcv_commit`'s fairness to break
`decision_propagates`.)</span><span class="ts">`rmRcvCommit`'s fairness to break
`decisionPropagates`.)</span>
</div>
