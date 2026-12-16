# Architecture

What Temporal Typing is made of, who owns what, and the rules that keep it
that way. Read this before changing `src/`. The rules marked **enforced** are
checked by `tests/test_architecture.py`; breaking one fails `make check`.

## The product

Four things, in one distribution:

- **The declarations** (`temporal_typing`): what a user writes on Python
  classes and functions to state a TLA⁺ specification. Passive: importing,
  decorating and calling never run a predicate. Specified by
  [semantics.md](../semantics.md).
- **The front-end** (`temporal_typing.frontend`, and the CLI
  `python -m temporal_typing`): reads those declarations from source, never
  running them, and gives every checker the same resolved, checked
  declarations, or the diagnostics that make a checker refuse a model.
  Specified by [checker.md](../checker.md).
- **The replay** (`temporal_typing.replay`, and `python -m temporal_typing
  replay`): runs the code. It takes a counterexample a checker found,
  imports the model's module, calls each step's action on the
  specification's object and compares its state with the checker's. An
  ITF trace (`from_itf`) takes the same path, with no failure to confirm.
- **The run-time checks** (`temporal_typing.testing`, `temporal_typing.guard`):
  run the code and check its steps against the clauses, evaluated in
  Python. The property tests choose the behaviours; the guard checks the
  calls a program makes, inside a `with guard(...)` block only.

Checkers (the Manyan one, others) are separate packages that consume the
front-end's public IR. There is no UI, storage, network, authentication,
configuration file or environment variable: the inputs are paths and a checker's
report, and the outputs are a `Program`, replays' outcomes, or the CLI's
text and JSON.

## Modules and dependency direction

A module may import only modules above it in this list (**enforced**). The
builders reach back to the scanner for what they read recursively (a base's
specification, a model's specification); that is a `TYPE_CHECKING`-only
import, the one back edge allowed ([ADR 0003](adr/0003-builders-and-scanner.md)).

| Layer | Module | Owns |
|---|---|---|
| runtime | `temporal_typing/__init__.py` | The declarations users import. Imports nothing of the front-end. |
| IR | `frontend/ir.py` | The public data a checker reads: `Spec`, `Model`, `TypeRef`, `Diagnostic`, and `Code`, the diagnostic codes. A `TypeRef` checks its own arity when made ([ADR 0005](adr/0005-types-whole.md)). No dependencies. |
| syntax | `frontend/_syntax.py` | Facts of Python syntax alone: a function's receiver, parameters and arity; docstrings, `...` bodies, string annotations. |
| vocabulary | `frontend/_vocab.py` | What each library name is (role, clause, method clause, primitive, model) and the level of each clause and primitive. The one table the front-end reads names from. |
| reporting | `frontend/_report.py` | `Report` (diagnostics, each once, by unit) and `Unsupported`, the exception that becomes a diagnostic. |
| names | `frontend/_names.py` | Names a module reads and never binds, by Python's own scope analysis. |
| loading | `frontend/_load.py` | Modules from source; what each top-level name is bound to. |
| types | `frontend/_types.py` | Annotations into `TypeRef`s; what kind of class a definition is. |
| values | `frontend/_values.py` | Static values of constants and domains. |
| subset | `frontend/_subset.py` | The Python subset and levels: checking predicates and bodies. |
| builders | `frontend/_spec.py`, `_contract.py`, `_model.py` | Building one `Spec`, `Contract`, `Model` from its source. |
| scanner | `frontend/_scan.py` | Finding units in a module, building each once, in units of the report. |
| API | `frontend/__init__.py` | `load`, `files`, `Program`. |
| replay | `temporal_typing/replay.py` | Replaying a checker's counterexample on the code. Uses the public API only. |
| CLI | `temporal_typing/__main__.py` | Printing a `Program`, and each replay's outcome. Uses the public API only. |
| run-time clauses | `temporal_typing/_clauses.py` | A specification's or contract's clauses read from the class or function at run time; a step taken and checked as semantics.md says. Imports the declarations only. |
| property tests, guard | `temporal_typing/testing.py`, `guard.py` | Hypothesis state machines from a model; the clauses checked on real calls. Use the declarations and `_clauses` only; the property tests use the guard for opaque functions. |

## State ownership

All state lives for one `load()` call; nothing is global or shared between
calls (**enforced**: no module-level mutable state in `frontend/`).

| State | Owner | Written by |
|---|---|---|
| Diagnostics, units (`(kind, file, name)`), unit dependencies | `Report` | `Report.add`, `Report.unit` |
| Modules by file and by name, bindings | `Loader` | `Loader.load_path`, `Loader.bind` |
| Parsed type aliases | `Types` | `Types` |
| Evaluated module-level values | `Values` | `Values` |
| Functions already checked; every `Scope` | `Checker` | `Checker.function`, `Checker.predicate`, `Checker.body` |
| Raw classes, MROs, built specs, contracts, models | `Scanner` | `Scanner` |

## Single sources of truth

| Concept | Source | Derived or checked against it |
|---|---|---|
| Library names | `temporal_typing.__all__` | `_vocab` classifies every one exactly once (**enforced**) |
| Diagnostic codes | `ir.Code` | every `Report.add` call (ty), checker.md §9's table and the conformance fixtures (**enforced**) |
| A clause's or primitive's level | `_vocab` | `_spec`, `_subset` |
| `Model`'s fields | `temporal_typing.Model` | `_vocab.MODEL_FIELDS` (**enforced**) |
| Methods that change a value in place | `_subset.MUTATORS` | `_subset.fields_written`, which `_spec` reads frames from |
| Where a declaration is | `Location` | the IR has no other path |
| A module | its dotted name, as in Python | `Loader.by_name`; a second file of one name is refused (`duplicate-module`) |

## Decisions

[adr/](adr/) holds the decisions and why; [backlog.md](backlog.md) what is
left; [progress.md](progress.md) what each step changed and how it was
verified.
