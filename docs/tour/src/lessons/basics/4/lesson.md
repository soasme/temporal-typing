---
title: Invariants & Counterexamples (DieHard)
---

A model checker explores reachable states breadth-first, so when an invariant fails, it gives
you a **shortest counterexample trace** from an initial state to the violation.

In the movie *Die Hard with a Vengeance* (and Leslie Lamport's famous TLA⁺ lecture), you have a
3-gallon jug and a 5-gallon jug and must measure out exactly 4 gallons.

How do we ask a model checker to solve the puzzle? Claim the opposite as an invariant:
<span class="py">`not_solved=Invariant(lambda s: s.big != 4)`</span><span class="ts">`notSolved: invariant((s: DieHard) => s.big !== 4)`</span>.
When the checker disproves it, its counterexample trace *is* the shortest solution!

<div class="callout try" markdown="span">
**Try it:** Click **Check** to watch the checker discover the 6-step solution to the DieHard
puzzle. Then change <span class="py">`s.big != 4` to
`s.big != 6`</span><span class="ts">`s.big !== 4` to `s.big !== 6`</span> (impossible!) and
verify that the model now passes.
</div>
