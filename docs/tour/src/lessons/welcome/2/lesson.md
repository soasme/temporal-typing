---
title: Plain Code, Zero Cost
---

Every declaration in Temporal Typing is **passive**.

Importing a module, decorating a class with `@spec`, constructing a `Model`, instantiating a
class, and calling its methods never execute a single predicate. At runtime, `Lamp().toggle()`
runs as ordinary Python with zero overhead.
{: .py }

Importing the module, decorating a class with `@spec`, constructing a `Model`, instantiating a
class, and calling its methods never execute a single predicate: the decorators record nothing.
At runtime, `new Lamp().toggle()` runs as ordinary JavaScript with zero overhead.
{: .ts }

The package is fully typed (PEP 561) and uses standard `typing.Annotated` constructs, so
`mypy --strict` and Pyright check specified classes just like any other Python code. Expression
primitives such as `prime` and `always` are never called at runtime — they exist for a checker
to read from source.
{: .py }

The decorators are TypeScript's standard ones and `State<T>` is just `T`, so `tsc --strict`
checks specified classes just like any other TypeScript code: a predicate naming a field the
class lacks is a compile error. Expression primitives such as `prime` and `always` are never
called at runtime — they exist for a checker to read from source.
{: .ts }

Just as `typing` declares types and leaves checking to `mypy`, Temporal Typing declares
behaviour and provides a shared front-end (`python -m temporal_typing`) that reads your source
without executing it.
{: .py }

Just as types are declared and left to `tsc` to check, Temporal Typing declares behaviour and
provides a front-end (`npx temporal-typing`) that reads your source with the TypeScript
compiler, without executing it.
{: .ts }

<div class="callout try" markdown="span">
**Try it:** Click **Check**. Notice how
<span class="py">`on: State[bool] = False`</span><span class="ts">`on: State<boolean> = false`</span>
provides the initial state, and
<span class="py">`Action()`</span><span class="ts">`@action()`</span> with no predicate tells
the checker to treat the method body itself as the transition.
</div>
