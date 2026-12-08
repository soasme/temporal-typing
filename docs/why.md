# Why Temporal Typing

Type checkers remove whole classes of bugs by checking what values go into
and out of functions. Many of the hardest bugs are not of a value's shape
but of how state changes over time:

- a balance that drops below its credit limit after a run of withdrawals;
- a lock or a queue that starves a waiting process under contention;
- a ring buffer whose head index wraps one off after a push and a pop;
- a transaction manager that commits before every resource manager has
  prepared.

## The specification drifts from the code

Specification languages such as TLA⁺ find these bugs before production. But
a `.tla` file lives apart from the code: as the code changes, the two drift
apart, and nothing says so.

Temporal Typing puts the specification on the code, in the language's own
annotations: Python's type annotations, TypeScript's decorators and types.

- **One source of truth.** When an action has both a predicate and a body,
  a checker checks the body does what the predicate says, in every
  reachable state, for every argument.
- **No new language first.** Predicates and bodies are the language's own
  code, with the language's own meaning: Python's `//` floors, TypeScript's
  `number` stops at the safe integers.
- **Start small.** One invariant on a class whose methods are actions, then
  guards, postconditions, ghost state, fairness and refinement as they are
  needed.
- **One checker for every language.** The declarations mean the same thing
  in every language ([semantics.md](semantics.md)), and each language's
  front-end writes the same [Temporal IR](ir.md), which one checker checks.

## How it compares

| Tooling | Checks | Cost at run time | Counterexamples |
| --- | --- | --- | --- |
| a type checker | the shapes of values, interfaces | none | type errors |
| unit and property tests | sampled inputs and traces | at test time | random or hand-written cases |
| TLA⁺ and TLC | every state of a model, liveness | none: a separate file | TLA⁺ traces, which may drift from the code |
| **Temporal Typing and a checker** | every state of a model, liveness, contracts, and that the code conforms | none: the declarations are passive | the shortest trace, in the language's values |

## One rule

A checker never reports PASS for a check it did not make. It does not make
up a domain, skip what it cannot resolve, or pass a construct it cannot
give its exact meaning in the source language. What it cannot check is an
ERROR, which says why ([checker.md](checker.md)).

## What a review reads

A PASS says the code does what its specification says, in every state of
the model. It cannot say the specification is the one that was meant. So
a review of a specified change reads what says what is meant:

- the clauses: `Assume`, `Init`, `Invariant`, `ActionInvariant`,
  `Property`, `Fairness`, each action's predicate, `Requires`, `Ensures`,
  `Modifies` and `Where`, and the mapping of a `Refines`;
- the code they call: `Pure` helpers and operators;
- the body of an action that has no predicate, as its body is its
  transition;
- the `Model`: its domains, constants, `state_constraint` and `Symmetry`,
  which bound what was checked.

The body of an action that has a predicate is checked against it, and of
a contract against its `Ensures`: for what those say, a review can skip
it. A change that makes one of the first four weaker passes as easily as
one that makes it stronger, and only a review can tell them apart.
