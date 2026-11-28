# Roadmap

0.2.0 is the declarations as they came from Manyan. The fixes below come
from a review of that code and of the prototype checker built on it
([soasme/manyan@41a7aac](https://github.com/soasme/manyan/tree/41a7aac/temporal)).
The rule behind them: a checker never reports PASS for a check it did not
make, and the API gives it nothing to guess. All of them go into 0.3.0.

## 0.3.0

### A checker can be held to the spec

[docs/checker.md](docs/checker.md) says what a checker must do. This release
makes it testable.

- **Conformance suite** in `tests/checker/`: one Python file per case, each
  with the verdict it expects in its docstring (checker.md §9). A checker runs
  the suite. This repository checks that every case still imports and runs as
  plain Python. Cases, each one a way the prototype gave PASS or a wrong
  answer:
  - `Model(invariants=["typo"])`, unknown `constants` and `domains` keys:
    `ERROR unknown-name`
  - `Ensures(lambda x, r: ...)` on `def g(a)`: `ERROR bad-binding`
  - a `Where(lambda x: x < 0)` argument with no domain: `ERROR missing-domain`,
    and with an empty domain: `ERROR vacuous`
  - a contract with a bug only outside the given domain: PASS, with the domain
    named in the verdict
  - `Refines[Abs]` with `Abs` imported from another file: checked, or
    `ERROR unresolved-import`
  - a concrete spec that stutters forever where the abstract one has
    `WeakFairness`: `FAIL refinement fairness`
  - `assert` in an action body: `FAIL assertion`, never dropped
  - `raise` in an action body: no successor on that path
  - a public method that writes state with no `Action`: a warning
  - `Symmetry` together with a `Property`: the symmetry dropped, with a warning
  - `State[Constant[int]]`: `ERROR role-conflict`
  - one unsupported construct in a file: that unit is an ERROR, the rest are
    checked
  - Python meaning: `%` with a negative divisor, `if xs:`, `a or 7`,
    `True == 1`, `xs[-1]`, slices, an index out of range
  - drift between body and predicate, in value and in frame:
    `FAIL conformance`
- **Examples state their expected verdicts**, as suite cases do. `die_hard.py`
  fails on purpose. The function contracts in `contracts.py` get a `Model`
  with explicit domains (checker.md §6).

### Declarations stay off the type

- **Clause attributes are type members.** `init: Annotated[bool, Init(...)]`
  in a `Protocol` makes `init` a protocol member. A class with the right state
  and methods then fails `c: Counter = Impl()` under mypy ("missing protocol
  members: init, small"), and `c.init` type-checks but raises
  `AttributeError`. Make the external form `Annotated[Cls, Init(...),
  Invariant(...)]` the primary one, or give clauses one reserved slot. Then
  deprecate the attribute form, and drop the README's claim that the current
  form leaves the type untouched.
- **One way to say each thing.**
  - Fairness can be written three ways (`WeakFairness()` on an action,
    `Fairness(lambda s: weak_fairness(...))`, and `weak_fairness(..., on=)`).
    Keep one form for a single action and one for quantified fairness.
  - Framing can be written three ways (`Modifies`, `Unchanged`,
    `unchanged()`). Keep `Modifies` for the frame and `unchanged()` for the
    TLA⁺ operator inside predicates.
  - `Preserves(P)` is `Invariant(P)` checked as one action's obligation. Keep
    it only if that difference is worth a name.
- **One pre/post convention.** In `Action`, `s.x` is the pre-state and
  `prime(s.x)` the post-state. In `Ensures`, `s.x` is the post-state and
  `old(s.x)` the pre-state. Both appear on the same method. Pick one.
- **One return type for actions.** Protocol actions return
  `Annotated[bool, ...]` in `mutex.py` and `Annotated[None, ...]` in the
  guide.
- **Domain keys a checker can verify.** `"deposit.amount"` strings survive no
  refactor. Find a key a type checker can see, or at least keep checker.md §6's
  rule that unknown keys are errors.

### Docs match what is checked

- `semantics.md`:
  - Refinement (§9) lists the obligations of checker.md §5.3, abstract
    fairness included, instead of naming `INSTANCE ... WITH`.
  - `Symmetry` (§10) says when it is dropped.
  - "Conflicting roles are invalid" points to the checker's `role-conflict`.
- `guide.md` gains a *Checking* section: how to run a checker, that results
  hold for the finite model only, how to read a conformance failure, and the
  Python subset (checker.md §4).
- The README links checker.md and the roadmap, and names the checkers that
  pass the conformance suite.

## 1.0.0

The API is frozen once a checker passes the 0.3.0 suite on every example and
its API changes have been used for a release.

## The Manyan checker (a separate package)

A package joining Manyan and `temporal-typing` takes over from the prototype
in Manyan. On top of checker.md, what the prototype got wrong:

- `pip install` puts the native `manyan` on PATH, so `manyan check spec.py`
  fails ("Cannot open the configuration file spec.py.cfg"). Give the checker
  its own command.
- Diagnostics leak internals: an `ast.dump` for an unsupported call,
  "Unsupported statement in push: Expr" for `self.items.append(v)`, and
  Manyan's "Unknown operator `r'" or "Next cannot be a constant" for the
  user's mistakes.
- A conformance failure shows only the pre-state: no action, no parameters,
  no failing conjunct.
- It checks in-process with `os.chdir` (not thread-safe), and builds its
  options twice, once for the library and once for the executable.
- `emit_temporal(target)` treats any string containing `"\n"` as source.
- The compiler is one 2.7k-line file that writes TLA⁺ as strings, with
  parentheses everywhere to be safe. A small TLA⁺ syntax tree and printer
  would make its output stable and testable.
- Tests: a comparison against real Python (run the body in Python, check it
  with Manyan, compare), golden tests of the emitted TLA⁺ and `.cfg`, and the
  0.3.0 suite. These replace the kitchen-sink end-to-end tests.
