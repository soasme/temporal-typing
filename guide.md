# Guide

How to write specifications with Temporal Typing. [semantics.md](semantics.md)
is the reference; this is the tour. Every example is given in Python and in
TypeScript. Each language writes the same declarations in its own way, and
they mean the same thing. Each language's page has its details:
[Python](languages/python.md), [TypeScript](languages/typescript.md), and
[Rust](languages/rust.md), which is experimental.

## 1. A specification is a class

State is a field, a clause is named in `spec`, and an action is a method:

```python
from typing import Annotated, Protocol
from temporal_typing import Action, Init, Invariant, Model, Requires, State, prime, spec


@spec(
    init=Init(lambda s: s.x == 0),
    bounded=Invariant(lambda s: 0 <= s.x <= 10),
)
class Counter(Protocol):
    x: State[int]

    def increment(self) -> Annotated[
        None,
        Requires(lambda s: s.x < 10),
        Action(lambda s: prime(s.x) == s.x + 1),
    ]: ...

    def reset(self) -> Annotated[None, Action(lambda s: prime(s.x) == 0)]: ...


counter_model = Model(Counter)
```

```ts
import { action, init, invariant, Model, prime, requires, spec, type State } from "temporal-typing";

@spec({
  init: init((s: Counter) => s.x === 0),
  bounded: invariant((s: Counter) => 0 <= s.x && s.x <= 10),
})
export abstract class Counter {
  x!: State<number>;

  @requires((s: Counter) => s.x < 10)
  @action((s: Counter) => prime(s.x) === s.x + 1)
  increment!: () => void;

  @action((s: Counter) => prime(s.x) === 0)
  reset!: () => void;
}

export const counterModel = new Model(Counter);
```

In every predicate `s.x` is the value now and `prime(s.x)` the value after
the step. An action changes only what it says it changes: `increment` leaves
every variable but `x` alone.

The declarations add nothing to the class's type. The Python `Counter` is
still a protocol that any class with an `x` and the two methods satisfies.
The TypeScript `Counter` is an abstract class whose actions have no body.

## 2. Code that is its own specification

Give the method a body and leave out the action's predicate, and the body is
the transition:

```python
from dataclasses import dataclass


@spec(bounded=Invariant(lambda s: 0 <= s.x <= 10))
@dataclass
class Tally:
    x: State[int] = 0  # the default is part of the initial state

    def increment(self) -> Annotated[None, Requires(lambda s: s.x < 10), Action()]:
        self.x += 1
```

```ts
@spec({ bounded: invariant((s: Tally) => 0 <= s.x && s.x <= 10) })
export class Tally {
  x: State<number> = 0; // the default is part of the initial state

  @requires((s: Tally) => s.x < 10)
  @action()
  increment(): void {
    this.x += 1;
  }
}
```

The class is ordinary code: `Tally().increment()` in Python and
`new Tally().increment()` in TypeScript run, with no checking at run time.

## 3. Refined types

A refined type is a set comprehension: a type, narrowed to the values a
predicate holds of. Define the type once:

```python
from temporal_typing import Constant, Where

Positive = Annotated[int, Where(lambda x: x > 0, "positive")]
NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]
```

```ts
import { type Where } from "temporal-typing";

const positive = (x: number) => x > 0;
const nonNegative = (x: number) => x >= 0;
export type Positive = Where<number, typeof positive>;
export type NonNegative = Where<number, typeof nonNegative>;
```

On a constant it is an assumption, on a variable an invariant, on a
parameter a guard, and on a return type an obligation.

## 4. Code checked against its specification

Give the method both a body and a predicate, and the checker checks the body
does what the predicate says, in every reachable state, for every argument:

```python
from temporal_typing import Ensures, Modifies


def withdraw(self, amount: Positive) -> Annotated[
    Positive,
    Requires(lambda s, amount: amount <= s.balance),
    Action(lambda s, amount: prime(s.balance) == s.balance - amount),
    Ensures(lambda s, amount, result: result == amount),
    Modifies("balance"),
]:
    self.balance -= amount
    return amount
```

