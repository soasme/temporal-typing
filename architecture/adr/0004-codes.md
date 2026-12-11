# 0004. A diagnostic's code is a type, and its severity follows from it

Status: accepted, 0.4.0.

## Context

The 25 codes are the contract between the front-end, checkers and users
(checker.md §9). At 0.3.0 they were free strings at 48 call sites, listed
again in a test and in the document, and each call also said whether it was
a warning.

## Decision

`ir.Code` is a `Literal` of every code, in the document's order; `Report.add`
and `Unsupported` take a `Code`, so mypy and pyright reject a misspelt one.
`ir.WARNINGS` lists the warnings, and the severity is computed from the
code. The conformance test and the architecture test read `ir.Code`; the
latter requires checker.md §9 to list exactly those codes, in order, with
exactly the warnings marked.

## Consequences

A new code is added in one place, and the build says where else it must
go: a fixture and a row of §9.
