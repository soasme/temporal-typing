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