```ts
import { ensures, modifies } from "temporal-typing";

@spec({})
export class Account {
  balance: State<number> = 0;

  @requires((s: Account, amount: Positive) => amount <= s.balance)
  @action((s: Account, amount: Positive) => prime(s.balance) === s.balance - amount)
  @ensures((s: Account, result: Positive, amount: Positive) => result === amount)
  @modifies("balance")
  withdraw(amount: Positive): Positive {
    this.balance -= amount;
    return amount;
  }
}
```

If someone later changes the body to subtract `amount + 1`, the
specification and the code disagree, and the check fails with the state and
the argument where they do. An assertion in a body is checked the same way.

## 5. Function contracts

A function with a precondition or a postcondition is checked on its own,
over the arguments its model gives:

```python
from temporal_typing import Pure


def clamp(value: int, low: int, high: int) -> Annotated[
    Pure[int],
    Requires(lambda low, high: low <= high),
    Ensures(lambda value, low, high, result: low <= result <= high),
]:
    return max(low, min(value, high))


clamp_model = Model(clamp, domains={int: range(-3, 4)})
```

```ts
import { contract, range } from "temporal-typing";

export const clamp = contract(
  {
    requires: [(_value: number, low: number, high: number) => low <= high],
    ensures: [(result: number, _value: number, low: number, high: number) => low <= result && result <= high],
  },
  function clamp(value: number, low: number, high: number): number {
    if (value < low) return low;
    if (value > high) return high;
    return value;
  },
);

export const clampModel = new Model(clamp, { domains: { number: range(-3, 4) } });
```

A model may also take a contract in place of the function's body, where an
action calls it. Then a call checks the precondition, and gives each value
of the return type's domain the postconditions allow, whatever the body
would: the check covers every function the contract allows, not only the
one written today. The contract itself is checked first, over the same
domains:

```python
@spec()
@dataclass
class Thermostat:
    target: State[int] = 0

    def set_target(self, wanted: int) -> Annotated[None, Action()]:
        self.target = clamp(wanted, 0, 3)


thermostat_model = Model(Thermostat, domains={int: range(-1, 5)}, by_contract=[clamp])
```

```ts
@spec()
export class Thermostat {
  target: State<number> = 0;

  @action()
  setTarget(wanted: number): void {
    this.target = clamp(wanted, 0, 3);
  }
}

export const thermostatModel = new Model(Thermostat, { domains: { number: range(-1, 5) }, byContract: [clamp] });
```

A call whose arguments break the precondition fails the model (`FAIL
precondition clamp`), as does one where no value of the domain satisfies
the postconditions (`FAIL contract clamp`): the domain lacks what the
function returns. A call in a predicate, an operator or another function
runs the body, so a predicate means one thing.

Some code no checker can read: a parser, I/O, a library. Mark such a
function opaque, and its contract stands for it in every model, without
its body being read or its contract checked:

```python
import json

from temporal_typing import Opaque


def read_count(text: str) -> Annotated[int, Opaque(), Ensures(lambda result: result >= 0)]:
    return max(0, int(json.loads(text)["count"]))


@spec()
@dataclass
class Loader:
    count: State[int] = 0

    def load(self) -> Annotated[None, Action()]:
        self.count = read_count('{"count": 2}')


loader_model = Model(Loader, domains={int: range(3)})
```

```ts
export const readCount = contract(
  { ensures: [(result: number, _text: string) => result >= 0], opaque: true },
  function readCount(text: string): number {
    return Math.max(0, Number(JSON.parse(text).count));
  },
);

@spec()
export class Loader {
  count: State<number> = 0;

  @action()
  load(): void {
    this.count = readCount('{"count": 2}');
  }
}

export const loaderModel = new Model(Loader, { domains: { number: range(0, 3) } });
```

