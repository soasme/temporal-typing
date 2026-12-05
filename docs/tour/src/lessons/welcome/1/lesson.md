---
title: Hello, Temporal Typing
---

Welcome to **A Tour of Temporal Typing**.

Types say what *values* a program takes and gives. Temporal Typing says how its *state may
change*: invariants, actions, contracts, fairness, temporal properties, and refinement — with
the semantics of
[TLA⁺](https://lamport.azurewebsites.net/tla/tla.html){: target="_blank" rel="noopener" }.

The specification sits directly on the code it describes, so the two cannot drift apart
silently. It is written in **Python** or in **TypeScript**: pick one with the switch at the top
right, and every lesson follows. On the right is Leslie Lamport's classic `HourClock` — a clock
that shows only the hour from 1 to 12.

The tour is interactive. Click **Check** (or press <kbd>Shift</kbd>+<kbd>Enter</kbd>) to run
[Tanny](https://github.com/soasme/tanny){: target="_blank" rel="noopener" } (WebAssembly +
Manyan) right in your browser<span class="ts">, after TypeScript's compiler reads your file
there too</span>. Switch to the **TLA⁺** tab at any time to inspect the generated TLA⁺ module
and `.cfg` for your edited code.

<div class="callout try" markdown="span">
**Try it:** Click **Check** to verify all 12 reachable states. Then break the implementation by
changing <span class="py">`self.hr != 12` to
`self.hr != 13`</span><span class="ts">`this.hr !== 12` to `this.hr !== 13`</span> in the method
body and click **Check** again — watch the checker catch the mismatch between code and
specification. Click **Reset** to restore the original code.
</div>

Navigate with the <kbd>&lt;</kbd> and <kbd>></kbd> buttons below (or <kbd>PageUp</kbd> /
<kbd>PageDown</kbd>), or open the Table of Contents from the top-right menu.
