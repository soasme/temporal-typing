---
title: TLA⁺ Semantics & Verdicts
---

Every specification class defines a TLA⁺ state machine:

<code>Spec ≡ Init ∧ □[Next]<sub>vars</sub> ∧ Fairness</code>
{: .formula }

Here `vars` is every `State` and `Ghost` field, `Init` describes the starting states, `Next` is
the disjunction of all actions, and `Fairness` states scheduler assumptions. Every
<span class="py">`Invariant`, `ActionInvariant`, and
`Property`</span><span class="ts">`invariant`, `actionInvariant`, and `property`</span> is a
claim about `Spec`.

Checking a `Model` produces one of three verdicts:

| Verdict | Meaning |
|---|---|
| <span class="badge pass">PASS</span> | Holds for every reachable state of the finite model (for those constants, domains, and constraints). |
| <span class="badge fail">FAIL</span> | Found a violation, reported with a step-by-step counterexample trace in the terms of your code. |
| <span class="badge err">ERROR</span> | Nothing was checked — a static front-end diagnostic (e.g., level error or missing domain). |

<div class="callout try" markdown="span">
**Try it:** Click **Check** on `Countdown`. It fails
<span class="py">`strictly_positive`</span><span class="ts">`strictlyPositive`</span> because
`step()` reaches `n = 0`! Fix either the invariant (`s.n >= 0`) or the guard (`s.n > 1`) and
check again to see <span class="badge pass">PASS</span>.
</div>
