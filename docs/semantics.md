# Semantics

This document defines what Temporal Typing declarations mean, in TLA⁺
(*Specifying Systems*, Lamport 2002), whatever the language they are written
in. [checker.md](checker.md) defines what a checker must do with them, and
each language's page how it writes them: [Python](languages/python.md),
[TypeScript](languages/typescript.md), [Rust](languages/rust.md).

Declarations are passive. Importing a module, decorating a class,
constructing a clause or a model, instantiating a class and calling its
methods never run a predicate. The expression primitives (`prime`,
`always`, ...) fail if the program calls them.

A module declares what its source says. Code that runs as it is imported
and changes a declaration, as a decorator that replaces an action or an
assignment to a class or its prototype, would make the code that runs other
than the code read, and a checker refuses it
([checker.md §2](checker.md)).

A declaration is named here by what it is: a *variable*, an *action*, an
`Init` clause. The tables give its form in Python and in TypeScript.

## 1. Units

A **specification** is a class: in Python plain, a `@dataclass`, a
`typing.Protocol` or `Generic`; in TypeScript a class, abstract or not,
generic or not. Its declarations are:

| Declaration | Python | TypeScript | TLA⁺ |
| --- | --- | --- | --- |
| constant | `c: Constant[T]` | `c: Constant<T>`, or a `readonly` constructor parameter | `CONSTANT c` |
| variable, ghost variable | `v: State[T]`, `g: Ghost[T]` | `v: State<T>`, `g: Ghost<T>` | `VARIABLE v`, `VARIABLE g` |
| clauses | `@spec(name=Clause(...), ...)` | `@spec({ name: clause(...) })` | named clauses (§4) |
| operator | a method or property returning `Pure[T]` | a method or getter returning `Pure<T>` | operator `op` |
| action | a method whose return type is `Annotated[R, Action(...), ...]` | a method or property with `@action(...)` | action `act` (§5) |
| refinement mapping | a method returning `Refines[A]` | a method with `@refines(A)` | refinement mapping (§8) |

A **contract** is a module-level function with a precondition or a
postcondition (§7): in Python, `Requires` or `Ensures` in its return type;
in TypeScript, `contract({ requires, ensures }, function f() {...})`. An
*opaque* function (§7) is a contract too, with or without them.

A **model** (§9) names one specification or contract and makes it finite.

Ghost variables are variables the specification keeps and the
implementation need not: a history, a prophecy. They are in `vars` like any
other.

### Inheritance

A class has the declarations of its bases, in the language's order of
resolution. A method that overrides an action of a base keeps the base's
clauses: the override's body must conform to the base's action predicate
and satisfy its guards, postconditions and frame. A base's clauses become
the subclass's own, assumptions included. Inheritance is composition, not
refinement; refinement is §8's.

## 2. Levels

Every expression has a TLA⁺ level, and every clause allows up to one:

| Level | Allows | Clauses |
| --- | --- | --- |
| 0, constant | constants, constant operators | `Assume`, a refined type of a constant |
| 1, state | level 0 and variables | `Init`, `Invariant`, `Cover`, guards, other refined types, operators, a model's state constraint |
| 2, action | level 1 and `prime`, `unchanged`, `enabled`, the result | `Action`, `ActionInvariant`, postconditions, a model's action constraint |
| 3, temporal | level 2 and `always`, `eventually`, leads-to, weak and strong fairness | `Property`, `Fairness` |

`enabled(A)` is a state-level expression, so an invariant may use it. Weak
and strong fairness belong in a `Fairness` clause only.

## 3. Values and types

A declared type gives the set of values a name takes:

| Values | Python | TypeScript |
| --- | --- | --- |
| integers | `int` | `number` (the safe integers), `bigint` |
| booleans, strings | `bool`, `str` | `boolean`, `string` |
| no value | `None` | `undefined` |
| finite sequences | `tuple[T, ...]`, `list[T]` | `readonly T[]`, `T[]`, tuples |
| finite sets | `frozenset[T]`, `set[T]` | `ReadonlySet<T>`, `Set<T>` |
| finite functions | `dict[K, V]` | `ReadonlyMap<K, V>`, `Map<K, V>` |
| a value or none | `Optional[T]`, `T \| None` | `T \| undefined` |
| enumerated values | `Literal["a", "b"]`, an `Enum` | a union of literals |
| the model values of a sort | a `ModelValue` subclass | `ModelValue<"Sort">` |
| the values the model gives | a type variable | a type parameter |