The contract is trusted: that the function returns, satisfies its
postconditions, and changes neither its arguments nor any state. Every
verdict of a model whose actions call one names it as trusted, so what a
PASS rests on is in plain sight. Only an action's body calls an opaque
function. When the program runs, its body runs as any other, and what is
trusted gets tested: a property test (§10) and the runtime guard (§11)
check its contract on every call.

In Python, the same goes for code you call but do not write. A function
of another module with `Requires` or `Ensures`, whose body no checker can
read, is called by its contract from your actions: it is trusted, as if
marked `Opaque()`, and the check warns `unread-body`, naming what in the
body it cannot read. A function of the standard library or a package
cannot carry your annotations, so give it a contract of your own with
`Opaque(f)`; each call to `f` in an action's body, in this module or one
that imports from it, is taken by it:

```python
import json


def loads(text: str) -> Annotated[int, Opaque(json.loads), Ensures(lambda result: result >= 0)]:
    raise NotImplementedError  # never called: calls go to json.loads


@spec()
@dataclass
class Loader:
    count: State[int] = 0

    def load(self) -> Annotated[None, Action()]:
        self.count = json.loads("2")
```

Both are trusted, and named so in each verdict. Under a property test or
the guard, a call made through `json.loads` is checked against `loads`'s
contract.

## 6. Fairness and liveness

A property is a temporal formula. A fairness clause is what the system may
assume about the scheduler:

```python
from temporal_typing import Fairness, ModelValue, Property, leads_to, strong_fairness, weak_fairness


class Proc(ModelValue):
    pass


@spec(
    init=Init(lambda s: s.holder is None and s.waiting == frozenset()),
    fair=Fairness(lambda s: all(strong_fairness(s.acquire(p)) and weak_fairness(s.release(p)) for p in s.procs)),
    starvation_free=Property(lambda s: all(leads_to(p in s.waiting, s.holder == p) for p in s.procs)),
)
class Mutex(Protocol):
    procs: Constant[frozenset[Proc]]
    holder: State[Proc | None]
    waiting: State[frozenset[Proc]]

    def request(self, p: Proc) -> Annotated[
        None,
        Requires(lambda s, p: p not in s.waiting and s.holder != p),
        Action(lambda s, p: prime(s.waiting) == s.waiting | {p}),
    ]: ...

    def acquire(self, p: Proc) -> Annotated[
        None,
        Requires(lambda s, p: p in s.waiting and s.holder is None),
        Action(lambda s, p: prime(s.holder) == p and prime(s.waiting) == s.waiting - {p}),
    ]: ...

    def release(self, p: Proc) -> Annotated[
        None,
        Requires(lambda s, p: s.holder == p),
        Action(lambda s, p: prime(s.holder) is None),
    ]: ...
```

```ts
import {
  type Constant,
  equal,
  fairness,
  forall,
  leadsTo,
  type ModelValue,
  property,
  strongFairness,
  weakFairness,
} from "temporal-typing";

type Proc = ModelValue<"Proc">;

@spec({
  init: init((s: Mutex) => s.holder === undefined && equal(s.waiting, new Set())),
  fair: fairness((s: Mutex) => forall(s.procs, (p) => strongFairness(s.acquire(p)) && weakFairness(s.release(p)))),
  starvationFree: property((s: Mutex) => forall(s.procs, (p) => leadsTo(s.waiting.has(p), s.holder === p))),
})
export abstract class Mutex {
  procs!: Constant<ReadonlySet<Proc>>;
  holder!: State<Proc | undefined>;
  waiting!: State<ReadonlySet<Proc>>;

  @requires((s: Mutex, p: Proc) => !s.waiting.has(p) && s.holder !== p)
  @action((s: Mutex, p: Proc) => equal(prime(s.waiting), s.waiting.union(new Set([p]))))
  request!: (p: Proc) => void;

  @requires((s: Mutex, p: Proc) => s.waiting.has(p) && s.holder === undefined)
  @action((s: Mutex, p: Proc) => prime(s.holder) === p && equal(prime(s.waiting), s.waiting.difference(new Set([p]))))
  acquire!: (p: Proc) => void;

  @requires((s: Mutex, p: Proc) => s.holder === p)
  @action((s: Mutex, _p: Proc) => prime(s.holder) === undefined)
  release!: (p: Proc) => void;
}
```

