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
- **Two decisions left to the maintainer**, taken in 0.5.0.

## 0.5.0

Done. What 0.4.0 left open, and the known limits it listed.

- **The IR has one path.** `Spec.path`, `Contract.path` and `Model.path`
  are gone; `location.path` is where a definition is. The CLI's JSON keeps
  its `"path"` key.
- **A qualified name names one specification.** Two files of one module
  name loaded together (two `spec.py` outside any package) are refused as
  `duplicate-module`, as Python has one module of a name.
- **`@dataclass(slots=True)` above `@spec`** is `misplaced-clause`: the
  class it makes has no clauses at run time, so `clauses_of` and a checker
  would disagree. `@spec` goes above it. Any other library name used as a
  decorator (`@State`, `@Init` on a method), which `make fuzz` found
  accepted, is `misplaced-clause` too.
- **`typing_extensions` names are checked** against its `__all__`, vendored
  and tested against the installed package.
- **A chain of operators reads at any length.** `x + x + ... + x` is read by
  a loop; only nesting the front-end recurses into (a subscript of a
  subscript, a few hundred deep) is refused as `unsupported`.

## 1.0.0

The bar ROADMAP set for 1.0.0 is met: a checker, Tanny, passes the whole
conformance suite (`tests/checker`, and the examples), and the API changes of
0.x have been used for releases. 1.0.0 freezes what follows, and
[Semantic versioning](#semantic-versioning) says what a later release may do
to it. What stands between 0.13.1 and 1.0.0 was
[issue 18](https://github.com/soasme/temporal-typing/issues/18): what would
change the API or let a checker report PASS for something it did not check
landed; the rest is under [1.x](#1x).

### The stable surface

| Of | What is frozen |
| --- | --- |
| Python library | each name of `temporal_typing.__all__`, with its signature and its meaning in [docs/semantics.md](docs/semantics.md); `temporal_typing.guard` (`guard`, `GuardError`); `temporal_typing.testing` (`machine`), and the `testing` extra that installs its Hypothesis; `temporal_typing.replay` (`replay`, `from_itf`, `Outcome`); `temporal_typing.frontend` (`load`, `files`, `Program`, and the IR classes in its `__all__`, which mirror IR 0) |
| Python command | `python -m temporal_typing [--json] [-q] [--root DIR] PATH ...` and `python -m temporal_typing replay REPORT [PATH ...] [--root DIR] [--pytest FILE]`: their options, and exit codes 0 (read, confirmed), 1 (an error, a diverged replay) and 2 (misuse) |
| TypeScript package | each name the package exports at `temporal-typing`, `temporal-typing/frontend` and `temporal-typing/replay`, with its type; the `temporal-typing [--ir] [-q] PATH ...` and `temporal-typing replay REPORT [PATH ...] [--test FILE]` commands, their options and exit codes; Node 22 or later; the `typescript` peer dependency, `>=5.9.3 <7`, which the front-end reads your code with |
| Documents | the Temporal IR, version 0 ([docs/ir.md](docs/ir.md), [schemas/ir.v0.json](docs/schemas/ir.v0.json)), and the trace, version 0 ([schemas/trace.v0.json](docs/schemas/trace.v0.json)): within a version a change only adds (ir.md §11) |
| Diagnostics | each of the 27 codes of [docs/checker.md](docs/checker.md) §9, and whether it is an error or a warning; a code is never renamed, removed or changed in severity |
| Meaning | [docs/semantics.md](docs/semantics.md) and what [docs/checker.md](docs/checker.md) says a checker MUST do; the verdict of each case of `tests/checker` |

### Not covered

- **The Rust front-end** (`rust/`) is experimental and not released. Its
  attributes, commands and IR may change in any release, 1.x included
  ([issue 28](https://github.com/soasme/temporal-typing/issues/28)).
- **The Blood front-end** (`blood/`) is experimental and not released, on the
  same terms.
- **What the front-ends read.** A front-end refuses what no checker could
  check, and which constructs that is can change in a release (see the
  semantic versioning below); [docs/languages/constructs.md](docs/languages/constructs.md)
  lists them for the version it is in.
- **The words.** A diagnostic's message and the summary lines a command
  prints are for people; only a code, and the IR and `--json`, are for
  programs.
- **Property tests.** What `machine` samples, and so which behaviours a
  test finds, is Hypothesis's and may change.
- **TypeScript's replay** confirms a FAIL only as far as JavaScript's own
  behaviour goes; what it leaves NOT CONFIRMED may shrink.
- **What is not an import or a command**: names that begin with an
  underscore, and `tests/`, `scripts/`, `bench/`, `fuzz/`, `skills/`,
  `docs/architecture` and the documentation site's build.
- **The checkers** (Tanny, and the Manyan one below) are other projects with
  their own versions: 1.0.0 says what they must do.

### Semantic versioning

1.y.z, with the frozen surface above.

- **A patch** fixes a defect and changes no API: a front-end refuses what it
  read wrongly, where a checker could report PASS for something it did not
  check, as a construct a body holds twice and changes in place; a
  front-end reads what it refused wrongly; a message, a document, a
  speed-up, a dependency.
- **A minor** adds: a name, an option, a command, an IR key, expression,
  operator, type or statement (the IR stays version 0, and a reader refuses
  what it does not know), a diagnostic code for a new check, a construct a
  front-end reads, a SHOULD in checker.md, a supported Python, Node or
  TypeScript; and drops one only after its end of life.
- **A major** does anything else: removes, renames or changes the meaning of
  what is frozen, changes a verdict of the conformance suite, adds a MUST to
  checker.md that a 1.0 checker fails, writes IR or trace version 1.

## 1.x

None of these changes what a user calls, installs or reads, and each is
additive or internal, so none waits for 2.0.

- **Move the TypeScript front-end off the compiler API**
  ([issue 12](https://github.com/soasme/temporal-typing/issues/12)):
  TypeScript 7 has none. It is internal: the commands, exports and IR stay,
  and 1.0.0 states the supported range, `>=5.9.3 <7`, as a peer dependency;
  until this lands, TypeScript 7 is refused with a message.
- **A guard and property tests in TypeScript**
  ([issue 22](https://github.com/soasme/temporal-typing/issues/22)): new
  exports.
- **Say which actions `machine` never took**
  ([issue 21](https://github.com/soasme/temporal-typing/issues/21)): a
  report, not a failure.
- **Warn when a `LeadsTo` is never triggered**
  ([issue 20](https://github.com/soasme/temporal-typing/issues/20)): a
  SHOULD in checker.md and a case in the suite, with a checker to say it.
- **Model a value that two places share**
  ([issue 25](https://github.com/soasme/temporal-typing/issues/25), and
  [soasme/tanny#39](https://github.com/soasme/tanny/issues/39)): both
  front-ends refuse it where a change in place would show; reading more of
  it is additive.
- **Replay confirms more in TypeScript**
  ([issue 26](https://github.com/soasme/temporal-typing/issues/26)).
- **Refuse a dataclass field without a default after one with**
  ([issue 27](https://github.com/soasme/temporal-typing/issues/27)): a
  module that cannot run.
- **Release the Rust front-end and bring it into the surface**
  ([issue 28](https://github.com/soasme/temporal-typing/issues/28)).
- **Run the tests that need Tanny, and the oldest TypeScript, in CI**
  ([issue 29](https://github.com/soasme/temporal-typing/issues/29)).

## The Manyan checker (a separate package)

A package joining Manyan and Temporal Typing takes over from the prototype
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
