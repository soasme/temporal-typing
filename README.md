# Temporal Typing

[![PyPI](https://img.shields.io/pypi/v/temporal-typing)](https://pypi.org/project/temporal-typing/)
[![npm](https://img.shields.io/npm/v/temporal-typing)](https://www.npmjs.com/package/temporal-typing)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://pypi.org/project/temporal-typing/)
[![Tests](https://github.com/soasme/temporal-typing/actions/workflows/test.yml/badge.svg)](https://github.com/soasme/temporal-typing/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Behavioural specifications for Python and TypeScript, written in the
language's own types and annotations.**

A type system says what values a program takes and gives. Temporal Typing
says how its state may change: invariants, actions, contracts, fairness,
temporal properties and refinement, with the semantics of
[TLA⁺](https://lamport.azurewebsites.net/tla/tla.html). The specification
sits on the code it specifies, so the two cannot drift apart unnoticed.

- **Plain code.** A specified class runs as it did, at no cost. Python's
  `mypy --strict`, Pyright and `ty`, and TypeScript's `tsc --strict`, check
  it as any other class.
- **TLA⁺ semantics.** Every declaration has one meaning in TLA⁺
  ([docs/semantics.md](docs/semantics.md)), whatever the language, so a
  model checker can check it.
- **One checker for every language.** Each language's front-end writes the
  models as a [Temporal IR](docs/ir.md) document; a checker of the IR, such
  as [Tanny](https://github.com/soasme/tanny), checks them all.
- **Property tests.** In Python, `machine(model).TestCase` from
  `temporal_typing.testing` runs the specification's own code as a
  [Hypothesis](https://hypothesis.works) state machine, past the model's
  bounds and on code a checker refuses, and checks every step against the
  clauses. It samples behaviours where a checker covers every state, and
  does not check liveness ([guide §10](docs/guide.md#10-property-tests)).
- **Runtime guard.** In Python, inside `with guard(Spec, contract_fn):`
  from `temporal_typing.guard`, every call of the guarded actions and
  contract functions is checked against their clauses, and one that breaks
  a clause raises `GuardError` naming it. Outside the block it costs
  nothing ([guide §11](docs/guide.md#11-runtime-guard)).

## Installation

```sh
pip install temporal-typing        # Python 3.10 or later, no dependencies
pip install 'temporal-typing[testing]'  # and Hypothesis, for property tests
npm install temporal-typing        # with TypeScript 5.9.3 to 6, Node 22 or later
```

## Quick start

The first specification in Leslie Lamport's *Specifying Systems* is a clock
that shows only the hour:

```tla
VARIABLE hr
HCini == hr \in (1 .. 12)
HCnxt == hr' = IF hr # 12 THEN hr + 1 ELSE 1
HC    == HCini /\ [][HCnxt]_hr
```

The same clock in Python, TypeScript and Rust (experimental), each with
the command that reads it and the command that checks it. Temporal Typing
declares and does not check, as a type system leaves checking to its
checker. Each language's front-end, shared by every checker, reads the
declarations without running them and rejects what no checker could check:

```python
from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Init, Invariant, Model, State, prime, spec


@spec(
    init=Init(lambda s: s.hr in range(1, 13)),
    type_ok=Invariant(lambda s: s.hr in range(1, 13)),
)
@dataclass
class HourClock:
    hr: State[int]

    def tick(self) -> Annotated[None, Action(lambda s: prime(s.hr) == (s.hr + 1 if s.hr != 12 else 1))]:
        self.hr = self.hr + 1 if self.hr != 12 else 1


hour_clock_model = Model(HourClock)
```

```
$ python -m temporal_typing examples/hour_clock.py
examples/hour_clock.py:31: hour_clock_model: HourClock; 1 action; invariants type_ok
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
$ tanny check examples/hour_clock.py
PASS examples/hour_clock.py::hour_clock_model  12 states
```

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

```
$ npx temporal-typing typescript/examples/hour_clock.ts
typescript/examples/hour_clock.ts:23: hourClockModel: HourClock; 1 action; invariants typeOk
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
$ tanny check typescript/examples/hour_clock.ts
PASS typescript/examples/hour_clock.ts::hourClockModel  12 states
```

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

```
$ cargo run -q --manifest-path rust/Cargo.toml -p temporal-typing-frontend -- --source rust/temporal-typing/examples/hour_clock.rs
rust/temporal-typing/examples/hour_clock.rs:25: hour_clock_model: HourClock; 1 action; invariants type_ok
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
$ cargo run -q --manifest-path rust/Cargo.toml -p temporal-typing-frontend -- --ir --source rust/temporal-typing/examples/hour_clock.rs > hour_clock.json
$ tanny check hour_clock.json
PASS rust/temporal-typing/examples/hour_clock.rs::hour_clock_model  12 states
```

`hr` is the state, `init` is `HCini`, and `tick`'s action is `HCnxt`:
`prime(s.hr)` is `hr'`. A checker reads this source and checks that the
type invariant holds in every state the clock can reach, and that the body
of `tick` does what its action says.

A counterexample a checker finds, `python -m temporal_typing replay
report.json` replays on the Python code itself, and `npx temporal-typing
replay report.json` on the TypeScript: each step, then the failure.
It says whether the code reproduces it, or where the code and the checker's
steps diverge ([guide §9](docs/guide.md#9-checking)). `--pytest` and
`--test` keep it as a test, and an ITF trace from `tanny check --itf`
drives the code the same way.

## The declarations

| | Python | TypeScript |
| --- | --- | --- |
| Roles | `State[T]`, `Constant[T]`, `Ghost[T]`, `Pure[T]`; `Annotated[T, Where(p)]` | `State<T>`, `Constant<T>`, `Ghost<T>`, `Pure<T>`; `Where<T, typeof p>` |
| Class clauses, by name in `spec` | `Assume`, `Init`, `Invariant`, `ActionInvariant`, `Property`, `Fairness` | `assume`, `init`, `invariant`, `actionInvariant`, `property`, `fairness` |
| Method clauses | `Action`, `Requires`, `Ensures`, `Modifies` in the return type; `-> Refines[A]` | `@action`, `@requires`, `@ensures`, `@modifies`; `@refines(A)` |
| Primitives | `prime`, `unchanged`, `enabled`, `implies`, `choose`, `always`, `eventually`, `leads_to`, `weak_fairness`, `strong_fairness` | `prime`, `unchanged`, `enabled`, `implies`, `choose`, `always`, `eventually`, `leadsTo`, `weakFairness`, `strongFairness`, `forall`, `exists`, `equal` |
| Models | `Model`, `ModelValue`, `Symmetry` | `Model`, `ModelValue`, `symmetry` |

Each language's page has the whole of it: [Python](docs/languages/python.md),
[TypeScript](docs/languages/typescript.md). Front-ends for
[Rust](docs/languages/rust.md) and [Blood](docs/languages/blood.md) are in the
repository, experimental and not released.

## Stability

1.0 freezes the Python library and its commands, the TypeScript package
and its commands, the Temporal IR and trace (version 0), the diagnostic
codes and the meaning in [docs/semantics.md](docs/semantics.md): a 1.x
release adds to them and fixes them, and only 2.0 removes or changes
them. [ROADMAP.md](ROADMAP.md) lists the surface exactly, and the
semantic versioning promise. The [Rust](docs/languages/rust.md) front-end is
experimental and outside it: it is in the repository, not released, and
may change in any release.
[Tanny](https://github.com/soasme/tanny), built on
[Manyan](https://github.com/soasme/manyan), checks what the front-ends
read; [docs/checker.md](docs/checker.md) specifies what any checker must do.

## Documentation

- [Guide](docs/guide.md): a tour of the declarations, in Python and TypeScript.
- Languages: [Python](docs/languages/python.md), [TypeScript](docs/languages/typescript.md), [Rust](docs/languages/rust.md) (experimental), [Blood](docs/languages/blood.md) (experimental); [the constructs each reads and refuses](docs/languages/constructs.md).
- [Semantics](docs/semantics.md): what each declaration means in TLA⁺.
- [Checker specification](docs/checker.md): what a checker must accept, reject, check and report.
- [Temporal IR](docs/ir.md): the JSON document a front-end of any language gives a checker.
- Examples, [in Python](examples/) and [in TypeScript](typescript/examples/):
  the hour clock, DieHard, a bank account, a ring buffer refining a queue,
  mutual exclusion, a semaphore, two-phase commit and function contracts,
  each with the verdict a checker owes it.
- [Changelog](CHANGELOG.md).

## AI & Agent Tooling

- **Agent skill:** [skills/temporal-typing/SKILL.md](skills/temporal-typing/SKILL.md) (installable with `npx skills add soasme/temporal-typing`) gives coding agents the declaration vocabulary, authoring rules, and Tanny verification workflow.
- **LLM docs:** [llms.txt](https://temporal-typing.julin.ai/llms.txt) and [llms-full.txt](https://temporal-typing.julin.ai/llms-full.txt).

## Contributing

Issues and pull requests are welcome. The tools come in the `dev` dependency
group:

```sh
make check   # every front-end's tests, the conformance suite, pyright, ty, ruff, tsc, clippy
make fuzz    # the front-end against mutated specifications
make bench   # re-measure docs/benchmark.md
```

## License

[MIT](LICENSE)