No other type, a class's included, has values a checker can give it.

A **refined type**, `T` narrowed by a predicate `p`, is `{x \in T : p(x)}`:
in Python `Annotated[T, Where(p)]`, in TypeScript `Where<T, typeof p>`.
Several are conjoined. Where it sits decides what it obliges:

| Position | Meaning |
| --- | --- |
| a constant's type | an assumption: `ASSUME p(c)` |
| a variable's type | an invariant: `[]p(v)` |
| an action or function parameter's type | part of the guard: only such arguments are taken |
| a return type | an obligation on the result |

Values have their source language's meaning, not TLA⁺'s where the two
differ: how integer division rounds, how a remainder takes its sign, how
far integers go, how sequences are indexed, what a condition counts as
true. An error in the checked behaviour (an index out of range, a missing
key, division by zero, an arithmetic overflow, a failed assertion) is a
failure of the specification, not an undefined value. Each language's page
says what its meaning is.

A value is held once. A list, set, dict or array that a program holds under
two names (`self.ys = self.xs`), or twice in one container
(`[self.xs] * 2`), is one value in the language and two in TLA⁺, and the two
differ where a change in place shows through the other name. No meaning is
given to that here: a front-end refuses a body that puts a value under a
second name or inside another container, in any form, and changes it in place,
unless what it holds is a copy ([checker.md §4.3](checker.md)), and
how to read one that nothing changes is left to a later release
([ROADMAP.md](../ROADMAP.md)).

## 4. Class clauses

The class's clauses are named by their key. The predicate's one parameter,
`s`, is the specification's state.

| Clause | Python | TypeScript | Means |
| --- | --- | --- | --- |
| `Assume` | `Assume(p)` | `assume(p)` | `ASSUME p`, of the constants |
| `Init` | `Init(p)` | `init(p)` | `p` holds in the initial state |
| `Invariant` | `Invariant(p)` | `invariant(p)` | `[]p` |
| `ActionInvariant` | `ActionInvariant(p)` | `actionInvariant(p)` | `[][p]_vars`: every step satisfies `p`, over `s.x` and `prime(s.x)` |
| `Property` | `Property(p)` | `property(p)` | the temporal formula `p` holds of every behaviour |
| `Fairness` | `Fairness(p)` | `fairness(p)` | `p`, of weak and strong fairness, is assumed |
| `Cover` | `Cover(p)` | `cover(p)` | some state the model reaches satisfies `p` (§9) |

**Init** is the conjunction of the `Init` clauses and, for each variable with
a default (`x: State[int] = 0`, `x: State<number> = 0`, a dataclass field's
default), `x = default`. A constructor is ordinary code and does not take
part. A variable that has no default and that no `Init` clause mentions is
an error.

**Spec** is

$$\text{Init} \land \square[\text{Next}]_{\text{vars}} \land \text{Fairness}$$

where `vars` is every variable and ghost variable, `Next` is §5's, and
`Fairness` is the conjunction of the `Fairness` clauses. Each `Assume`,
`Invariant`, `ActionInvariant` and `Property` is then a claim about `Spec`.

A `Cover` is a claim of another kind: not that every behaviour satisfies
something, but that some state is reachable, so that a specification
whose guards or constraints rule out what it is for does not pass by
checking nothing. It is a claim about a model's reachable states (§9), not
about `Spec`; fairness plays no part in it.

## 5. Actions

A method is an action when it carries an action clause:

```python
def withdraw(self, amount: Positive) -> Annotated[
    Positive,                                      # what the method returns
    Requires(lambda s, amount: amount <= s.balance),
    Action(lambda s, amount: prime(s.balance) == s.balance - amount),
    Ensures(lambda s, amount, result: result == amount),
    Modifies("balance"),
]:
    self.balance -= amount
    return amount
```

