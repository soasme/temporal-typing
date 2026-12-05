---
title: Code as Its Own Specification
---

You do not have to write every transition twice. Give a method a real body and
<span class="py">`Action()`</span><span class="ts">`@action()`</span> with no predicate, and the
checker uses the **method body itself** as the transition.

Everything inside the body keeps its exact Python semantics: floor division (`//`), negative
indexing, short-circuiting `and`/`or`, and mutation of state attributes. An `assert` statement
inside an action body is verified across every reachable state — a failing `assert` is reported
as `FAIL assertion`, and a `raise` on a reachable path fails too.
{: .py }

Everything inside the body keeps its exact JavaScript semantics: `%` as the remainder of
truncation, short-circuiting `&&`/`||`, truthiness, and mutation of state fields. A `number`
holds integers: a fraction is refused, and arithmetic past the safe integers fails. An
`assert(...)` (imported from `temporal-typing`) inside an action body is verified across every
reachable state — a failing one is reported as `FAIL assertion`. A `throw` before the state
changes means the step is not taken.
{: .ts }

<div class="callout try" markdown="span">
**Try it:** Remove
<span class="py">`Requires(lambda s: s.x > 0),`</span><span class="ts">`@requires((s: Counter) => s.x > 0)`</span>
from `decrement` and click **Check**. From the initial state `x = 0`, `decrement()` immediately
hits <span class="py">`assert self.x >= 0`</span><span class="ts">`assert(this.x >= 0)`</span>
and fails with an `assertion` trace!
</div>
