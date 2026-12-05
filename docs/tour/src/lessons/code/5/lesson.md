---
title: Function Contracts
---

Not every specification is a state machine. <span class="py">A module-level function whose
return type carries `Requires` or `Ensures`</span><span class="ts">A function wrapped in
`contract({ requires, ensures }, function f() {...})`</span> is a **function contract**.

Its predicates bind the function's parameters **by name** (and `result` in `Ensures`), and a
predicate may omit parameters it does not need. For every argument tuple in the model's
`domains` where every `Requires` and parameter `Where` holds, the checker verifies that the body
returns without error and satisfies every `Ensures` and return-type `Where`.
{: .py }

Its predicates bind the function's parameters **by position**; an `ensures` predicate takes the
`result` first. For every argument tuple in the model's `domains` where every `requires` and
parameter `Where` holds, the checker verifies that the body returns without error and satisfies
every `ensures` and return-type `Where`.
{: .ts }

Notice `implies(p, q)` in `clamp`: it expresses logical implication
(<code class="py">not p or q</code><code class="ts">!p || q</code>) cleanly in predicates.

<div class="callout try" markdown="span">
**Try it:** Click **Check** to exhaustively verify both `clamp` (343 input tuples) and
<code class="py">integer_sqrt</code><code class="ts">integerSqrt</code> (50 inputs). Then
introduce an off-by-one bug in `clamp` — e.g., change `return low` to `return low - 1` — and
watch the checker print the exact failing arguments!
</div>
