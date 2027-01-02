# 0002. The front-end reads library names from one table, checked against the library

Status: accepted, 0.4.0.

## Context

The front-end recognises a name by comparing a binding to strings:
`"Invariant"`, `"Action"`, `"weak_fairness"`. At 0.3.0 those strings were
restated in seven tables in four modules and three hand-written messages,
and a name added to `temporal_typing` was silently a stranger to the
front-end.

## Options

1. Derive the tables from the runtime classes (`_ClassClause.__subclasses__()`
   and so on). One source, but what the front-end knows about each name (a
   clause's level, how many formulas a temporal operator takes) still needs a
   table, and the runtime would carry checker semantics.
2. One explicit front-end table, and a test that holds it to the runtime.

## Decision

Option 2: `_vocab.py` puts every name of `temporal_typing.__all__` in
exactly one group, with the level of each class clause and the arity of each
temporal operator. `tests/test_architecture.py` checks the partition, that
the class clauses are the runtime's clause classes and `ir.ClauseKind`, and
that each role is its `Role`. What can be read from the runtime without
semantics is read: `MODEL_FIELDS` from `temporal_typing.Model`.

## Consequences

Adding a name to the library fails the tests until the front-end says what
it is. The runtime stays free of checker semantics.
