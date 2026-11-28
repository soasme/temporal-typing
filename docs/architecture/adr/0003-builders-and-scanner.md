# 0003. Builders are given the scanner; it is the one back edge

Status: accepted, 0.4.0.

## Context

Building a specification reads other units: its bases, the specification a
refinement names, the functions its predicates call. Building a model reads
its specification or contract. The scanner owns the caches that make each
unit read once, and the report's units that decide which errors refuse
which model.

## Options

1. Pass each builder callbacks (`spec_of`, `contract_of`, `mro_of`, ...):
   no back edge, but six parameters that are the scanner by another name.
2. A context object the scanner and builders share: a second home for the
   same state.
3. Give each builder the scanner, typed through a `TYPE_CHECKING` import.

## Decision

Option 3. `_spec.SpecBuild`, `_model.ModelBuild` and
`_contract.build_contract` take the `Scanner`; that import is for type
checking only, and is the one import against the layer order that
`tests/test_architecture.py` allows. A builder is a class when it carries
state across its steps (a specification's members, a model's used domains),
and a function when it does not (a contract).

## Consequences

The recursion between units stays explicit and in one place. A new kind of
unit is a new builder beside these, given the scanner.
