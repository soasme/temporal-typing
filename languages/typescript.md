# TypeScript

Specifications as decorators and types. A specified class type-checks and
runs as it did: the decorators run no predicate, and `State<T>` is `T`. The
decorators are the standard ones of TypeScript 5 and later. The front-end
reads your code with the `typescript` you installed, TypeScript 5.9.3 to 6
(`>=5.9.3 <7`, a peer dependency), and needs Node 22 or later. TypeScript 7
has no compiler API to read with, and the front-end says so.

```sh
npm install temporal-typing
```

## Reading a file

The front-end reads the declarations from source, with the TypeScript
compiler's types and without running them, and reports what no checker could
check. With `--ir` it writes the models as a [Temporal IR](../ir.md)
document, which a checker reads; Tanny 0.5.0 and later runs it on a `.ts`
file, or on each specification in a directory, itself:

```
$ npx temporal-typing typescript/examples/hour_clock.ts
typescript/examples/hour_clock.ts:23: hourClockModel: HourClock; 1 action; invariants typeOk
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
```

```
$ tanny check typescript/examples/hour_clock.ts
PASS typescript/examples/hour_clock.ts::hourClockModel  12 states
```

## The declarations

| TypeScript | Meaning |
| --- | --- |
| `@spec({ name: clause(...) })` on a class | a specification and its clauses: `assume`, `init`, `invariant`, `actionInvariant`, `property`, `fairness`, `cover` |
| `x: State<T>`, `Constant<T>`, `Ghost<T>` | a variable, a constant, a ghost variable; a default is the initial value |
| `constructor(readonly n: Constant<T>)` | a constant, as a parameter property |
| `@action(pred?)` on a method | an action: its body is the transition, and must conform to `pred` |
| `@action(pred) name!: (p: P) => void` | an action with no body: `pred` is the transition |
| `@requires`, `@ensures`, `@modifies` | the guard, an obligation of each step, the frame |
| a method or getter returning `Pure<T>` | an operator predicates may call |
| `@refines(Target)` on a method returning an object | a refinement mapping |
| `contract({ requires, ensures }, function f() {...})` | a function contract |
| `contract({ requires, ensures, opaque: true }, function f() {...})` | an opaque function: its body is not read, and its contract, trusted, stands for each call from an action's body |
| `Where<T, typeof p>` | `T`, narrowed to the values `p` holds of |
| `ModelValue<"Proc">`, `modelValue<Proc>("p1")` | a model value of a sort |
| `new Model(Spec, { constants, domains, ... })` | a finite model: `actions`, `invariants`, `properties`, `stateConstraint`, `actionConstraint`, `checkDeadlock`, and `byContract`, the contracts whose calls in action bodies the check takes by their contract |
| `symmetry(p1, p2, p3)` | a constant whose model values are interchangeable |

A predicate is an arrow function. Its first parameter is the state, and the
rest bind the action's parameters by position. `@ensures` takes the result
after the state. `prime(e)` is `e` after the step, `unchanged(e)` is
`prime(e) === e`, and `enabled(s.action(args))` is whether the action may be
taken. `always`, `eventually`, `leadsTo`, `weakFairness(s.action(..))` and
`strongFairness` are the temporal operators; `implies`, `forall`, `exists`
and `choose` are logic's, and `equal(a, b)` compares arrays, sets and maps
by value. A domain is keyed by the type's name as written:
`domains: { Positive: [1, 2, 3] }`. `boolean` and a union of literals need
none.

## JavaScript's meaning

The front-end gives each construct JavaScript's meaning and refuses, as
`unsupported`, what a checker cannot give that meaning:

- `number` holds integers. Arithmetic past the safe integers (2⁵³ − 1) is a
  failure, and a fraction is refused. `bigint` is unbounded. `/` of numbers
  is written `Math.floor(a / b)` or `Math.trunc(a / b)`; `%` is the remainder
  of truncation.
- `===` compares primitives and model values. Arrays, sets and maps are
  compared with `equal(a, b)`, since `===` compares them by reference; `==`
  is refused. `undefined` is the value of nothing; `null` is refused.
- A condition has JavaScript's truthiness of numbers and strings. An array,
  set or map, always true, is refused as a condition.
