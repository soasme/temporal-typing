# Checker Specification

`temporal-typing` declares; a *checker* verifies. This document says what a
checker must do to verify Python source annotated with `temporal-typing`, so
that any checker (one built on Manyan, TLC, Apalache, or something else) gives
the same verdict on the same source.

[semantics.md](semantics.md) defines what the declarations *mean*. This
document defines what a checker must *do* with them: how it finds them, which
Python it must accept, what it must reject, and what it must report.

The words MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119.

The one rule behind every section: **a checker never reports PASS for a
check it did not make.** Whatever it skips, guesses or cannot translate, it
says so.

---

## 1. Pipeline

A checker runs these stages on each source file:

1. **Resolve.** Parse the file, never import or execute it, and find the
   names bound to `temporal_typing` (§2).
2. **Extract.** Build, for every specification unit and every `Model`, a table
   of constants, variables, operators, clauses and actions (§3).
3. **Translate.** Give each unit a meaning in the checker's backend, usually a
   TLA⁺ module and `.cfg` (§5, §6).
4. **Check.** Run the backend over the finite model the `Model` describes (§7).
5. **Report.** Give one verdict per model or contract (§8).

The stages are separate so that the same extracted table can serve another
backend. A unit that fails at any stage gets an ERROR verdict; the other units
in the file go on.

## 2. Resolving names

- A checker MUST work from source alone (`ast` or equivalent). It MUST NOT
  import, execute or evaluate user modules, predicates or bodies.
- It MUST recognise every way of naming the library: `from temporal_typing
  import Init`, `from temporal_typing import Init as I`, `import
  temporal_typing as t` then `t.Init`, and `typing.Annotated` under any alias.
- A specification referenced from another file (`Refines[Abs]` where `Abs` is
  imported, a `Protocol` base class, a `Model` whose `spec` is imported) MUST
  be resolved by following the import to its source, relative to the file and
  to the search roots the user gives. If it cannot be resolved, the unit is an
  ERROR (`unresolved-import`). It MUST NOT be skipped.
- Inheritance follows Python's MRO: a subclass has its bases' declarations, and
  a method that overrides an annotated base method keeps the base's clauses.

## 3. Extracting a specification unit

The units are those of [semantics.md §2](semantics.md): a class, a `Protocol`,
an `Annotated[Cls, ...]` alias, a module, or a standalone function.

For each unit a checker builds:

| Table | From |
| --- | --- |
| Constants | `Constant[T]` fields |
| Variables | `State[T]` and `Ghost[T]` fields |
| Operators | `Pure[T]` methods, properties and functions |
| Clauses | `Assume`, `Init`, `Invariant`, `ActionInvariant`, `Property`, `Fairness` |
| Actions | Every declaration carrying `Action`, with its parameters, `Requires`, predicate, body, `Ensures`, `Preserves`, frame and fairness |
| Refinements | Every `Refines[...]` method, with its mapping |

### Binding predicate parameters

- In a method's clause, the first lambda parameter is the receiver (`s`). The
  others bind **by name** to the method's parameters, plus `result` in
  `Ensures`.
- In a standalone function's clause, every lambda parameter binds by name to a
  function parameter, plus `result` in `Ensures`.
- A lambda parameter that names nothing is an ERROR (`bad-binding`), reported
  at the lambda.

### Things that are errors

| Diagnostic | When |
| --- | --- |
| `role-conflict` | One symbol has two roles: `State[Constant[int]]`, or a base's `Constant` overridden as `State` |
| `level-error` | A clause uses a primitive above its level: `prime` in an `Invariant`, `eventually` in an `Action`, a variable in an `Assume` |
| `no-init` | A variable has no initial value: no `Init` mentions it, and it has no dataclass default or `__init__` assignment |
| `no-actions` | A unit with variables has no action |
| `bad-binding` | §3, above |

## 4. The Python a checker accepts

A checker MUST give every construct it accepts **its Python meaning**. Where
the backend's operator differs from Python's, the checker encodes Python's.
Everything else it MUST reject as `unsupported`, at the construct's line, in
Python terms (`list.append is not supported in an action body`), never as a
dump of the syntax tree.

### 4.1 Values

