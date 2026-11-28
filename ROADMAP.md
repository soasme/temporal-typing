# Roadmap

0.2.0 is the declarations as they came from Manyan. 0.3.0 fixes what a
review of that code and of the prototype checker built on it found
([soasme/manyan@41a7aac](https://github.com/soasme/manyan/tree/41a7aac/temporal)).
The rule behind them: a checker never reports PASS for a check it did not
make, and the API gives it nothing to guess.

## 0.3.0

Done. Every item the review of 0.2.0 found is fixed; [CHANGELOG.md](CHANGELOG.md)
has the details.

- **A checker can be held to the spec.** [docs/checker.md](docs/checker.md)
  is rewritten for this API and lists every diagnostic. `tests/checker` is
  the conformance suite: a case for each way the prototype gave PASS or a
  wrong answer. The front-end checks every ERROR verdict and warning in it,
  and that every other case runs as plain Python. The examples state their verdicts too.
- **The shared front-end.** `temporal_typing.frontend` and `python -m
  temporal_typing` read the declarations from source, as every checker must,
  and give 25 diagnostic codes, each with a fixture in `tests/conformance`. A
  model is refused for the errors of what it reads, and the rest of its file
  is checked. It is fuzzed against mutated specifications (`make fuzz`), and
  each file it accepts must also run. It is benchmarked in
  [docs/benchmark.md](docs/benchmark.md).
- **Declarations stay off the type.** Class clauses go in `@spec(...)`, which
  adds nothing to the class: `clauses_of(cls)` gives them, and a `Protocol`
  keeps only its own members, on every Python from 3.10.
- **One way to say each thing.** `Fairness` for fairness, `Modifies` for
  frames, `s.x` and `prime(s.x)` for before and after in every clause,
  `None` for an action that returns nothing, and domains keyed by type.
- **Docs match what is checked.** semantics.md, guide.md and the README run
  as tests: their code runs, their models load with no errors, and their
  transcripts are what the front-end prints.

## 0.4.0

Done. The front-end's architecture, made one way to do each thing and held
there by tests ([docs/architecture](docs/architecture/README.md)). The
public API is unchanged; what a user sees change is more exact diagnostics.

- **Each fact has one home.** The library's names are one table checked
  against `temporal_typing.__all__`; diagnostic codes are a type, and a
  code's severity follows from it; Python syntax facts (a function's
  receiver, parameters, arity) are read one way.
- **The checker checks.** Every predicate, `Where`, body and called function
  goes through one `Checker` interface, which builds its own scopes;
  `_shared.py` and the scanner's reach into the checker are gone.
- **The architecture is tested.** A module importing from a layer below it,
  module-level mutable state, or a CLI reaching past the public API fails
  `make check`.
- **Bugs the inventory found.** Two files of one module name are read as two
  modules; a type with an unreadable part is unread rather than a smaller
  type; sorting, `del` or changing nested state in a public method is
  `unannotated-mutator`; keyword-only parameters no longer count toward a
  method's arity; a parameter whose type is an error no longer gives an
  `unknown-name` at every use.
- **Pending for the maintainer**:
  [docs/architecture/backlog.md](docs/architecture/backlog.md) P1
  (qualified names of two such files) and P2 (`Spec.path` beside
  `location.path`).

## Later

Known limits, none of which makes a checker report PASS for something it did
not check:

- `@dataclass(slots=True)` over `@spec` makes a new class, which
  `clauses_of` does not know. Put `@spec` outermost.
- Names imported from `typing_extensions` are not checked against the module.
- An expression nested a few hundred levels deep (`1 + 1 + ... + 1`) is
  refused as `unsupported`: the front-end recurses, and leaves Python's
  recursion limit alone.
- The front-end leaves Python's own runtime rules to Python: a dataclass
  field without a default after one with a default loads, and fails at import.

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