- A `Set` or `Map` holds primitives and model values only. Its order of
  insertion is not kept, so iterating or spreading one is refused, except
  into a new `Map` keyed by its elements.
- `xs[i]` out of range is a failure; `m.get(k)` is `undefined` where `k` is
  not a key, and `m.get(k)!` is a failure there.
- A change in place, as `xs.push(v)`, is a statement of a body. A local
  that may share its value with the state is not changed in place, nor is
  the state while a local shares it.
- `throw` in an action's body, before the state changes, means the step is
  not taken.
- A module is read as written, so what runs when it is imported and may
  change what it declares is refused: at the top of a module, a statement
  other than an import, a definition or a name bound (as
  `Account.prototype.withdraw = f` or `Object.defineProperty(...)`); a
  decorator other than the library's, of a class or of its members; and a
  `static` block.

[constructs.md](constructs.md#typescript) lists each construct the tests
read and refuse, with its diagnostic.

## Replaying a counterexample

`temporal-typing replay` runs each FAIL of `tanny check --json`'s report on
the code, as `python -m temporal_typing replay` does in Python
([guide §9](../guide.md#9-checking)). It loads the code through
`module.registerHooks`, so it needs Node 22.15 or later, and says so on an
older Node:

```
$ tanny check --json typescript/examples/die_hard.ts > report.json
$ npx temporal-typing replay report.json
NOT CONFIRMED typescript/examples/die_hard.ts::specModel  fillBig is not an action with a body: its step is not replayed
REPRODUCED typescript/examples/die_hard.ts::implModel  invariant notSolved is false after step 7
2 failures: 1 reproduced, 0 diverged, 1 not confirmed
```

It loads the file as Node runs it, compiled by TypeScript, with
`temporal-typing` this package, whose `@spec` and `@requires` keep their
predicates in the class's decorator metadata for it. It makes the object
with `Object.create`, never the constructor, and calls each step's method.
Where JavaScript and a checker part:

- A `throw` statement in a body is a refusal, the step not taken; `assert`
  throws an `AssertionError`, an `assertion` FAIL; any other error a call
  throws is a `runtime` one.
- An index out of range is `undefined`, and arithmetic past the safe
  integers is inexact, neither an error: a `runtime` FAIL that no call
  throws is NOT CONFIRMED.
- A parameter's or variable's `Where` is evaluated from the front-end's IR,
  as far as it is logic, comparison, integer arithmetic and lengths; past
  that, the failure is NOT CONFIRMED.

`--test FILE` writes a `node --test` file with a test of each FAIL
replayed, REPRODUCED or DIVERGED, as `--pytest` does in Python. Each test
asserts that its counterexample is REPRODUCED: it passes while the code
has the bug, and fails once the bug is fixed. It imports `replay` from
`temporal-typing/replay`, so it runs where the package is installed:

```
$ tanny check --json typescript/examples/die_hard.ts > report.json
$ npx temporal-typing replay report.json --test counterexamples.test.js
NOT CONFIRMED typescript/examples/die_hard.ts::specModel  fillBig is not an action with a body: its step is not replayed
REPRODUCED typescript/examples/die_hard.ts::implModel  invariant notSolved is false after step 7
2 failures: 1 reproduced, 0 diverged, 1 not confirmed
```

An ITF trace, as `tanny check --itf DIR` writes it, drives the code as
Python's `from_itf` does ([guide §9](../guide.md#9-checking)): `fromItf`
makes it a verdict that names no failure, and `replay` takes its steps,
REPRODUCED when the code takes each, DIVERGED at the first it takes
otherwise:

```js
import assert from "node:assert/strict";
import * as fs from "node:fs";

import { fromItf, replay, show } from "temporal-typing/replay";

const trace = JSON.parse(fs.readFileSync("tests/itf/die_hard.implModel.itf.json", "utf8"));
const outcome = await replay(fromItf(trace, "implModel"), "typescript/examples/die_hard.ts");
assert.equal(outcome.status, "REPRODUCED", show(outcome)); // its 7 steps are taken
```

## Type checking

`tsc --strict` checks a specification as any other code: a predicate's
parameters are typed with the class and the action's parameters, so a
predicate that names a field the class does not have, or compares a
`number` with a `string`, is a compile error. The front-end reports a type
error as a diagnostic and refuses the file's models.
