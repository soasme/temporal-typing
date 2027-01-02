# Blood

Experimental: the Blood front-end is in the repository to try, and is not
released. Its declarations, command and IR may change. Blood itself is
pre-alpha (0.0.30 here) and changes without backward compatibility.

Specifications in plain Blood. A specified struct compiles and runs as it
did, and the compiler type-checks every predicate and body. The front-end
reads the files with the compiler's own parser, never running them, and
writes each model as a [Temporal IR](../ir.md) document. How to build and run
it is in [blood/README.md](../../blood/README.md).

## Reading a file

```
$ PYTHONPATH=blood python3 -m temporal_typing_blood blood/examples/hour_clock.blood
blood/examples/hour_clock.blood:22: hour_clock_model: HourClock; 1 action; invariants type_ok
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
```

With `--ir` the command writes the models as a Temporal IR document, which a
checker reads. The document's `language` is `blood`. Tanny 0.17 does not read
that value yet: until it does, a checker is given `rust`, whose values print
alike, and `tests/test_blood.py` does so.

## The declarations

Blood has no attribute a function may carry and no alias of a plain type, so a
declaration is a line of doc comment, `/// tt.name`, on the item it declares,
and the calls of [blood/lib/tt.blood](../../blood/lib/tt.blood) in its body.
A line `tt.` followed by a name this table does not have is `bad-clause`.

| Blood | Meaning |
| --- | --- |
| `/// tt.spec` on a struct | a specification; its fields are state |
| `/// tt.constant`, `/// tt.ghost` on a field | a constant; a ghost variable |
| `/// tt.assume`, `init`, `invariant`, `action_invariant`, `property`, `fairness`, `cover` on `fn name(s: S) -> bool` | the clause `name`: a predicate of the state `s` |
| `/// tt.action` on `fn S.name(mut s: S, p: T)` | an action: its body is the transition; native `requires` is its guard, `ensures { result => .. }` its obligation |
| `/// tt.step` on `fn S.name(s: S, p: T) -> bool` | an action with no body: the function is its transition |
| `/// tt.transition name` on `fn S.f(s: S, p: T) -> bool` | the predicate the body of the action `name` conforms to |
| a function of the state that has no directive | an operator predicates and bodies may call |
| a function with native `requires` and `ensures { result => .. }` | a contract |
| `/// tt.model` on `fn m() -> tt.Model<S>` | a model of a specification: `tt.model<S>()` and the calls below |
| `/// tt.model` on `fn m() -> tt.Model<()>` | a model of a contract: `tt.contract("f")` and `.domain` |

A predicate reads the state as `s.field`. `tt.prime(e)` is `e` after the step,
`tt.unchanged(e)` is `tt.prime(e) == e`, `tt.enabled("a")` is whether the
action `a` may be taken, `tt.always`, `tt.eventually`, `tt.leads_to(p, q)`,
`tt.weak_fairness("a")` and `tt.strong_fairness("a")` are the temporal
operators. A model's calls are `.constant(name, value)`,
`.domain("Spec.action.param", values)` (`tt.range(lo, hi)` is `lo` up to `hi`),
`.actions([..])`, `.invariants([..])`, `.properties([..])`,
`.state_constraint("f")`, `.action_constraint("f")` and `.check_deadlock(b)`.
A list of names or values is a literal; the compiler checks the types of the
rest.

## Blood's meaning

The front-end gives each construct Blood's meaning and refuses, as
`unsupported`, what it does not read:

- An integer has its type's range (`u8` to `u64`, `i8` to `i64`). `+`, `-`,
  `*` and unary `-` that leave it are failures, as Blood's checked arithmetic
  traps. `/` and `%` truncate, and by zero fail. `x.to_u8()` and the like wrap.
  Tanny checks the bounds of 32-bit integers only: a wider bound is no check
  there.
- `assert` is an assertion. `==` compares values. A `Vec` is a sequence:
  `len`, `is_empty`, `contains`, `v[i]` (a failure out of range), `push` and
  `clear` on a field or a local, `for x in v` and `for i in a..b`, `while`.
- `std.num.min`, `max` and `clamp`; `if`, `let`, tuples and their fields.
- A body's `requires` and `ensures` are read as Blood checks them at
  run time: `ensures` runs after the body, so one that reads the state as it
  was is refused; read it as `tt.prime(s.x)`, or state it as a `tt.transition`.
- Refused: `match`, `is`, enums and `Option`, structs other than the state,
  floats, strings beyond `==`, shifts and bit operators, `@overflow(wrap)`,
  closures, `fails` and `?`, `loop` and `continue`, sets and maps, model
  values and symmetry, and refinement of one specification by another.
- Not tested: a `type P = T where rule` on a field or a parameter is read as a
  `where` of the IR. Blood makes `P` a type of its own, so arithmetic on it
  needs conversions that the front-end does not read.
