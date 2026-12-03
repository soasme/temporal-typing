# Temporal Typing

[![PyPI](https://img.shields.io/pypi/v/temporal-typing)](https://pypi.org/project/temporal-typing/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://pypi.org/project/temporal-typing/)
[![Tests](https://github.com/soasme/temporal-typing/actions/workflows/test.yml/badge.svg)](https://github.com/soasme/temporal-typing/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Behavioural specifications for Python, written as type annotations.**

`typing` says what values a program takes and gives. Temporal Typing says
how its state may change: invariants, actions, contracts, fairness, temporal
properties and refinement, with the semantics of
[TLA⁺](https://lamport.azurewebsites.net/tla/tla.html). The specification
sits on the code it specifies, so the two cannot drift apart unnoticed.

- **Plain Python.** A specified class runs as it did, at no cost, and
  `mypy --strict`, Pyright, and `ty` check it as any other class.
- **TLA⁺ semantics.** Every declaration has a meaning in TLA⁺
  ([docs/semantics.md](docs/semantics.md)), so a model checker can check it.
- **No dependencies.** Python 3.10 or later, and nothing else.

## Installation

```sh
pip install temporal-typing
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

The same clock in Python:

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


model = Model(HourClock)
```

`hr` is the state, `init` is `HCini`, and `tick`'s `Action` is `HCnxt`:
`prime(s.hr)` is `hr'`. A checker reads this source and checks that
`type_ok` holds in every state the clock can reach, and that the body of
`tick` does what its `Action` says.

Temporal Typing declares and does not check, just as `typing` leaves
checking to mypy. Its front-end, shared by every checker, reads the
declarations without running them and rejects what no checker could check:

```
$ python -m temporal_typing examples/hour_clock.py
examples/hour_clock.py:31: hour_clock_model: HourClock; 1 action; invariants type_ok
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
```

## The declarations

| | |
| --- | --- |
| Roles | `Constant[T]`, `State[T]`, `Ghost[T]`, `Pure[T]`; `Annotated[T, Where(p)]` |
| Class clauses, by name in `@spec(...)` | `Assume`, `Init`, `Invariant`, `ActionInvariant`, `Property`, `Fairness` |
| Method clauses, in the return type | `Action`, `Requires`, `Ensures`, `Modifies`; `-> Refines[A]` for a refinement |
| Primitives | `prime`, `unchanged`, `enabled`, `implies`, `choose`, `always`, `eventually`, `leads_to`, `weak_fairness`, `strong_fairness` |
| Models | `Model`, `ModelValue`, `Symmetry` |

## Status

Alpha. The declarations and the front-end (`temporal_typing.frontend`) are
complete and tested against a conformance suite. 

[Tanny](https://github.com/soasme/tanny) is a model checker for checking
Temporal Typing annotations. It's built on top of [Manyan](https://github.com/soasme/manyan).

See [docs/checker.md](docs/checker.md) specifies what any checker must do. The
API may change before 1.0 ([ROADMAP.md](ROADMAP.md)).

## Documentation

- [Guide](docs/guide.md): a tour of the declarations.
- [Semantics](docs/semantics.md): what each declaration means in TLA⁺.
- [Checker specification](docs/checker.md): what a checker must accept, reject, check and report.
- [Temporal IR](docs/ir.md): the JSON document a front-end of any language gives a checker.
- [TypeScript](typescript/README.md): the same declarations as TypeScript decorators and types, unreleased.
- [Rust](rust/README.md): the same declarations as Rust attributes, experimental: in the repository, not released.
- [Examples](examples/): the hour clock, DieHard, a bank account, a ring
  buffer refining a queue, mutual exclusion, a semaphore, two-phase commit
  and function contracts, each with the verdict a checker owes it.
- [Changelog](CHANGELOG.md).

## AI & Agent Tooling

- **Agent skill:** [skills/temporal-typing/SKILL.md](skills/temporal-typing/SKILL.md) (installable with `npx skills add soasme/temporal-typing`) gives coding agents the declaration vocabulary, authoring rules, and Tanny verification workflow.
- **LLM docs:** [llms.txt](https://temporal-typing.julin.ai/llms.txt) and [llms-full.txt](https://temporal-typing.julin.ai/llms-full.txt).

## Contributing

Issues and pull requests are welcome. The tools come in the `dev` dependency
group:

```sh
make check   # tests, the conformance suite, mypy, pyright, ty, ruff
make fuzz    # the front-end against mutated specifications
make bench   # re-measure docs/benchmark.md
```

## License

[MIT](LICENSE)