Weak fairness of `release(p)` is `WF_vars(release(p))`: the action is called
like a method. Strong fairness on `acquire` is what makes `starvation_free`
hold: under weak fairness a waiting process can lose the lock forever.

## 7. Refinement

A counter that counts by twos is a counter, seen through half its value.
Say how its state maps onto the counter's, and the checker checks that
every behaviour of the one is a behaviour of the other, fairness included:

```python
from temporal_typing import Refines


@spec(even=Invariant(lambda s: s.twice % 2 == 0))
@dataclass
class ByTwos:
    twice: State[int] = 0

    def increment(self) -> Annotated[None, Requires(lambda s: s.twice < 20), Action()]:
        self.twice += 2

    def reset(self) -> Annotated[None, Action()]:
        self.twice = 0

    def refines_counter(self) -> Refines[Counter]:
        return Refines(x=self.twice // 2)


by_twos_model = Model(ByTwos)
```

```ts
import { refines } from "temporal-typing";

@spec({ even: invariant((s: ByTwos) => s.twice % 2 === 0) })
export class ByTwos {
  twice: State<number> = 0;

  @requires((s: ByTwos) => s.twice < 20)
  @action()
  increment(): void {
    this.twice += 2;
  }

  @action()
  reset(): void {
    this.twice = 0;
  }

  @refines(Counter)
  refinesCounter() {
    return { x: Math.floor(this.twice / 2) };
  }
}

export const byTwosModel = new Model(ByTwos);
```

The mapping is real code too: calling it gives the counter that the other
stands for, which a test can compare with a real one. A ring buffer refining
a bounded queue is the full example:
[examples/bounded_queue.py](../examples/bounded_queue.py) and
[typescript/examples/bounded_queue.ts](../typescript/examples/bounded_queue.ts).

## 8. Models

A model makes a specification finite: values for its constants, and finite
domains for the types it quantifies over, keyed by type:

```python
from temporal_typing import Symmetry

PROCS = frozenset({Proc("p1"), Proc("p2"), Proc("p3")})

mutex_model = Model(Mutex, constants={"procs": PROCS}, domains={Proc: PROCS})
safety = Model(Mutex, constants={"procs": Symmetry(PROCS)}, domains={Proc: PROCS}, properties=())
bounded = Model(Tally, state_constraint=lambda s: s.x < 5)
```

```ts
import { modelValue, symmetry } from "temporal-typing";

const p1 = modelValue<Proc>("p1");
const p2 = modelValue<Proc>("p2");
const p3 = modelValue<Proc>("p3");
const PROCS = new Set([p1, p2, p3]);

export const mutexModel = new Model(Mutex, { constants: { procs: PROCS }, domains: { Proc: PROCS } });
export const safety = new Model(Mutex, { constants: { procs: symmetry(p1, p2, p3) }, domains: { Proc: PROCS }, properties: [] });
export const bounded = new Model(Tally, { stateConstraint: (s) => s.x < 5 });
```

- A domain is any finite collection of the type's values. Python keys it by
  the type, TypeScript by the type's name as written.
- A domain is never made up: a type the check needs and the model does not
  give is an error. Booleans and enumerations need none.
- A symmetry set lets the checker treat permutations of its model values as
  one state. It is dropped, with a warning, when the model checks a temporal
  property or a refinement, where it would hide behaviours.
- The actions, invariants and properties of a model pick clauses by name. A
  name that does not exist is an error, not a check of nothing.
