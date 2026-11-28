# Backlog

The inventory taken at 0.3.0 (5abd653), and what is left of it. Each item
names its evidence; a done item says where it went. Pending decisions, which
are the maintainer's to make, are at the end.

## Duplicate implementations

| # | What | Evidence | Status |
|---|---|---|---|
| D1 | The library's vocabulary restated as strings | `CLAUSE_NAMES`, `ROLE_NAMES`, `METHOD_META` (`_values`), `ClauseKind` (`ir`), `CLAUSE_LIMITS` (`_spec`), `TEMPORAL_PRIMITIVES`, `FAIRNESS_PRIMITIVES` (`_subset`), the clause list in three messages | Done: `_vocab.py`, checked against `temporal_typing.__all__`, its clause classes and `Role`; `MODEL_FIELDS` is read from `temporal_typing.Model` |
| D2 | Two lists of mutating methods, which disagree | `_subset.MUTATORS` has `sort`, `reverse`, `*_update`; `_spec.unannotated`'s inline list does not, so `self.items.sort()` in a public helper is not warned about | Done: `_subset.fields_written`, over `MUTATORS`, is the one way to find what a body changes |
| D3 | Diagnostic codes as free strings | 25 codes in 48 `report.add` calls and three `error` wrappers; `CODES` again in `test_conformance`; again in checker.md §9 | Done: `ir.Code` is the list, mypy checks every call, a code's severity follows from `ir.WARNINGS`; the tests read both |
| D4 | Three `error` wrappers over `Report.add` | `Scanner.error`, `ModelBuild.error`, `Checker.error` | Open: they differ only in how they find the module; low value |
| D5 | A body checked two ways as a Pure function | `Scanner._contract` builds its own scope and pokes `Checker.checked_functions`; `Checker._function` does the same for a called function, with other parameter names | Done: `Checker.function` checks every module-level function's body, a contract's or one called, once |
| D6 | The members a state predicate sees, built twice | `SpecBuild.members`, and `ModelBuild.constraint`'s own, whose operator arity ignores defaults | Done: one `Members`, and `_syntax.arity` for every arity |
| D7 | A string annotation parsed in three places | `Scanner.mentions_library`, `Scanner._refines_target`, `Types._annotation` | Done: `_types.unquote` |
| D8 | A method's receiver and parameters, read inline | `args.args[0].arg if ... else` five times in `_spec`; `[*posonlyargs, *args]` five times | Done: `_syntax.py` |
| D9 | "imported from a module no search root holds" | 12 copies of the message | Done: `Unresolved.message` |
| D10 | `Members` as a Protocol and as a dataclass | `_subset.Members`, `_shared.Members`: the Protocol exists only to avoid an import cycle | Done: one dataclass in `_subset` |
| D11 | Test helpers that write a file and load it | `test_limits.run`, `test_frontend.read` | Won't do: two four-line helpers with different jobs (one is timed); a shared module costs more than it saves |

## Deviations from the architecture

| # | What | Evidence | Status |
|---|---|---|---|
| A1 | A module named for what it shares, not what it does | `_shared.py`: functions that take the scanner as their first argument | Done: deleted; its parts went to `Checker`, `Types` and `_spec` |
| A2 | One module, two jobs | `_values.py` holds `Values` and `Types` (690 lines); `Types` keeps a `Values` it never uses | Done: `_types.py` and `_values.py` |
| A3 | Reporting inside loading | `Report` lives in `_load.py`; `Unsupported` in `_values.py`, raised by four modules | Done: `_report.py` |
| A4 | Private access across modules | `SpecBuild` calls `Scanner._refines_target` | Done: `Types.refines_target`, with `mentions_library` and `params`: reading annotations is the types module's |
| A5 | A contract built inside the scanner | Specs and models have builders; contracts are 60 lines of `Scanner` | Done: `_contract.build_contract` |
| A6 | Callers fill a `Scope` that the callee overwrites | `Checker.body` resets `limit`, `in_body`, `writes`, `locals`; `check_predicate` resets `module` | Done: `Checker` builds every `Scope`; no other module names it |
| A7 | Stringly-typed kinds and levels | member kinds `"state"`, `"operator"`, ...; levels as bare ints | Done: `_vocab.Level`, `_subset.MemberKind`, `ir.FieldRole`, `_vocab.RoleName` |
| A8 | No enforced dependency direction | cycles `_scan` ↔ `_spec`/`_model`/`_shared` by `TYPE_CHECKING` imports, unrecorded | Done: the layer order is tested, the one back edge recorded ([ADR 0003](adr/0003-builders-and-scanner.md)) |

## Bugs the inventory found

| # | What | Evidence | Status |
|---|---|---|---|
| B1 | `str()` of a type with an unreadable part raises | `frozenset[Unknown]` gives `TypeRef("set", ())`; `TypeRef.__str__` indexes `args[0]`. 43 of 3,031 mutants. `tuple[int, Unknown]` silently becomes `tuple[int]` | Done: a type with an unread part is unread; `TypeRef` checks its arity when made |
| B3 | Two files of one module name share a namespace | Loading `a/spec.py` and `b/spec.py` read B's predicates in A's module, reported at A's lines, and gave both models one unit | Done: a unit is `(kind, file, name)`, and a predicate's module is found by its `Location` |
| B2 | The same `path` stored twice | `Spec.path`, `Contract.path`, `Model.path` beside `location.path` | Pending (P2): public IR; the front-end reads `location.path` only |

## Pending decisions

- **P1. Qualified names of two files of one module name.** `Spec.qualname`,
  `Refinement.target` and `ModelValueRef.sort` are dotted module names, as
  Python would give them. Two files loaded together under one module name
  (two `spec.py` outside any package) give equal qualnames, so a checker
  keying by qualname conflates them, and their model values of one sort
  name compare equal. Python itself has one `spec` per process. Options:
  refuse such a load with a diagnostic; qualify by file; or document it.
  The front-end's own reading is correct either way (B3).
- **P2. `Spec.path`, `Contract.path`, `Model.path`.** Each equals
  `location.path`. They are public IR, read by the CLI's JSON and by users,
  so deleting them breaks callers. Recommendation: deprecate in 0.4.0's
  docs, delete in 0.5.0. Until then the front-end itself reads only
  `location.path`.
