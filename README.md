# temporal-typing

`typing` says what values a program takes and gives. `temporal-typing` says
how its state may change: invariants, actions, contracts, fairness, temporal
properties and refinement, in the semantics of TLA⁺, written as ordinary
Python annotations.

```sh
pip install temporal-typing
```

```python
from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, Requires, State, Where, prime, spec

Positive = Annotated[int, Where(lambda x: x > 0)]


@spec(non_negative=Invariant(lambda s: s.balance >= 0))
@dataclass
class Account:
    balance: State[int] = 0

    def deposit(self, amount: Positive) -> Annotated[
        None,
        Action(lambda s, amount: prime(s.balance) == s.balance + amount),
    ]:
        self.balance += amount

    def withdraw(self, amount: Positive) -> Annotated[
        None,
        Requires(lambda s, amount: amount <= s.balance),
        Action(lambda s, amount: prime(s.balance) == s.balance - amount),
    ]:
        self.balance -= amount


model = Model(Account, domains={Positive: range(1, 4)}, state_constraint=lambda s: s.balance < 10)
```

`Account` is still ordinary Python: it runs with no checking and no cost,
and `mypy --strict` and Pyright check it as any other class. A checker reads
the same source and checks that:

- `non_negative` holds in every state `deposit` and `withdraw` can reach;
- each method body does what its `Action` says, so the code and its
  specification cannot drift apart unnoticed.

`temporal-typing` declares and does not check, as `typing` leaves checking to
mypy. [docs/checker.md](docs/checker.md) specifies what a checker must do,
and `temporal_typing.frontend` does the part every checker shares: it reads
the declarations from source, without running it, and rejects what no
checker could check. Try it on your own files:

```sh
python -m temporal_typing examples/
```

A checker built on [Manyan](https://github.com/soasme/manyan) is planned as a
package of its own.

## The declarations

| | |
| --- | --- |
| Roles | `Constant[T]`, `State[T]`, `Ghost[T]`, `Pure[T]`; `Annotated[T, Where(p)]` |
| Class clauses, by name in `@spec(...)` | `Assume`, `Init`, `Invariant`, `ActionInvariant`, `Property`, `Fairness` |
| Method clauses, in the return type | `Action`, `Requires`, `Ensures`, `Modifies`; `-> Refines[A]` for a refinement |
| Primitives | `prime`, `unchanged`, `enabled`, `implies`, `choose`, `always`, `eventually`, `leads_to`, `weak_fairness`, `strong_fairness` |
| Models | `Model`, `ModelValue`, `Symmetry` |

## Documentation

- [Guide](docs/guide.md): the tour.
- [Semantics](docs/semantics.md): what each declaration means in TLA⁺.
- [Checker specification](docs/checker.md): what a checker must accept, reject, check and report.
- [Examples](examples/): DieHard, a bank account, a ring buffer refining a
  queue, mutual exclusion, a semaphore, two-phase commit, function contracts.
  Each says the verdict a checker owes it.
- [Roadmap](ROADMAP.md) and [changes](CHANGELOG.md).

## Development

```sh
make check   # tests, the conformance suite, mypy, pyright, ruff
make fuzz    # the front-end against generated and mutated specifications
make bench   # docs/benchmark.md
```

Releasing:

```sh
scripts/bumpversion.py minor      # preview
scripts/bumpversion.py minor -y   # commit, tag, push; GitHub Actions publishes to PyPI
```

## License

MIT; see [LICENSE](LICENSE).