| Python | Meaning a checker must keep |
| --- | --- |
| `int` | Unbounded integers. `//` floors, and `%` takes the divisor's sign (`-7 % 3 == 2`, `7 % -3 == -2`). `/` gives a float: reject. |
| `bool` | `True` and `False`. Python's `bool` is an `int` (`True == 1`, `True + 1 == 2`): a checker either encodes that or rejects mixing `bool` with `int`. |
| `None` | One value, distinct from every other. `Optional[T]` is `T` or `None`. |
| `str` | Atoms compared by equality. String methods: reject. |
| `tuple[T, ...]` | Sequences indexed from 0. A negative index counts from the end. A slice clamps its bounds as Python does. An index out of range is an error in the checked behaviour (§8), not an undefined value. |
| `frozenset[T]` | Finite sets, with `\|`, `&`, `-`, `<=`, `<`, `in` and the `set` methods of the same names. |
| `dict[K, V]` | Finite functions. A missing key is an error in the checked behaviour. `in` tests keys. |
| `ModelValue` subclasses | Atoms equal only to themselves: same type and same name. |
| dataclass instances | Records; `dataclasses.replace` makes a changed copy. |

Equality between values of different types is `False` in Python. A checker
whose backend rejects such comparisons MUST rule them out statically or encode
them.

### 4.2 Expressions

Arithmetic, comparisons (chained ones too), `not`, conditional expressions,
`len`, `min`, `max`, `abs`, `sum`, `all`, `any`, `range`, `enumerate`, and
comprehensions over finite collections, with the meanings in
[semantics.md §8](semantics.md). In addition:

- **Truthiness.** `if xs:`, `while n:` and `not d` test emptiness or zero as
  Python does. A checker encodes it or rejects it. It MUST NOT pass a
  collection where the backend wants a boolean.
- **`and` / `or`** give one of their operands. Where the operands are not
  booleans (`a or 7`), a checker encodes that or rejects it.

### 4.3 Statements in an action body

| Statement | Meaning |
| --- | --- |
| `self.x = e`, `self.x += e`, local assignment, tuple unpacking | Sequential: a later statement reads what an earlier one wrote. |
| `self.items.append(v)`, `self.d[k] = v`, `self.items.pop()` and other in-place changes | The state variable changes. A checker SHOULD accept the common ones and MUST reject the rest. |
| `if` / `elif` / `else`, early `return` | Branches of the transition. |
| `for v in <finite collection>` | The loop, run to completion; `break` and `continue` keep their meaning. |
| `assert c` | A proof obligation: in every reachable pre-state where the action is enabled, `c` holds on that path. A failure is a FAIL of kind `assertion`. A checker MUST NOT drop an `assert`. |
| `raise E(...)` | That path gives no successor: the call fails. A `raise` after a write to state on the same path is `unsupported`. |
| A call to another action method on `self` | Its body runs in place. Its `Requires` becomes an obligation at the call site. |
| A call to a `Pure` operator or a function in the same unit | Its value. |
| Anything else (`try`, `with`, `yield`, `await`, `global`, `nonlocal`, I/O, other calls) | `unsupported`. |

A `Pure` function body follows the same rules, may use `while` (a checker MUST
bound or detect non-termination and report it), and MUST NOT write state.

## 5. Translation

This section uses TLA⁺. A checker with another backend MUST check the same
obligations.

### 5.1 Specification

- **Init** is the conjunction of the `Init` clauses, with each variable's
  dataclass default or `__init__` assignment where no `Init` gives it.
- **Next** is the disjunction of the actions, each quantified over its
  parameters' domains, as in [semantics.md §5](semantics.md). An action's
  transition comes from its **body** when it has one and from its predicate
  otherwise. In a *spec-only* run, a checker uses the predicates and ignores
  the bodies.
- **Frames.** A body leaves the variables it does not assign unchanged. A
  `Ghost` variable that the body does not assign takes the value the predicate
  gives it. `Modifies` and `Unchanged` are as in semantics.md.
- **Spec** is `Init /\ [][Next]_vars /\ Fairness`.

### 5.2 Obligations

| Obligation | Checked as |
| --- | --- |
| Each `Assume`, and `Where` on a `Constant` | `ASSUME` |
| Each `Invariant`, and `Where` on a variable | `INVARIANT` |
| Each `ActionInvariant` | `PROPERTY [][A]_vars` |
| Each `Property` | `PROPERTY` |
| **Conformance** of an action with both a predicate and a body | `INVARIANT`: for every parameter value in the domain, `Guard => Pred` with each `prime(v)` replaced by the body's new value of `v`, together with the action's `Ensures`, `Preserves`, `Where` on its result, and frame. |
| A `Pure` function's contract | For every argument tuple in the domains: `Requires /\ Where(args) => Ensures /\ Where(result)` with `result` the body's value |
| Each `assert` | §4.3 |

