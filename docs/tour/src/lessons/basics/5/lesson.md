---
title: Constants, Assumptions & Levels
---

A <span class="py">`Constant[T]`</span><span class="ts">`Constant<T>`</span> field is fixed by
the `Model` and never changes during execution. An
<span class="py">`Assume(lambda s: ...)`</span><span class="ts">`assume((s) => ...)`</span>
clause checks that the constants supplied to a model make sense before exploring any states.

Every expression in TLA⁺ has a **level**, and each clause enforces its maximum level:

| Level | May use | Clauses |
|---|---|---|
| **0** Constant | constants only | `Assume`, `Where` on `Constant` |
| **1** State | + variables, `enabled` | `Init`, `Invariant`, `Requires`, `Pure` |
| **2** Action | + `prime`, `unchanged`, `result` | `Action`, `ActionInvariant`, `Ensures` |
| **3** Temporal | + `always`, `eventually`, <span class="py">`leads_to`</span><span class="ts">`leadsTo`</span>, fairness | `Property`, `Fairness` |

Using an expression above its clause's level — such as `prime(s.used)` inside an invariant — is
rejected statically as `level-error`.

<div class="callout try" markdown="span">
**Try it:** Change <span class="py">`constants={"limit": 3}` to
`{"limit": 0}`</span><span class="ts">`constants: { limit: 3 }` to `{ limit: 0 }`</span> to
trigger <code>FAIL assumption
<span class="py">positive_limit</span><span class="ts">positiveLimit</span></code>. Then try
putting `prime(s.used)` inside
<span class="py">`within_limit`</span><span class="ts">`withinLimit`</span> to trigger
`ERROR [level-error]`!
</div>