- A state constraint bounds the search: a result holds of the states the
  search reached.

A PASS says nothing went wrong in the states the search reached; it does
not say the search reached the states that matter. A guard written too
strictly, or a constraint too tight, leaves them out, and every invariant
holds of what is left. A cover is a state the model must reach:

```python
from temporal_typing import Cover


@spec(can_fill=Cover(lambda s: s.n == s.cap), can_empty=Cover(lambda s: s.n == 0))
@dataclass
class Tank:
    cap: Constant[int] = 3
    n: State[int] = 0

    def fill(self) -> Annotated[None, Action(), Requires(lambda s: s.n < s.cap)]:
        self.n += 1

    def drain(self) -> Annotated[None, Action(), Requires(lambda s: s.n > 0)]:
        self.n -= 1


tank_model = Model(Tank)
```

```ts
import { cover } from "temporal-typing";

@spec({ canFill: cover((s: Tank) => s.n === s.cap), canEmpty: cover((s: Tank) => s.n === 0) })
export class Tank {
  cap: Constant<number> = 3;
  n: State<number> = 0;

  @requires((s: Tank) => s.n < s.cap)
  @action()
  fill(): void {
    this.n += 1;
  }

  @requires((s: Tank) => s.n > 0)
  @action()
  drain(): void {
    this.n -= 1;
  }
}

export const tankModel = new Model(Tank);
```

A cover is a predicate of one state, as an invariant is, and every model
of the specification checks each. Once the search is complete with no
other failure, a cover no state reached satisfies fails the model (`FAIL
cover can_fill`), with no trace: there is no behaviour to show. A state a
constraint keeps out does not count.

## 9. Checking

Temporal Typing does not check; checkers do, as `mypy` and `tsc` do for
types. Each language's front-end reads your declarations the way every
checker does, and reports what it finds wrong with them: an unknown name, a
predicate parameter that binds nothing, a `prime` in an invariant, code a
checker cannot give its meaning to, a type with no domain. A file it reports
nothing for is one a checker can check:

```
$ python -m temporal_typing examples/bank_account.py
examples/bank_account.py:75: small_account_model: BankAccount; 2 actions; invariants within_limit, ledger_matches_balance, ledger_append_only; bounded by a constraint; deposit.amount in 1..3; withdraw.amount in 1..3
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
```

```
$ npx temporal-typing typescript/examples/bank_account.ts
typescript/examples/bank_account.ts:66: smallAccountModel: BankAccount; 2 actions; invariants withinLimit, ledgerMatchesBalance, ledgerAppendOnly; state constraint
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
```

```
$ cargo run -q --manifest-path rust/Cargo.toml -p temporal-typing-frontend -- --source rust/temporal-typing/examples/bank_account.rs
rust/temporal-typing/examples/bank_account.rs:64: small_account_model: BankAccount; 2 actions; invariants within_limit, ledger_matches_balance, ledger_append_only; state constraint
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
```

With `--ir`, a front-end writes the models as a [Temporal IR](ir.md)
document, which a checker of any language reads. Tanny 0.5.0 and later
runs the front-end itself, installed in the project with
`npm install temporal-typing`, on a `.py` or `.ts` file or a directory of them;
for Rust it checks the IR that the Rust front-end writes:

```
$ tanny check examples/bank_account.py
PASS examples/bank_account.py::small_account_model  884 states; deposit.amount ∈ 1..3, withdraw.amount ∈ 1..3; bounded by state_constraint
```

```
$ tanny check typescript/examples/bank_account.ts
PASS typescript/examples/bank_account.ts::smallAccountModel  884 states; deposit.amount ∈ 1..3, withdraw.amount ∈ 1..3; bounded by state_constraint
```

```
$ cargo run -q --manifest-path rust/Cargo.toml -p temporal-typing-frontend -- --ir --source rust/temporal-typing/examples/bank_account.rs > bank_account.json
$ tanny check bank_account.json
PASS rust/temporal-typing/examples/bank_account.rs::small_account_model  884 states; deposit.amount ∈ 1..3, withdraw.amount ∈ 1..3; bounded by state_constraint
```

