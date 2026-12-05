---
title: Finite Models & Domains
---

A `Model` is the <span class="py">Python</span><span class="ts">TypeScript</span> equivalent of
a TLC `.cfg` file: it makes a specification finite by giving concrete values for its `constants`
and finite collections (<span class="py">`range`, `frozenset`,
`list`</span><span class="ts">`range(lo, hi)`, a `Set`, an array</span>) for the types it
quantifies over in `domains`.

When resolving the domain of a parameter's type, the front-end checks in strict order:

<div class="py" markdown="1">

1. Exact entry in `domains` (including a type alias like `Priority`).
2. `Optional[T]` / `T | None`: the domain of `T` plus `None`.
3. Inherently finite types: `bool`, `Literal[...]`, and `Enum` — these need no entry!
4. The underlying base type under any `Where` clauses (e.g., `int` for `Priority`), then narrowed
   by `Where`.

</div>

<div class="ts" markdown="1">

1. Exact entry in `domains`, keyed by the type's name as written (a type alias like `Priority`).
2. `T | undefined`: the domain of `T` plus `undefined`.
3. Inherently finite types: `boolean` and a union of literals like `"idle" | "running"` — these
   need no entry!
4. The underlying base type under a `Where` (e.g., `number` for `Priority`), then narrowed by its
   predicate.

</div>

**Golden rule:** A checker *never* invents a domain. If an action quantifies over a type with no
domain, the front-end rejects the model with `missing-domain`.

<div class="callout try" markdown="span">
**Try it:** Notice `Status` (<span class="py">a `Literal[...]`</span><span class="ts">a union of
literals</span>) needs no domain, while `Priority` does. Delete
<span class="py">`, domains={Priority: range(1, 4)}` from
`worker_model`</span><span class="ts">`, { domains: { Priority: range(1, 4) } }` from
`workerModel`</span> and click **Check** to see `ERROR [missing-domain]`!
</div>
