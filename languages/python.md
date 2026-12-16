# Python

Specifications as type annotations. A specified class runs as it did, at no
cost, and `mypy --strict`, Pyright and `ty` check it as any other class.
Python 3.10 or later, with no dependencies.

```sh
pip install temporal-typing
```

## Reading a file

The front-end reads the declarations from source, without running them, as
every checker does, and reports what no checker could check:

```
$ python -m temporal_typing examples/hour_clock.py
examples/hour_clock.py:31: hour_clock_model: HourClock; 1 action; invariants type_ok
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
```

A checker reads the Python file itself: `tanny check examples/hour_clock.py`.

## The declarations

| Python | Meaning |
| --- | --- |
| `@spec(name=clause(...), ...)` on a class | a specification and its clauses: `Assume`, `Init`, `Invariant`, `ActionInvariant`, `Property`, `Fairness`, `Cover` |
| `x: State[T]`, `Constant[T]`, `Ghost[T]` | a variable, a constant, a ghost variable; a default is the initial value |
| a method whose return type is `Annotated[R, Action(pred?)]` | an action: its body is the transition, and must conform to `pred` |
| a method whose body is `...` | an action with no body: `pred` is the transition |
| `Requires(pred)`, `Ensures(pred)`, `Modifies("a", "b")` in the return type | the guard, an obligation of each step, the frame |
| a method or property returning `Pure[T]` | an operator predicates may call |
| a method returning `Refines[A]`, whose body returns `Refines(field=...)` | a refinement mapping |
| a function with `Requires` or `Ensures` in its return type | a function contract |
| a function with `Opaque()` in its return type | an opaque function: its body is not read, and its contract, trusted, stands for each call from an action's body |
| `Annotated[T, Where(pred, "name")]` | `T`, narrowed to the values the predicate holds of |
| `class Proc(ModelValue)`, `Proc("p1")` | a model value of a sort |
| `Model(Spec, constants=..., domains=...)` | a finite model: `actions`, `invariants`, `properties`, `state_constraint`, `action_constraint`, `check_deadlock`, and `by_contract`, the contracts whose calls in action bodies the check takes by their contract |
| `Symmetry(values)` | a constant whose model values are interchangeable |

A predicate is a `lambda` or a named function. Its first parameter is the
state, and the rest bind the action's parameters by name. `Ensures` binds
`result` too. `prime(e)` is `e` after the step, `unchanged(e)` is
`prime(e) == e`, and `enabled(s.action(args))` is whether the action may be
taken. `always`, `eventually`, `leads_to`, `weak_fairness(s.action(..))`
and `strong_fairness` are the temporal operators; `implies` and `choose`
are logic's. A domain is keyed by the type: `domains={Positive: range(1,
4)}`. `bool`, `Literal[...]` and an `Enum` need none.

## Python's meaning

A predicate or a body has the meaning Python gives it, and what a checker
cannot give that meaning is refused as `unsupported`, in Python's terms:

- `int` is unbounded. `//` floors, `%` takes the divisor's sign, and `/` is
  refused, as are floats.
- Tuples, lists, frozensets, sets, dicts, strings, `None` and model values
  are values, compared by value. A set's order is not kept: what iterating
  one in order would give is refused, unless the order cannot change it.
- An index out of range and a missing key are failures, as Python raises.
- `assert` is an assertion; `raise` means the call fails, and so the step is
  not taken.
- `try`, `with`, `match`, I/O and calls into other libraries are refused.
- A module is read as written, so what runs when it is imported and may
  change what it declares is refused, as a decorator other than `@property`,
  `@spec` and `@dataclass`, or `Account.withdraw = f` at the top of a module
  ([checker.md §2](../checker.md)).

[checker.md §4](../checker.md) is the whole of it, as every checker of
Python must read it. [constructs.md](constructs.md#python) lists each
construct the tests refuse, with its diagnostic.

## Type checkers

The package is typed (PEP 561), and the declarations are ordinary `typing`
constructs: `mypy --strict`, Pyright and `ty` check a specification as any
other code, predicates included. In Pyright's strict mode, prefer named
predicate functions to lambdas, whose parameters it cannot infer.
