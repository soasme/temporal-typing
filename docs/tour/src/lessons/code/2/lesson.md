---
title: Conformance: Code Meets Spec
---

What happens when you give an action **both** a predicate
(<span class="py">`Action(predicate)`</span><span class="ts">`@action(predicate)`</span>) *and*
a method body?

That declares a **conformance obligation**. In every reachable state, for every argument where
its guard holds, the checker verifies that the step produced by running the body:

- satisfies the <span class="py">`Action`</span><span class="ts">`@action`</span> predicate,
- satisfies every <span class="py">`Ensures`</span><span class="ts">`@ensures`</span> clause
  (where `result` binds the return value),
- changes only the variables permitted by
  <span class="py">`Modifies`</span><span class="ts">`@modifies`</span>, and
- satisfies every `assert` it reaches.

If someone edits the implementation later and forgets the spec (or vice versa), the check fails
immediately with the exact state and action where the two part ways.

<div class="callout try" markdown="span">
**Try it:** Change <span class="py">`self.available -= 1` to `self.available -= 2` (or change
`return True` to `return False`)</span><span class="ts">`this.available -= 1` to
`this.available -= 2` (or change `return true` to `return false`)</span> and click **Check** to
see a `FAIL conformance` report!
</div>
