# 0001. Refactoring is held to a behaviour oracle

Status: accepted, 0.4.0.

## Context

0.4.0 restructures the front-end. Its tests check the diagnostics of the
fixtures and the IR of a few programs; a refactor can change a message, a
domain's order, a frame or a location on any other input and pass them.

## Decision

Before a refactoring step, fingerprint the front-end on 3,031 inputs: the
fuzz corpus and 3,000 mutants of it made with a fixed seed. A fingerprint is
every diagnostic, and every field of every `Spec`, `Contract` and `Model` a
checker reads (expressions unparsed), with `PYTHONHASHSEED=0`. A step that
means to keep behaviour must reproduce every fingerprint; a step that means
to change it lists the inputs that changed and why.

The oracle is a working tool, kept out of the repository: its mutants are
regenerated from `fuzz/mutate.py`, and what it holds the code to is this
rule, not a file of expected output that would need updating for every
intended change.

## Consequences

Refactors land without a change in what any checker sees. Intended changes
are visible and counted.
