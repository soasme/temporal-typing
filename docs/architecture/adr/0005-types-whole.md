# 0005. A type is read whole or not at all, and a TypeRef says when it is malformed

Status: accepted, 0.4.0.

## Context

At 0.3.0 a container with a part the front-end could not read dropped the
part: `tuple[int, Nowhere]` became `tuple[int]`, `frozenset[Nowhere]` a set
with no item type, and `int | Nowhere` plain `int`. The diagnostic for the
part refused the model, so no checker ran on the wrong type; but the IR
held types no Python annotation means, `str()` of one crashed, and every
consumer (`fits`, checkers) needed a branch for the missing part.

## Decision

A type with an unread part is unread (`None`), as any other unread type is,
and the part's diagnostic says why. A field of such a type keeps its role
among the members, so its uses are not reported again. `TypeRef` checks,
when made, that a `seq` or `set` has one argument, a `dict` two, a scalar
none and a union two or more (`ir.ARITY`); a front-end bug that would build
another raises at once rather than reaching a checker.

## Consequences

A checker can index `t.args` by the kind without checking its length. The
oracle found one front-end path (an empty union) the invariant caught on
the first run; it is now a diagnostic.
