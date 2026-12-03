# Temporal Typing for TypeScript

Behavioural specifications for TypeScript, written as decorators and types,
with the semantics of TLA⁺ ([docs/semantics.md](../docs/semantics.md)). The
front-end reads them from source, never running it, and writes each model as
a [Temporal IR](../docs/ir.md) document that a checker, such as Tanny, checks.

This is version 0.1, before 1.0: the API and the IR may change.

```ts
import { action, init, invariant, Model, prime, range, spec, type State } from "temporal-typing";

@spec({
  init: init((s: HourClock) => range(1, 13).includes(s.hr)),
  typeOk: invariant((s: HourClock) => 1 <= s.hr && s.hr <= 12),
})
export class HourClock {
  hr!: State<number>;

  @action((s: HourClock) => prime(s.hr) === (s.hr !== 12 ? s.hr + 1 : 1))
  tick(): void {
    this.hr = this.hr !== 12 ? this.hr + 1 : 1;
  }
}

export const hourClockModel = new Model(HourClock);
```

A specified class type-checks and runs as it did: decorators record nothing,
and `State<T>` is `T`. From a checkout, build the front-end and read a file:

```
$ cd typescript && npm ci && npm run build
$ node dist/src/cli.js examples/hour_clock.ts
examples/hour_clock.ts:23: hourClockModel: HourClock; 1 action; invariants typeOk
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
$ node dist/src/cli.js --ir examples/hour_clock.ts > hour_clock.json
$ tanny check hour_clock.json
PASS examples/hour_clock.ts::hourClockModel  12 states
```

## What a declaration is

| TypeScript | Meaning |
| --- | --- |
| `@spec({ name: clause(...) })` on a class | a specification and its clauses: `assume`, `init`, `invariant`, `actionInvariant`, `property`, `fairness` |
| `x: State<T>`, `Constant<T>`, `Ghost<T>` | a variable, a constant, a ghost variable; a default is the initial value |
| `constructor(readonly n: Constant<T>)` | a constant, as a parameter property |
| `@action(pred?)` on a method | an action: its body is the transition, and must conform to `pred` |
| `@action(pred) name!: (p: P) => void` | an action with no body: `pred` is the transition |
| `@requires`, `@ensures`, `@modifies` | the guard, an obligation of each step, the frame |
| a method or getter returning `Pure<T>` | an operator predicates may call |
| `@refines(Target)` on a method returning an object | a refinement mapping |
| `contract({ requires, ensures }, function f() {...})` | a function contract |
| `Where<T, typeof p>` | `T`, narrowed to the values `p` holds of |
| `ModelValue<"Proc">`, `modelValue<Proc>("p1")` | a model value of a sort |
| `new Model(Spec, { constants, domains, ... })` | a finite model, with domains keyed by type names as written |

A predicate is an arrow function: its first parameter is the state, and the
rest bind the action's parameters by position. `@ensures` takes the result
after the state.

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

The examples in [examples](examples) are the Python examples, ported, with
the same verdicts.
