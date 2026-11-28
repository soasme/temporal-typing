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