```ts
import { action, ensures, modifies, prime, requires, spec, type State, type Where } from "temporal-typing";

const positive = (x: number) => x > 0;
type Positive = Where<number, typeof positive>;

@spec({})
export class Account {
  balance: State<number> = 0;

  @requires((s: Account, amount: Positive) => amount <= s.balance)
  @action((s: Account, amount: Positive) => prime(s.balance) === s.balance - amount)
  @ensures((s: Account, result: Positive, amount: Positive) => result === amount)
  @modifies("balance")
  withdraw(amount: Positive): Positive {
    this.balance -= amount;
    return amount;
  }
}
```

A predicate binds its first parameter to the state and the others to the
method's parameters: by name in Python, with `result` for the return value
in a postcondition; by position in TypeScript, with the result after the
state in a postcondition. A predicate may leave out parameters it does not
use (in TypeScript, those after the last it uses). In every predicate,
`s.x` is the value before the step and `prime(s.x)` the value after it.

| Clause | Python | TypeScript | At most | Means |
| --- | --- | --- | --- | --- |
| guard | `Requires(p)` | `@requires(p)` | any number, conjoined | the action is enabled only where `p` holds |
| action | `Action(p)`, `Action()` | `@action(p)`, `@action()` | one | the action's transition, below |
| postcondition | `Ensures(p)` | `@ensures(p)` | any number, conjoined | every step of the action satisfies `p` |
| frame | `Modifies("v", ...)` | `@modifies("v", ...)` | one | the action changes no variable but these |

### Transition

The **body** is the method's code. A method with no code has none: in
Python a body of `...` (with or without a docstring), in TypeScript a
property declared with a function type (`name!: (p: P) => void`). A body that does nothing (`pass`, `{}`) is a body: it
changes nothing.

- With a body, the body is the transition: running it from the state `s`
  with arguments `args` gives the next state. A path that raises or throws
  gives no next state: the call fails.
- With no body, the action's predicate is the transition. An action with
  neither is an error.

For each action $A$ with parameters $p_1, \dots, p_k$ of types $T_1,\dots,T_k$:

$$A^{\exists} \triangleq \exists p_1 \in D_1, \dots, p_k \in D_k : \text{Guard}_A \land \text{Transition}_A \land \text{Frame}_A$$

where $D_i$ is the domain of $T_i$ (§9), and $\text{Next} \triangleq \bigvee_A A^{\exists}$.

### Frame

An action changes only the variables in its frame, and leaves every other
variable unchanged:

1. with a frame clause, the variables it lists;
2. otherwise, with a body, the variables the body assigns or changes in
   place;
3. otherwise, the variables its predicate puts under `prime(...)`.

A ghost variable the body does not assign takes the value the predicate
gives it, so an implementation need not keep a ghost.

### Conformance

An action with both a predicate and a body claims the body implements the
predicate. In every reachable state, for every argument in the domains where
the guard holds, the step the body takes satisfies the action's predicate,
every postcondition, the refined return type, the frame, and every
assertion the body reaches. This is how a specification and the code it
describes are kept from drifting apart.

## 6. Operators

A method, property, getter or function returning `Pure[T]` (Python) or
`Pure<T>` (TypeScript) is an operator: predicates may use it
(`s.available`), and its body must not change state.

## 7. Contracts

A function with a precondition or a postcondition is checked on its own:
for every argument tuple in the domains where every precondition and
parameter refinement holds, the body returns, and the result satisfies
every postcondition and the return type's refinement. Its predicates bind
the function's parameters, and the result, as an action's do (§5).

### Opaque functions

An **opaque** function is a contract whose body is not read: in Python
`Opaque()` in its return type, in TypeScript `opaque: true` among the
contract's clauses.

| Python | TypeScript |
| --- | --- |
| `def parse(text: str) -> Annotated[int, Opaque(), Ensures(lambda result: result >= 0)]` | `contract({ ensures: [(result: number, _text: string) => result >= 0], opaque: true }, function parse(text: string): number {...})` |

