---
title: Ghost State, Pure & ActionInvariant
---

Real implementations rarely store full audit histories, yet specifications often need them.
Three constructs make this effortless:

- **<code class="py">Ghost[T]</code><code class="ts">Ghost&lt;T&gt;</code>** declares a
  specification-only variable. Look at `ledger`: the bodies of `deposit` and `withdraw` never
  touch <code class="py">self.ledger</code><code class="ts">this.ledger</code>! The checker
  updates `ledger` from the action predicate while checking the body's real `balance` changes.
- **<code class="py">Pure[T]</code><code class="ts">Pure&lt;T&gt;</code>** marks a
  side-effect-free operator or <span class="py">property</span><span class="ts">getter</span>
  (like `available`) that predicates may read (`s.available`).
- **<code class="py">ActionInvariant</code><code class="ts">actionInvariant</code>** asserts
  <code>□[P]<sub>vars</sub></code>: a step-level invariant over `s.x` and `prime(s.x)`, such as
  <code class="py">ledger_append_only</code><code class="ts">ledgerAppendOnly</code>.

Arrays are compared with `equal(a, b)`, since `===` compares them by reference:
`equal(prime(s.ledger), [...s.ledger, amount])`.
{: .ts }

<div class="callout try" markdown="span">
**Try it:** Click **Check** to explore all 884 states bounded by
<code class="py">len(s.ledger) &lt;= 4</code><code class="ts">s.ledger.length &lt;= 4</code>.
Then change <span class="py">`self.balance -= amount` to
`self.balance -= amount + 1`</span><span class="ts">`this.balance -= amount` to
`this.balance -= amount + 1`</span> and watch conformance catch the drift immediately!
</div>
