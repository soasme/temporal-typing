---
title: Symmetry, Constraints & Slicing
---

Real state spaces grow exponentially with the number of nodes or processes. `Model` gives you
four precision tools to keep checking fast and sound:

- **<code class="py">Symmetry(S)</code><code class="ts">symmetry(n1, n2, n3)</code>**: tells the
  checker that permuting a set of model values maps behaviours to behaviours (TLC's `SYMMETRY`),
  collapsing symmetric states into one. Because symmetry reduction is unsound for liveness, it
  is automatically dropped (with a `symmetry-dropped` warning) when a model checks any property
  or refinement.
- **Slicing**: pass <span class="py">`actions=(...)`, `invariants=(...)`, or
  `properties=()`</span><span class="ts">`actions: [...]`, `invariants: [...]`, or
  `properties: []`</span> to check a subset by name — e.g., a fast safety-only model with
  symmetry alongside a full liveness model!
- **<code class="py">state_constraint</code><code class="ts">stateConstraint</code> /
  <code class="py">action_constraint</code><code class="ts">actionConstraint</code>**: bound
  otherwise-infinite state spaces (verdicts explicitly note the constraint).
- **<code class="py">check_deadlock=False</code><code class="ts">checkDeadlock: false</code>**:
  allow valid terminating states.

<div class="callout try" markdown="span">
**Try it:** Click **Check** to compare
<code class="py">full_model</code><code class="ts">fullModel</code> (8 states) against
<code class="py">safety_model</code><code class="ts">safetyModel</code> (4 states under
symmetry!). Now delete
<code class="py">properties=(),</code><code class="ts">properties: [],</code> from
<code class="py">safety_model</code><code class="ts">safetyModel</code> and click **Check** to
see the `WARN [symmetry-dropped]` diagnostic!
</div>