### 5.3 Refinement

For a concrete unit `C` and each `Refines[A]` mapping `m`, a checker MUST
check **all** of `C!Spec => A!Spec` under `m`:

1. `A`'s `Init` under `m`,
2. `[][A!Next]_(A!vars)` under `m`,
3. **every fairness condition of `A`** under `m` (its `WeakFairness`,
   `StrongFairness` and `Fairness` clauses),
4. `A`'s invariants and properties under `m`.

If a checker cannot check one of these, the verdict is ERROR, not PASS.

### 5.4 Symmetry

A checker MUST NOT apply a symmetry when the model checks a liveness property
or any refinement fairness (§5.3), as TLC's reduction is unsound there. It
MUST then warn that the symmetry was dropped.

## 6. Models

- Every name in a `Model` MUST exist: `init`, `actions`, `invariants` and
  `properties` entries, `constants` keys, and `domains` keys. A name that does
  not is an ERROR (`unknown-name`). This catches typos, which otherwise check
  nothing.
- Every constant without a default MUST be bound in `constants`.
- **Domains.** Every action parameter, function argument and `TypeVar` the
  check quantifies over MUST get a finite domain from the user: an entry in
  `Model.domains` (keyed by `"action.param"`, by parameter name, by type, or
  by `TypeVar`), a `Literal[...]` type, `bool`, or an `Enum`. A `Where`
  narrows a domain; it does not supply one. A checker MUST NOT make up a
  domain. A missing one is an ERROR (`missing-domain`).
- A standalone function is checked through a `Model` whose `spec` is the
  function, which is where its domains come from.
- `state_constraint`, `action_constraint`, `view`, `alias`, `postcondition`
  and `check_deadlock` are passed to the backend with their `.cfg` meaning.

## 7. Checking

A checker runs the backend once per `Model` and once per function contract,
each in isolation: no shared working directory, no change to the process's
current directory, safe to run in parallel.

## 8. Verdicts

Each model or contract gets one verdict.

**PASS** MUST say what was checked: the number of initial and distinct
states, the domains, whether a constraint bounded the search, and which
symmetries were applied or dropped. For example:

```
PASS bank_account.py::small_account_model  884 states; deposit.amount, withdraw.amount ∈ 1..3; bounded by state_constraint
```

**Vacuity.** Zero initial states is an ERROR (`vacuous`), not a PASS. An
action that is never enabled SHOULD be a warning.

**FAIL** MUST name its kind and what failed:

| Kind | Names |
| --- | --- |
| `assumption` | The `Assume` or `Where` |
| `invariant` | The `Invariant` or the variable's `Where` |
| `action-invariant` | The `ActionInvariant` |
| `conformance` | The action, its parameter values, and the conjunct that failed (predicate, `Ensures`, `Preserves`, frame on variable `v`) |
| `contract` | The function, its arguments and its result |
| `assertion` | The action and the `assert` line |
| `refinement` | The abstract spec and the part: init, step, fairness, invariant, property |
| `property` | The `Property` |
| `deadlock` | The state |
| `runtime` | An index out of range, a missing key, or a division by zero in the checked behaviour |

and give the trace in Python terms: variable names as declared, values as
Python would print them (tuples, frozensets, dicts, `None`, model values by
name), and for each step the action and its parameter values.

**ERROR** is either a user error with a diagnostic from §2–§6 at a
`file:line`, or an **internal** error: the backend rejected what the checker
generated. An internal error is the checker's bug and MUST be reported as
such, never as the user's FAIL.

Warnings (dropped symmetries, a public method that writes state but carries
no `Action`, an unused domain) go with the verdict and do not change it.

A command-line checker SHOULD exit 0 when every verdict is PASS, 1 when any is
FAIL, and 2 when any is ERROR. It SHOULD also give its verdicts in a
machine-readable form.

## 9. Conformance

A checker conforms to a `temporal-typing` release when it gives the expected
verdict for every case in that release's conformance suite (see
[ROADMAP.md](../ROADMAP.md)). Each case is a Python file whose module docstring
states the verdict expected for each model, by kind and name (`PASS`,
`FAIL conformance inc`, `ERROR unknown-name`).

## 10. Prior work

A prototype checker lived in Manyan at
[soasme/manyan@41a7aac](https://github.com/soasme/manyan/blob/41a7aac/python/manyan/temporal.py).
It translates to TLA⁺ and checks conformance as §5.2 does. Where it falls
short of this document is listed in [ROADMAP.md](../ROADMAP.md).
