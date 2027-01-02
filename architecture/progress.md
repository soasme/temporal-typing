# Progress

Each step: what changed, how behaviour was held, how it was verified.

The behaviour oracle: 3,031 inputs (the fuzz corpus and 3,000 deterministic
mutants of it), and for each the full IR a checker reads and every
diagnostic. A step that means to change no behaviour must leave all 3,031
fingerprints identical; a step that means to must account for each one that
changes ([ADR 0001](adr/0001-behaviour-oracle.md)).

## 1. Diagnostic codes have one source; reporting is its own module

- `ir.Code` lists the 25 codes; `ir.WARNINGS` the three that are warnings.
  `Report.add` takes no severity: the code gives it. A misspelt code is a
  mypy error at the call.
- `Report` and `Unsupported` move to `_report.py`.
- `test_conformance` and `test_architecture` read `ir.Code`; checker.md §9
  must list exactly those codes, in order, and mark exactly `WARNINGS`.
- Oracle: 0 of 3,031 fingerprints change.

## 2. The library's vocabulary has one table

- `_vocab.py` says what each exported name is: a role, a class, method or
  type clause, a primitive, a part of a model, a declaring name, or runtime
  only. Every name in `temporal_typing.__all__` is in exactly one group,
  the class clauses are the runtime's `_ClassClause` subclasses and
  `ir.ClauseKind`, and each role is its `Role` (all tested).
- The level of each clause is in that table; `Level` replaces bare ints,
  and says what each level is about.
- `MODEL_FIELDS` is read from `temporal_typing.Model`'s fields, not restated.
- The runtime's own `spec()` error names the clauses from its classes.
- Oracle: 0 of 3,031 fingerprints change.

## 3. One way to find the fields a body changes

- `_subset.fields_written(stmts, receiver)` finds every field assigned,
  deleted from, or changed in place through `MUTATORS`, however deep the
  subscript. The `unannotated-mutator` warning and the loop check both use
  it; the warning's own list of mutators, which lacked `sort`, `reverse`
  and the `*_update` methods, is gone.
- Behaviour change, intended: `del self.d[k]`, `self.items.sort()` and
  `self.x[k].append(v)` in a public helper now warn, and the warning names
  the first field changed in source order. Oracle: 15 of 3,031
  fingerprints change, all of them these warnings. A fixture covers each.

## 4. Types and values are two modules

- `_types.py`: `Types` and `Annotation`, what kind of class a definition is
  (`class_kind`, `enum_members`), and everything that reads an annotation,
  moved from the scanner and `_shared`: `mentions_library`,
  `refines_target`, `params`, and `unquote` for string annotations, which
  three places did each their own way.
- `_values.py` keeps `Values` only; `Types` no longer holds a `Values` it
  never used.
- Oracle: 0 of 3,031 fingerprints change.

## 5. `_shared.py` is gone: the checker checks predicates, and builds its own scopes

- `Checker` gains `bind`, `predicate`, `predicate_expr`, `wheres`,
  `expression` and `body`, each of which builds the `Scope` it needs; no
  caller makes or changes a `Scope` any more. `Members` is one dataclass,
  not a Protocol and a dataclass.
- `_syntax.py` holds what was read inline: `receiver`, `positional`,
  `param_names`, `arity`, `drop_docstring`, `is_ellipsis_body`, `unstar`,
  `unquote`.
- A contract is built by `_contract.build_contract`, and its body checked by
  `Checker.function`, once, like any function a predicate calls; the
  scanner no longer reaches into the checker. Whether a called function
  takes plain parameters is checked where it is called.
- `RawClass` and `RawMethod` live with their consumer, `_spec`.
- Behaviour change, intended: a body binds all its parameters, typed or
  not, and an action body inherited from a base reads the base's own
  parameter names; a method's arity counts the parameters a call can give
  by position. Oracle: 66 of 3,031 fingerprints change: 96 cascading
  `unknown-name` errors for a parameter whose type was already an error
  are gone, and 7 mutations of a parameter get the message for that. No
  model's verdict changes, and no other part of the IR.

## 6. The architecture is tested

`tests/test_architecture.py` now fails when a front-end module imports from
a layer below it, when a module has no layer, when the CLI imports anything
but the public `frontend`, when the declarations import the front-end, and
when a front-end module keeps a mutable table at module level (the ten that
did are `frozenset` and `MappingProxyType` now). A planted import of `_scan`
in `_values` fails it. ADRs 0002 to 0004 record the decisions so far.
Oracle: 0 of 3,031 fingerprints change.

## 7. A definition is known by its file, not its module name

- Found while reviewing `Loader.by_name`: loading two files with one module
  name (`a/spec.py`, `b/spec.py`) read one's predicates in the other's
  namespace, put the errors on the other's lines, and gave both models one
  unit. Now a report unit is `(kind, file, name)` (`Def.unit`), and a
  predicate's module is `Loader.module_at(p.location)`.
- `test_frontend.Identity` loads both orders; it fails on the code before.
- What qualified names mean for such files is a pending decision (P1).
- Oracle: 0 of 3,031 fingerprints change (each input is loaded alone).

## 8. A type is read whole or not at all, and the IR says so

- `tuple[int, Nowhere]` was `tuple[int]`, `frozenset[Nowhere]` a set of no
  item type whose `str()` crashed, and `int | Nowhere` was `int`. Now a
  type with a part that cannot be read is not read (the part is reported),
  and a field of such a type is still known by its role, so its uses do
  not cascade into unknown-name errors.
- `TypeRef.__post_init__` checks the arity of each kind (`ir.ARITY`) and
  that a union has two members; making it raise found an empty union the
  front-end built from `Union[()]`-like input, now reported.
- `fits` lost its "no item type" branches, and a dict domain value is
  checked key by key.
- Oracle: 58 of 3,031 fingerprints change, all in models that are refused
  both before and after; the one input whose `str()` crashed now reads.

## 9. Independent review

A reviewer given only the diff since 0.3.0 tried each moved helper, the
`TypeRef` invariant, report units by file, `module_at` and the frozen
tables on hand-made inputs. One regression: a method with only keyword-only
parameters had its first one read as the state. Its receiver is now
`_syntax.receiver`, as everywhere else; a fixture fails on the code before.
`make fuzz`: 3,000 rounds, 0 failures.
