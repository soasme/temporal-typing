# Temporal Typing for Rust

Behavioural specifications for Rust, written as attributes, with the semantics
of TLA⁺ ([docs/semantics.md](../docs/semantics.md)). The front-end reads them
from source and each body as rustc compiles it, never running it, and writes
each model as a
[Temporal IR](../docs/ir.md) document that a checker, such as Tanny, checks.

This front-end is experimental: it is in the repository to try, and is not
released. Its attributes, commands and IR may change.

```rust
use temporal_typing::{Model, Spec, prime, spec};

#[derive(Spec)]
pub struct HourClock {
    #[state]
    hr: u32,
}

#[spec(
    init = init(|s| (1..=12).contains(&s.hr)),
    type_ok = invariant(|s| (1..=12).contains(&s.hr)),
)]
impl HourClock {
    #[action(|s| prime(s.hr) == if s.hr != 12 { s.hr + 1 } else { 1 })]
    pub fn tick(&mut self) {
        self.hr = if self.hr != 12 { self.hr + 1 } else { 1 };
    }
}

pub fn hour_clock_model() -> Model<HourClock> {
    Model::new()
}
```

A specified type compiles and runs as it did. The attributes add nothing to
it, but rustc type-checks every predicate: a predicate that names a field the
state does not have, or compares an `u32` with a `bool`, is a compile error
at its place. The workspace has three crates: `temporal-typing`, the
attributes and the `Model` builder; `temporal-typing-macros`, which they are
made of; and `temporal-typing-frontend`, the front-end and its command
`temporal-typing`. The front-end reads each body as rustc's MIR of it, which
[Charon](https://github.com/AeneasVerif/charon) writes; `make charon` builds
Charon into `build/charon`. From a checkout, read an example:

```
$ make charon
$ cd rust/temporal-typing
$ export CHARON=$PWD/../../build/charon/charon
$ cargo run -q -p temporal-typing-frontend -- examples/hour_clock.rs -- --example hour_clock
examples/hour_clock.rs:25: hour_clock_model: HourClock; 1 action; invariants type_ok
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
1 body is rustc's MIR
$ cargo run -q -p temporal-typing-frontend -- --ir examples/hour_clock.rs -- --example hour_clock > hour_clock.json
$ tanny check hour_clock.json
PASS examples/hour_clock.rs::hour_clock_model  12 states
```

## What a declaration is

| Rust | Meaning |
| --- | --- |
| `#[derive(Spec)]` on a struct | a specification, whose fields are `#[state]`, `#[constant]` or `#[ghost]` |
| `#[spec(name = clause(\|s\| ...), ...)]` on its impl | the clauses: `assume`, `init`, `invariant`, `action_invariant`, `property`, `fairness` |
| `#[action(pred?)]` on a method | an action: its body is the transition, and must conform to `pred` |
| `#[action(pred)] fn name(&mut self, p: P);` | an action with no body: `pred` is the transition |
| `#[requires]`, `#[ensures]`, `#[modifies(a, b)]` | the guard, an obligation of each step, the frame |
| `#[pure]` on a method | an operator predicates may call |
| `#[refines]` on a method returning another specification | a refinement mapping, as a struct literal |
| `#[contract(requires = \|..\| .., ensures = \|result, ..\| ..)]` on a function | a function contract |
| `#[such_that(\|x\| ...)] type Positive = i64;` | `i64`, narrowed to the values the predicate holds of |
| `#[model_value] struct Proc(pub &'static str);`, `Proc("p1")` | a model value of a sort |
| `pub fn m() -> Model<Spec> { Model::new()... }` | a finite model: `.constant`, `.domain::<T>(values)`, `.actions`, `.invariants`, `.properties`, `.state_constraint`, `.action_constraint`, `.check_deadlock` |
| `Model::contract(f).domain::<T>(values)` | a finite model of a function's contract |

A predicate is a closure: its first parameter is the state, and the rest
bind the action's parameters by name (`_amount` binds `amount`). `#[ensures]`
binds `result`. `prime(e)` is `e` after the step, `unchanged(e)` is
`prime(e) == e`, and `enabled(s.action(args))` is whether the action may be
taken. `always`, `eventually`, `leads_to`, `weak_fairness(s.action(..))` and
`strong_fairness` are the temporal operators. `symmetry(set)` marks a constant
whose model values are interchangeable. A domain is keyed by its type as
written: `.domain::<Positive>([1, 2, 3])`; a `bool`, a fieldless enum and an
`Option` of these need none.

## Rust's meaning

The front-end gives each construct Rust's meaning and refuses, as
`unsupported`, what a checker cannot give that meaning:

- An integer has its type's range. Arithmetic past it is a failure, as
  rustc's overflow check in a debug build. `/` and `%` truncate;
  `rem_euclid` does not. `as` between integers wraps, as do `wrapping_add`
  and the like; `checked_add` and the like give an `Option`, and
  `saturating_add` and the like clamp. A float is refused. Tanny checks the
  bounds of 32-bit integers only: a wider bound is no check there.
- `==` compares values. `Vec`, `BTreeSet`, `BTreeMap`, tuples, `Option`,
  `String` and enums are values; `HashSet` and `HashMap` hold the same
  values with no order.
- A `BTreeSet` of integers iterates in order. A set of model values, or a
  `HashSet`, has no order a checker keeps: what is made of iterating one is
  refused unless the order cannot change it, as a count, a sum or `all`.
- `xs[i]` and a slice out of range are failures, as is `unwrap` of `None`.
- `panic!`, `unreachable!` and the like are failures; `assert!` and
  `assert_eq!` are assertions.
- An action returning `Result` is not taken where it returns `Err`, which
  it must do before it changes the state. `Ok(v)` returns `v`.
- A `&mut` reference, a recursive function, and a pattern that binds inside
  a variant's field are refused.

## The bodies as rustc compiles them

A body's meaning is the compiler's, not the front-end's: the front-end reads the specification from source, as above, and each action's,
operator's and function's body from rustc's MIR of it, which
[Charon](https://github.com/AeneasVerif/charon) writes. Types, method
calls, `match`, `?`, overflow and bounds checks are what rustc made of
them. A reference is the place it borrows, which the borrow checker makes
sound. A call of the crate's own `#[pure]` operator or function is of its
body's MIR. A closure is its body's MIR, applied where an iterator or an
`Option` calls it; it may not change what it captures. A constant is its
initializer's MIR. The standard library is opaque: a call of `Vec::push`,
`Option::map`, `Iterator::sum`, `BTreeMap::insert` and the like has its
documented meaning, and a call of any other function of it is refused. As
from source, what iterating a set of other than integers, or a map's
values, gives in an order is refused.

Charon must be at commit `64152f2`, on `PATH` or named by `CHARON`. It
compiles the cargo package of the current directory, as `cargo build` does
with the arguments after `--`, and a body it did not compile is refused.
With `--source`, the front-end reads the bodies as written instead, and
gives them the meaning above itself, with no Charon: quicker, and the
compiler's meaning only as far as the front-end agrees with it, which
`make rust-fuzz` tests.

Only the build of the verification reads MIR: `cargo build` and `cargo
test` are as they were.

`cargo temporal`, as `cargo kani`, does it all: Charon compiles the
package, the front-end reads the specifications of the example
`--example` names (else of `src`, or of the paths given) with their
bodies' MIR, refusing a body Charon did not compile, and tanny checks
them. It is the `cargo-temporal` binary of this package, on `PATH` with
Charon and tanny (or `CHARON` and `TANNY` naming them):

```
$ cd rust/temporal-typing
$ cargo temporal -- --example semaphore
PASS examples/semaphore.rs::semaphore_model  4 states
```

## A counterexample as a test

`--playback` writes each failure `tanny check --json` found as a test of
the code, as Kani's concrete playback does: it builds the first state,
calls each action's method, asserts each state is the checker's, and ends
asserting the invariant is false, or that the failing action panics with
an argument of its domain:

```
$ cd rust/temporal-typing
$ cargo run -q -p temporal-typing-frontend -- --ir examples/die_hard.rs -- --example die_hard > die_hard.json
$ tanny check --json die_hard.json > verdicts.json
$ cargo run -q -p temporal-typing-frontend -- --playback verdicts.json examples/die_hard.rs
temporal-typing: not replayed: examples/die_hard.rs::spec_model: fill_big is not an action with a body: its step is not replayed
// examples/die_hard.rs
/// Counterexamples a checker found, replayed on the code: written by
/// `temporal-typing --playback`.
#[cfg(test)]
mod temporal_typing_playback {
    ...
    #[test]
    fn impl_model_fails_invariant_not_solved() {
        let mut s: DieHard = DieHard { small: 0, big: 0 };
        ...
        let _ = s.fill_big();
        assert!(s.big == 5, "big after step 2, fill_big");
        ...
    }
}
```

Appended to the file, `cargo test --example die_hard` runs it. `cargo
temporal --playback` prints the tests after the verdicts. A test
that fails is a counterexample the code does not have: the checker's
model of the code is wrong.

The examples in [temporal-typing/examples](temporal-typing/examples) are the
Python examples, ported, with the same verdicts. Each runs as a program:
`cargo run --example hour_clock`.