Its body may be anything, inside the part of the language a checker reads
or not: I/O, a library, a parser. What stands for it is its contract,
which is **trusted**, never checked: a call from an action's body is a
call by contract (§9), with no check of the contract first. The trust is
also that the function changes neither its arguments nor any state, and
that it returns: a call either fails its precondition or gives a value
its postconditions and the return type's refinement hold of. Every
verdict of a model whose actions call an opaque function names it as
trusted.

An opaque function is called only from an action's body (in Python, or
from a method that body calls that is not `Pure`): a predicate, an
operator or another function stays deterministic and runs what it calls.
A model of an opaque function is an error: there is nothing to check. When
the program runs, an opaque function runs its body like any other.

In Python, two more functions are opaque, both trusted the same way:

- **A contract of a function a checker does not read.** `Opaque(f)`, where
  `f` is a function of a module the front-end does not read, as the
  standard library's or a package's, makes the function the contract of
  `f`: a call to `f` in an action's body, in the function's module or one
  that imports from it, is a call by that contract. The function's own
  body is not read, nor called by a checker; give it `raise
  NotImplementedError`. `Opaque(f)` of a function a checker reads is an
  error: mark that one `Opaque()`, or let its body be read.

  ```python
  def loads(text: str) -> Annotated[int, Opaque(json.loads), Ensures(lambda result: result >= 0)]:
      raise NotImplementedError
  ```

- **A contract whose body a checker cannot read, called from another
  module.** A call from an action's body to a function of another module
  that has `Requires` or `Ensures`, whose body is outside what a checker
  reads (checker.md §4), is a call by its contract, trusted, as if it were
  marked `Opaque()`, with the warning `unread-body` naming why. Where the
  body can be read, it is, as any function's; in the action's own module,
  a body a checker cannot read is still `unsupported`.

## 8. Refinement

A refinement mapping of a class `C` onto a specification `A` gives each of
`A`'s constants and variables as an expression over `C`'s: in Python a
method annotated `-> Refines[A]` that returns `Refines(v=e, ...)`, in
TypeScript a method with `@refines(A)` that returns `{ v: e, ... }`. It
claims

$$C!\text{Spec} \implies \overline{A}!\text{Spec}$$

under the mapping, which is all of:

1. `A`'s `Init`,
2. `[][A!Next]_(A!vars)`, so `C` may take a step `A` stutters on,
3. every `Fairness` of `A`,
4. every `Invariant`, `ActionInvariant` and `Property` of `A`.

## 9. Models

A model is a TLC `.cfg` written in the language: `Model(spec, ...)` in
Python, `new Model(spec, { ... })` in TypeScript.

| Field | Python | TypeScript | Means |
| --- | --- | --- | --- |
| spec | `spec` | `spec` | the specification class or contract function |
| constants | `constants` | `constants` | a value for each constant, by name; a constant's default is used where none is given |
| domains | `domains` | `domains` | a finite collection for each type the check quantifies over |
| actions | `actions` | `actions` | the actions in `Next`, by name; all when absent |
| invariants | `invariants` | `invariants` | the invariants and action invariants checked, by name; all when absent |
| properties | `properties` | `properties` | the properties checked, by name; all when absent |
| state constraint | `state_constraint` | `stateConstraint` | `CONSTRAINT`: the search does not go past a state where it is false |
| action constraint | `action_constraint` | `actionConstraint` | `ACTION_CONSTRAINT`, of a step |
| deadlock | `check_deadlock` | `checkDeadlock` | whether a reachable state with no next state is a failure |
| calls by contract | `by_contract` | `byContract` | the contracts whose calls in action bodies the check takes by their contract, not their body |

### Domains

Domains are keyed by type: in Python by the type itself (`int`, `Proc`, an
alias such as `Positive`, a type variable `T`), in TypeScript by the type's
name as written (`"number"`, `"Proc"`, `"Positive"`, `"T"`). The domain of a
declared type is the first that applies:

1. the entry for the type as written, alias included (`Positive`);
2. for a value-or-none type, the domain of the value's type and none;
3. for booleans and enumerated values, all their values;
4. the entry for the type under its refinements (`int` or `number` for
   `Positive`).

A refinement then narrows the domain. A type with no domain, where the
check needs one, is an error: a checker does not make one up.

### Reachable states and covers

