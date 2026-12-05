---
title: Front-End Diagnostics & Subset
---

Before any backend runs, the front-end
(<code class="py">python -m temporal_typing PATH ...</code><code class="ts">npx temporal-typing PATH ...</code>)
reads your source and rejects anything no checker could verify soundly — always in the terms of
your code, with a diagnostic code and `file:line`:

- `level-error` — e.g., `prime(...)` inside an invariant.
- `no-transition` — <span class="py">`Action()` on a method whose body is
  `...`</span><span class="ts">`@action()` with no predicate on an action with no body</span>.
- `no-init`, `missing-domain`, `bad-binding`, `misplaced-clause`.
- `unsupported` — constructs outside the verifiable Python subset (such as float division `/`
  instead of `//`, `try`, `with`, or I/O).
  {: .py }
- `unsupported` — constructs outside the verifiable TypeScript subset (such as `a / b` instead of
  `Math.floor(a / b)`, `==`, `null`, or iterating a `Set`). A type error `tsc` reports refuses
  the file, too.
  {: .ts }

<div class="callout exercise" markdown="span">
**Exercise — Fix the Diagnostics:** The spec on the right has two bugs, and **Check** reports
one of them at a time. Fix both: <br>1. Change <span class="py">`Invariant` to
`ActionInvariant`</span><span class="ts">`invariant` to `actionInvariant`</span> (and import
it). <br>2. Give `step` a real body (e.g.,
<span class="py">`if self.x < 5: self.x += 1`</span><span class="ts">`step(): void { if (this.x < 5) this.x += 1; }`</span>).
<br>Click **Check** until you get <span class="badge pass">PASS</span>!
</div>
