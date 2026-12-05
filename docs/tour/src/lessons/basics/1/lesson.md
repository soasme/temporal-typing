---
title: A Specification Is a Class
---

A specification is a Python class — a `Protocol`, a `@dataclass`, a plain class, or a `Generic`.
{: .py }

A specification is a TypeScript class — a plain class, an `abstract` class, or a generic one.
{: .ts }

- **State variables** are fields annotated with
  <span class="py">`State[T]`</span><span class="ts">`State<T>`</span>.
- **Class clauses** are named entries of <span class="py">`@spec(...)`, each taking a predicate
  `lambda s: ...`</span><span class="ts">`@spec({...})`, each taking a predicate
  `(s: Counter) => ...`</span> where `s` is the state.
- **Actions** are methods <span class="py">whose return annotation carries
  `Action(...)`</span><span class="ts">decorated with `@action(...)`</span>.

When a method body is `...`, the method is abstract: its `Action` predicate *is* the transition.
Because `@spec` does not alter the class's type, `Counter` remains a normal `Protocol` that any
matching Python class satisfies.
{: .py }

When an action is declared with no body — `increment!: () => void` — its `@action` predicate
*is* the transition. Because `@spec` does not alter the class's type, `Counter` remains a normal
abstract class that any matching TypeScript class can extend.
{: .ts }

<div class="callout try" markdown="span">
**Try it:** Change the guard in `increment` from `s.x < 10` to `s.x <= 10` and click **Check**.
Watch the checker reach `x = 11` and fail `bounded`.
</div>
