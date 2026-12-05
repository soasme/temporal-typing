---
title: Exercise: Traffic Light
---

Time to write your first specification fix!

On the right is a `TrafficLight` whose state is a finite
<span class="py">`Literal["red", "green", "yellow"]`. Two `ActionInvariant`
clauses</span><span class="ts">union `"red" | "green" | "yellow"`. Two `actionInvariant`
clauses</span> constrain every legal transition using `implies(p, q)` (`p => q`):

- <code class="py">no_red_to_yellow</code><code class="ts">noRedToYellow</code>: a red light must
  never jump directly to yellow.
- <code class="py">no_green_to_red</code><code class="ts">noGreenToRed</code>: a green light must
  never jump directly to red.

<div class="callout exercise" markdown="span">
**Exercise:** Click **Check** first to see the failing transition. Then fix `advance()` so the
light cycles properly: `"red" → "green" → "yellow" → "red"`. Click **Check** until you get
<span class="badge pass">PASS (3 states)</span>.
</div>

Stuck? Use **Hint** or **Solution** in the toolbar above the output pane.