The states a model **reaches** are its initial states the state
constraint holds of and, from each state reached, each successor the step
into which the action constraint allows and the state constraint holds of.
The search does not go past a state the constraints exclude, so neither
counts it.

Each `Cover` of the specification is checked by every model of it: the
model has a reachable state where its predicate holds. An initial state
counts; a state the constraints exclude does not. When the search
completes with no other failure and a `Cover` holds in no state reached,
the verdict is a FAIL of kind `cover`, naming the first such `Cover` the
specification declares, with no trace. A failure the search finds is
reported as it would be with no `Cover`: a `Cover` is decided only once
every reachable state is. A `Cover` is evaluated in every state reached,
and a failure while evaluating it is one in the checked behaviour.

### Calls by contract

A model's `by_contract` (`byContract`) names contracts (§7). For the model,
a call to one of them in an action's body (in Python, or in a method that
body calls that is not `Pure`) does not run the function's body; its
contract stands for it. The same holds of a call to an opaque function
(§7), named or not. For a call `f(a1, ..., ak)`:

1. If a precondition of `f`, or a refinement of one of its parameters, is
   false of the arguments, the step is a FAIL of kind `precondition`,
   naming `f`.
2. Otherwise the call returns each value `r` of the domain of `f`'s return
   type (this model's domains, as for a parameter) that satisfies `f`'s
   postconditions and its return type's refinement: each such `r` is a
   separate successor, as each argument of an action is.
3. If there is no such value, the step is a FAIL of kind `contract`,
   naming `f`: no value of the return type's domain satisfies its
   postconditions, so the domain lacks what the function returns.

Before the search, each contract the model names is checked on its own
(§7), its parameters drawn from this model's domains, in the order the
model names them. The first that fails is the model's verdict, as that
contract's own model would give it (a FAIL of kind `contract`, naming the
function, or the runtime failure or assertion in its body). Only a model
whose named contracts hold is searched. An opaque function's contract is
not checked: it is trusted.

A call anywhere else, in a predicate, an operator, a function's body, runs
the function's body, so a predicate stays deterministic.

### Symmetry

A constant whose value is a symmetry set (`Symmetry(values)` in Python,
`symmetry(a, b, c)` in TypeScript) declares that permuting its model values
maps behaviours to behaviours (TLC's `SYMMETRY Permutations(S)`). The
reduction is unsound for temporal properties, so a model that checks a
property or a refinement does not use it. Under a symmetry, each invariant
and each `Cover` must be symmetric too: permuting the model values does not
change whether it holds.

## 10. Expression primitives

| Primitive | Python | TypeScript | TLA⁺ | Level |
| --- | --- | --- | --- | --- |
| implication | `implies(p, q)` | `implies(p, q)` | `p => q` | any |
| choice | `choose(S, pred)`, `choose(S)` | `choose(S, pred)`, `choose(S)` | `CHOOSE x \in S : pred(x)`, `: TRUE` | 1 |
| next value | `prime(e)` | `prime(e)` | `e'` | 2 |
| unchanged | `unchanged(e, ...)` | `unchanged(e, ...)` | `UNCHANGED <<e, ...>>` | 2 |
| enabled | `enabled(s.a(args))` | `enabled(s.a(args))` | `ENABLED a(args)` | 1 |
| always | `always(p)` | `always(p)` | `[]p` | 3 |
| eventually | `eventually(p)` | `eventually(p)` | `<>p` | 3 |
| leads to | `leads_to(p, q)` | `leadsTo(p, q)` | `p ~> q` | 3 |
| weak fairness | `weak_fairness(s.a(args), on=e)` | `weakFairness(s.a(args))` | `WF_e(a(args))`, `e` being `vars` when omitted | 3 |
| strong fairness | `strong_fairness(s.a(args), on=e)` | `strongFairness(s.a(args))` | `SF_e(a(args))` | 3 |

Inside predicates, quantifiers over finite collections are `\A` and `\E`:
`all(...)` and `any(...)` in Python, `forall(S, p)`, `exists(S, p)`,
`every` and `some` in TypeScript. Comprehensions and their like are set,
sequence and function constructors, and the rest of the language means what
the language means, within the part of it each language's page gives.
