---
title: Initial States & Defaults
---

The initial-state predicate `Init` is the conjunction of two sources:

1. Every <span class="py">`Init(lambda s: ...)`</span><span class="ts">`init((s) => ...)`</span>
   clause in `@spec`.
2. Every <span class="py">class-level or dataclass</span> default on a `State` / `Ghost` field
   (e.g., <span class="py">`target: State[int] = 20` means
   `s.target == 20`</span><span class="ts">`target: State<number> = 20` means
   `s.target === 20`</span>).

The <span class="py">`__init__` method is ordinary Python</span><span class="ts">`constructor`
is ordinary TypeScript</span> and does **not** take part in `Init`. A state variable with no
default and no `Init` clause mentioning it is a static error (`no-init`).

An `Init` clause may allow several starting values — for example
<span class="py">`s.current in range(18, 23)`</span><span class="ts">`range(18, 23).includes(s.current)`</span>
— causing the checker to explore from every matching initial state (all 5 starting temperatures
below).

<div class="callout try" markdown="span">
**Try it:** Click **Check** to verify all 5 reachable states (18..22). Then remove `= 20` on
`target`<span class="ts"> (and write `target!`, as `tsc` asks)</span> to see `ERROR [no-init]`.
</div>