Predicates and bodies are a part of each language, given that language's
meaning: integers, booleans, strings, tuples or arrays, sets, maps and model
values; arithmetic, comparisons and the common library functions; in
bodies, assignment, changes in place of the state's collections,
conditionals, loops, assertions and exceptions. I/O and calls into other
libraries are not in it. Each language's page says exactly what is:
[Python](languages/python.md), [TypeScript](languages/typescript.md),
[Rust](languages/rust.md).

What a checker's result means:

- **PASS** holds for the finite model only: those constants, those domains,
  the states the constraint let it reach. A checker says which.
- **FAIL** comes with a behaviour: the states, the actions and their
  arguments. A *conformance* failure is a step where a method's body and its
  action's predicate disagree: it names the action, its arguments, the state
  before, and the variable or clause where the two part. Fix whichever is
  wrong; the point is that they can no longer differ silently.
- **ERROR** means nothing was checked, and says why.

A counterexample is the checker's reading of your code. Replay it on the
code itself before you fix anything: `python -m temporal_typing replay`
reads the steps of each FAIL in `tanny check --json`'s report, the state
after each step as [IR values](ir.md), and runs them on the code itself,
as `npx temporal-typing replay` does in TypeScript:

```
$ tanny check --json examples/die_hard.py > report.json
$ python -m temporal_typing replay report.json
NOT CONFIRMED examples/die_hard.py::spec_model  fill_big is not an action with a body: its step is not replayed
REPRODUCED examples/die_hard.py::impl_model  invariant not_solved is false after step 7
2 failures: 1 reproduced, 0 diverged, 1 not confirmed
```

```
$ tanny check --json typescript/examples/die_hard.ts > report.json
$ npx temporal-typing replay report.json
NOT CONFIRMED typescript/examples/die_hard.ts::specModel  fillBig is not an action with a body: its step is not replayed
REPRODUCED typescript/examples/die_hard.ts::implModel  invariant notSolved is false after step 7
2 failures: 1 reproduced, 0 diverged, 1 not confirmed
```

It imports the model's module, makes the specification's object with
`cls.__new__(cls)`, not `__init__`, and sets its constants to the model's
and its variables to the first state. It calls each step's action with the
step's arguments and compares every variable with the checker's after it;
a ghost variable is the checker's, set before each step and not compared.
Then it confirms the failure in Python:

