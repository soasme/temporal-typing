---
title: Actions, Guards, and prime
---

Each action method has up to four clause kinds inside its `Annotated[...]` return type:
{: .py }

Each action method has up to four clause kinds, as decorators above it:
{: .ts }

- <span class="py">`Requires(p)`</span><span class="ts">`@requires(p)`</span> — the guard. The
  action is enabled only when every one holds.
- <span class="py">`Action(p)`</span><span class="ts">`@action(p)`</span> — the transition,
  relating before (`s.x`) and after (`prime(s.x)`).
- <span class="py">`Ensures(p)`</span><span class="ts">`@ensures(p)`</span> — postcondition on the
  step and return `result`.
- <span class="py">`Modifies("v", ...)`</span><span class="ts">`@modifies("v", ...)`</span> —
  explicit frame restricting which variables may change.

**Automatic frame rule:** In TLA⁺ you must manually write `UNCHANGED <<...>>` for every variable
an action leaves alone. In Temporal Typing, an action changes *only* the variables in its frame
(the ones named in <span class="py">`Modifies`</span><span class="ts">`@modifies`</span>,
written by its body, or placed under `prime(...)`). Every other variable is implicitly unchanged
— though you may still write `unchanged(s.level)` explicitly for emphasis.

<div class="callout try" markdown="span">
**Try it:** Look at `fill`: it primes only `s.level`, so
<span class="py">`valve_open`</span><span class="ts">`valveOpen`</span> stays unchanged
automatically. Change `s.level < 5` to `s.level <= 5` and click **Check** to violate
<span class="py">`within_capacity`</span><span class="ts">`withinCapacity`</span>.
</div>