| Kind | Confirmed when |
| --- | --- |
| `invariant` | the invariant, or the `Where` of the variable it names, is false in the last state |
| `runtime`, `assertion` | the action raises in the last state with some argument of its domain whose guard holds: an `AssertionError` for an assertion. An exception a `raise` statement raises is a refusal, not a failure |
| `deadlock` | no action, with any argument of its domain, can take a step in the last state: its guard is false, or its body raises |
| `property` | an action takes the last state back to the state the loop starts from (the trace's `back to state N`): the loop is taken once. That the property is false on it is the checker's |

Each FAIL is **REPRODUCED**; or **DIVERGED** at a step, with the variable
and the code's and the checker's values, or with the failure the code does
not have: the checker's reading of the code, or the specification, is
wrong, and that is the bug to fix first; or **NOT CONFIRMED**, with why: an
action with no body, a kind only a checker evaluates (`action-invariant`,
`refinement`, `conformance`), a predicate that reads `prime` or `enabled`,
a FAIL with no steps, or one whose trace is of a version replay does not
read ([ir.md §11](ir.md)). The command exits 1 when one diverged, 2 when the
report cannot be read, and 0 otherwise. `--pytest FILE` writes each
counterexample replayed as a test that asserts it is REPRODUCED, as the
Rust front-end's `--playback` does: it passes while the code has the bug,
and fails once the bug is fixed or the code no longer takes those steps.

In TypeScript, `npx temporal-typing replay report.json` does the same, with
the same output and exit codes, on the code as Node runs it, compiled by
TypeScript. The object is made with `Object.create`, not the constructor; a
guard is the action's `@requires` and its parameters' `Where`. A `throw`
statement is a refusal and `assert`'s error an assertion. JavaScript gives
`undefined` for an index out of range and goes past the safe integers
without throwing, so a `runtime` FAIL that no call throws is NOT CONFIRMED,
not DIVERGED.

The Rust front-end does not replay: its `--playback` writes each
counterexample as a test of the code
([rust/README.md](../rust/README.md#a-counterexample-as-a-test)).

`--test FILE` writes each counterexample replayed as a `node --test`
test, as `--pytest` does in Python.

A trace drives the code too. `tanny check --itf DIR` writes each FAIL's
trace in ITF, the trace format of Apalache and Quint, with the action each
state is reached by and its arguments (`mbt::actionTaken`,
`mbt::nondetPicks`). `from_itf(trace, model)` makes it a verdict that names
no failure; `replay` calls each action with its arguments and compares
every variable after each step. It is **REPRODUCED** when the code takes
every step, and **DIVERGED** at the first step it takes otherwise. A
string in a trace that names a model value of the model is that model
value, since ITF writes a model value by its name only. These lines are a
test, in pytest or unittest:

```sh
tanny check --itf tests/itf examples/die_hard.py
```

```python
import json
from pathlib import Path

from temporal_typing.replay import from_itf, replay

trace = json.loads(Path("tests/itf/die_hard.impl_model.itf.json").read_text(encoding="utf-8"))
outcome = replay(from_itf(trace, "impl_model"), "examples/die_hard.py")
assert outcome.status == "REPRODUCED", outcome  # its 7 steps are taken
```

In TypeScript, `fromItf` and `replay` are in `temporal-typing/replay`
([TypeScript](languages/typescript.md#replaying-a-counterexample)).

## 10. Property tests

A checker explores every state of a small model. A property test runs the
code itself, on random behaviours, as far past the model's bounds as you
ask, and on code a checker refuses as `unsupported`, floats for one. In
Python, `temporal_typing.testing` makes a model a
[Hypothesis](https://hypothesis.works) state machine. It needs the
`testing` extra. TypeScript and Rust have no property tests yet:

```sh
pip install 'temporal-typing[testing]'
```

One line in a test file is a test case, which `pytest` and `unittest` run:

```python
from dataclasses import replace

from temporal_typing.testing import machine

TestMutex = machine(mutex_model).TestCase
TestTally = machine(replace(bounded, state_constraint=None)).TestCase  # past the model's bound
```

`machine(model, domains=...)` adds to the model's domains or replaces
them, keyed the same way, by a collection or a Hypothesis strategy:
`domains={Positive: st.integers()}` draws any positive amount where the
model gave three. Hypothesis's `settings` set how many behaviours it tries
and how long each is: `TestMutex.settings = settings(max_examples=500,
stateful_step_count=100)`.

Each step is checked as [semantics.md](semantics.md) says:

| Declaration | In a property test |
| --- | --- |
| a variable's initial value | its default, or a value an `Init` conjunct `s.x == e` or `s.x in e` gives it, or else its type's domain; a draw where an `Init` clause is false is discarded |
| `Assume`, a constant's `Where` | hold of the constants |
| `Invariant`, a variable's `Where` | hold in the initial state and after every step |
| `Requires`, a parameter's `Where` | the action is taken only where they hold |
| a body | is the step; a `raise` means no step is taken, and is a failure if the body changed the state first, which Python keeps; any other error or a failed `assert` is a failure |
| an action's predicate | with a body, holds of every step; with none, is the step, from its conjuncts `prime(s.x) == e` |
| `Ensures`, the result's `Where`, `Modifies` | hold of every step |
| an opaque function's contract, in its module | holds of every call a step makes: what a checker trusts is tested |
| `ActionInvariant` | holds of every step that changes the state |
| a state or action constraint | a step past it is checked, and the behaviour goes on from the state before it |
| `Property`, `Fairness`, refinement, deadlock | are not checked |

A failure names the clause, the step and the states around it, and
Hypothesis shrinks the behaviour to a short one. A bank account whose
`withdraw` takes one too many:

```
AssertionError: Action of withdraw does not hold after withdraw(amount=1)
  before: balance=0, ledger=()
  after:  balance=-2, ledger=(-1,)
Failing test case: <state machine>
state = BankAccountMachine()
state.init(variables={'balance': 0, 'ledger': ()})
state.withdraw(args={'amount': 1})
```

A property test samples behaviours; it proves nothing. A pass means that
none of the behaviours it tried failed: DieHard's six-step solution, which
a checker finds at once, a run of 300 behaviours finds about one time in
ten. Liveness needs whole, infinite behaviours, so
`Property` and `Fairness` are left to a checker.

## 11. Runtime guard

A property test chooses the calls. The runtime guard checks the calls a
program makes itself: in Python, inside a `with guard(...)` block from
`temporal_typing.guard`, every call of a guarded class's action and of a
guarded contract function is checked against its clauses, as a
design-by-contract library checks its own:

```python
from temporal_typing.guard import GuardError, guard

tally = Tally(x=10)
with guard(Tally, clamp):
    clamp(5, 0, 9)  # 5, and its Ensures holds of it
    try:
        tally.increment()  # its Requires is false: the call is not made
    except GuardError as e:
        error = e
```

```
GuardError: Requires of increment does not hold before increment()
  state: x=10
```

A target is a specification class, a contract function, or a module, which
guards each such class and function it defines. For the block, the guard
replaces the class's actions and the function's code in place, so every
caller is checked, whatever name it imported them by; outside the block
nothing is checked, and nothing is imported unless you import the guard.
`@guard(Tally)` on a test function guards that test, in `pytest` and
`unittest` alike. TypeScript and Rust have no runtime guard yet.

| Declaration | On a guarded call |
| --- | --- |
| a parameter's `Where`, `Requires` | hold before the call; where one does not, the call is not made |
| a body | runs; a `raise` refuses the call, which must leave the state as it was (Python keeps a change made before the raise, and the model does not); any other error or a failed `assert` is a failure |
| an action's predicate, `Ensures`, the result's `Where`, `Modifies` | hold of the call's step |
| `Invariant`, a variable's `Where` | hold after the call |
| `ActionInvariant` | holds of a call that changes the state |
| a contract's `Requires`, its parameters' `Where` | hold before the call; where one does not, the call is not made |
| a contract's `Ensures`, its result's `Where` | hold of what the call returns |
| `Init`, `Assume`, `Property`, `Fairness`, refinement; an action with no body | are not checked |

A failure is a `GuardError`, an `AssertionError`, which names the clause,
the call and the state before and after it, as a property test's failure
does. An action that another action's body calls is part of that call's
step: its guard is checked where it is called, and the rest after the
outer call. A contract function a body calls is checked on its own call.
A ghost variable the body does not write takes the value the action's
predicate gives it, on the object.

The guard checks the calls that happen, not every call that could: it is a
test of the code, as a property test is, and leaves proofs to a checker.

## 12. Type checkers

The declarations are ordinary code of each language, so its type checker
checks a specification like any other code, predicates included.

- **Python.** The package is typed (PEP 561), and the declarations are
  ordinary `typing` constructs, so `mypy --strict`, Pyright and `ty` check
  them. In Pyright's strict mode, prefer named predicate functions to
  lambdas, whose parameters it cannot infer.
- **TypeScript.** `tsc --strict` checks them: a predicate's parameter is
  typed with the class, and `State<T>` is `T`. The front-end refuses a file
  `tsc` does not accept.
