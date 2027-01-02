# Temporal IR

The Temporal IR is how a language front-end hands Temporal Typing
declarations to a checker. A front-end reads a language's source (Python,
TypeScript, Rust), resolves it and refuses what no checker could check; what
is left it writes as one JSON document. A checker reads the document and
never the source language.

```
source  ──front-end──▶  Temporal IR (JSON)  ──checker──▶  PASS / FAIL / ERROR
```

The IR has no syntax of any language. Every operator says what it does, so
the language's meaning is chosen by the front-end, where the language is
known: Python's `//` floors and JavaScript's `Math.trunc(a / b)` truncates,
and the IR has an operator for each. A checker gives each operator the
meaning this document gives it and nothing else.

This is version 0 of the IR and of the trace (§10). Temporal Typing 1.0
freezes both: §11 says how a change is versioned and which reader reads which
version. Their JSON Schemas are
[schemas/ir.v0.json](schemas/ir.v0.json) and
[schemas/trace.v0.json](schemas/trace.v0.json).

## 1. The document

```json
{
  "temporal_ir": 0,
  "language": "typescript",
  "files": ["examples/hour_clock.ts"],
  "specs": [],
  "functions": [],
  "models": [],
  "diagnostics": []
}
```

| Key | Is |
| --- | --- |
| `temporal_ir` | The version, `0` (§11). |
| `language` | `python`, `typescript`, `rust` or `blood`: how a checker prints values (§8). |
| `files` | The source files, in the order `at` refers to them. |
| `specs` | Specifications (§3). |
| `functions` | Contracts, and the functions predicates and bodies call (§3.5). |
| `models` | Models (§4). |
| `diagnostics` | What the front-end found wrong (§5). |

A place in the source, `at`, is `[file, line, column]`: an index into
`files`, then a line and a column counting from 1.

Names are as the source spells them. A qualified name (`qualname`) is unique
in a document: the front-end prefixes a name with its module
(`hour_clock.HourClock`).

## 2. Values and types

### Values

| Value | JSON |
| --- | --- |
| an integer | a number, with no fraction or exponent, of 64 bits |
| a boolean | `true`, `false` |
| a string | a string |
| none (`None`, `undefined`) | `null` |
| a tuple | `{"tuple": [v, ...]}` |
| a sequence | `{"seq": [v, ...]}` |
| a set | `{"set": [v, ...]}`, each value once |
| a map | `{"map": [[k, v], ...]}`, each key once |
| a model value | `{"model": ["Proc", "p1"]}`: its sort and name |
| a variant | `{"variant": ["Some", [v, ...]]}`: its tag and fields |

Values are equal when they are the same kind of value with equal parts. A
set's and a map's order means nothing. A model value is equal only to
itself. A variant is a value of a tagged union: Rust's `enum` and `Option`.

### Types

| Type | JSON |
| --- | --- |
| integers | `{"t": "int"}` |
| booleans, strings, none | `{"t": "bool"}`, `{"t": "str"}`, `{"t": "none"}` |
| sequences of `T` | `{"t": "seq", "of": T}` |
| tuples | `{"t": "tuple", "of": [T, ...]}` |
| sets of `T` | `{"t": "set", "of": T}` |
| maps from `K` to `V` | `{"t": "map", "key": K, "value": V}` |
| any of several types | `{"t": "union", "of": [T, ...]}` |
| those values | `{"t": "literal", "of": [v, ...]}` |
| a sort's model values | `{"t": "sort", "name": "Proc"}` |
| a tagged union | `{"t": "variants", "name": "Option", "cases": [{"tag": "None", "of": []}, {"tag": "Some", "of": [T]}]}` |
| a type variable | `{"t": "var", "name": "T"}` |

Any type may have `"name"`, the type as the source writes it (`i32`,
`list`, `ReadonlySet`), which a checker uses only to print values (§8).

A type says which values a checker gives a name. What a checker checks is in
the expressions: a bounded integer is checked where it is computed (§6.2),
not by its type.

## 3. Specifications

```json
{
  "name": "Account",
  "qualname": "bank.Account",
  "at": [0, 12, 1],
  "constants": [Field],
  "variables": [Field],
  "init": [Pred],
  "clauses": [Clause],
  "operators": [Routine],
  "actions": [Action],
  "refinements": [Refinement]
}
```

A specification's bases are merged into it by the front-end: it holds every
declaration it has, its own and inherited (semantics.md §1).

### 3.1 Fields

```json
{"name": "balance", "type": T, "ghost": false, "wheres": [Where], "at": [0, 14, 5]}
```

A constant or a variable. A variable's `ghost` is true for a `Ghost`. A
constant may have `"default"`, a value: the constant's value where the model
gives none.

A `Where` is a predicate of one value:

```json
{"bind": "x", "expr": E, "at": [0, 3, 30], "description": "positive"}
```

`expr` reads the value as the local `bind`. On a constant it is an
assumption, on a variable an invariant, on a parameter part of the guard,
on a return type an obligation on the result (semantics.md §3).

### 3.2 Predicates and clauses

A predicate is an expression (§6) with its place:

```json
{"expr": E, "at": [0, 20, 9], "description": "a note the source gives"}
```

The front-end binds its names: the state's variables are `var`, its
constants `const`, an action's parameters `param`, its return value
`result`. Nothing in the IR binds by position.

`init` is the initial-state predicate, as a list to conjoin: each `Init`
clause, and `var = default` for each variable that has a default and that
no `Init` clause mentions.

A clause:

```json
{"kind": "invariant", "name": "type_ok", "pred": Pred}
```

`kind` is `assume`, `invariant`, `action_invariant`, `property`,
`fairness` or `cover`, with the meaning of semantics.md §4. A `cover`
clause is a state predicate every model of the specification checks
(semantics.md §9, checker.md §5.6).

### 3.3 Actions

```json
{
  "name": "withdraw",
  "params": [Param],
  "returns": T,
  "return_wheres": [Where],
  "requires": [Pred],
  "pred": Pred,
  "ensures": [Pred],
  "frame": ["balance"],
  "body": [Stmt],
  "at": [0, 30, 5]
}
```

A parameter is `{"name": "amount", "type": T, "wheres": [Where]}`.

`pred` is the `Action` predicate, or `null`. `body` is the statements, or
`null` for an action with none; then `pred` is its transition. `frame` is
the variables the action may change (checker.md §3). Every other variable
is unchanged. The meaning is semantics.md §5's: the guard is `requires` and
the parameters' `wheres`; with a body, the body is the transition and is
checked to conform to `pred`, `ensures`, `return_wheres` and the frame.

### 3.4 Operators

```json
{"name": "available", "params": [Param], "returns": T, "body": [Stmt], "at": [0, 40, 5]}
```

An operator is a `Pure` method: a predicate or body applies it to the state
(`apply`, §6). Its body reads the state and changes nothing.

### 3.5 Functions

```json
{
  "name": "clamp",
  "qualname": "contracts.clamp",
  "params": [Param],
  "returns": T,
  "return_wheres": [Where],
  "requires": [Pred],
  "ensures": [Pred],
  "body": [Stmt],
  "at": [0, 5, 1]
}
```

A function with `requires` or `ensures` is a contract (semantics.md §7).
Any function is a routine a predicate or body may `apply` by its qualified
name; its body reads no state.

An opaque function (semantics.md §7) has `"opaque": true` and `"body":
null`: the front-end has not read its body, and a checker never runs it.
It is a contract, whose clauses are trusted. `opaque` is absent from every
other function. The front-end has checked that only an action's body
applies one.

### 3.6 Refinements

```json
{"name": "as_queue", "target": "queue.Queue", "mapping": [["items", E]], "at": [0, 60, 5]}
```

`target` is the qualified name of the specification refined, and `mapping`
gives an expression over this specification's state for each of the
target's variables and the constants this specification does not share by
name (semantics.md §8).

## 4. Models

```json
{
  "name": "small_account_model",
  "at": [0, 80, 1],
  "spec": "bank.Account",
  "contract": null,
  "constants": [["limit", 3]],
  "domains": [["Account.deposit.amount", [1, 2, 3]]],
  "actions": ["deposit", "withdraw"],
  "invariants": ["non_negative"],
  "properties": [],
  "symmetry": [],
  "state_constraint": Pred,
  "action_constraint": null,
  "check_deadlock": true,
  "by_contract": [
    {"function": "contracts.clamp", "domains": [["value", [0, 1, 2]], ["low", [0]], ["high", [2]], ["return", [0, 1, 2]]]},
    {"function": "io.parse", "domains": [["return", [0, 1, 2]]]}
  ],
  "diagnostics": [0, 3]
}
```

A model checks one specification (`spec`) or one contract (`contract`), by
qualified name; both are `null` when what it names could not be read. The
front-end resolves everything a model leaves out: `constants` binds every
constant, defaults included; `actions`, `invariants` and `properties` are
the names checked, all of them where the source gives none; `domains` gives
the values of each parameter quantified over, by
`Spec.action.parameter` (or `function.parameter` for a contract), before
the parameter's `wheres` narrow them.

`symmetry` names the constants whose model values the check may permute.

Every `cover` clause of the specification is checked; a model does not
select them.

`by_contract` lists the functions whose calls in the model's action bodies
are taken by their contract, not their body (semantics.md §9, checker.md
§5.5), each by its qualified name with the values of its parameters and of
its result (`return`, a name no parameter has), before the `wheres` narrow
them. It holds each function the source's `by_contract` names, in its
order, with every parameter's domain and the result's; then each opaque
function an action the model checks applies in its body, ordered by
qualified name, with the result's domain only. A function here that is not
opaque is checked as a contract, over these domains, before the search;
one that is opaque is trusted, and the verdict names it so. A call to a
function not here runs its body. `by_contract` is absent when it is empty.

`diagnostics` are the indexes of the diagnostics of what the model reads
(checker.md §1). With an error among them, the model's verdict is ERROR and
nothing else in it need be read.

## 5. Diagnostics

```json
{"code": "unsupported", "severity": "error", "at": [0, 7, 9], "message": "try is not supported in a body"}
```

`code` is one of checker.md §9's. An error no model lists is an error
outside every model, such as a file that does not parse: a checker reports it
and exits as checker.md §8 says.

## 6. Expressions

An expression is an object whose `k` says what it is.

| `k` | Fields | Is |
| --- | --- | --- |
| `lit` | `v` | the value `v` |
| `var` | `name`, `primed` | a state variable; after the step when `primed` |
| `const` | `name` | a constant |
| `param` | `name` | a parameter |
| `local` | `name` | a local, a bound name, or a `Where`'s `bind` |
| `result` | | the return value, in `ensures` and `return_wheres` |
| `op` | `op`, `args`, `range`? | an operator of §6.1 |
| `if` | `cond`, `then`, `else` | `then` if `cond` holds, else `else`; only one is evaluated |
| `let` | `name`, `value`, `body` | `body` with the local `name` bound to `value` |
| `fn` | `params`, `body` | a function, only as an operator's argument |
| `apply` | `operator` or `function`, `args` | a spec's operator, applied to the state, or a function, by qualified name |
| `tuple`, `seq`, `set` | `items` | a display |
| `map` | `entries` | a map display, `[[k, v], ...]`; a later key wins |
| `variant` | `tag`, `of` | a variant, its fields `of` |
| `case` | `of`, `arms`, `else`? | the first arm whose `tag` is `of`'s: `{"tag", "binds", "body"}`, its fields bound to the locals `binds`; else `else`; a failure when neither |
| `fail` | `message` | a failure (§6.3) |
| `prime` | `arg` | `arg` after the step |
| `unchanged` | `args` | each of `args` is unchanged by the step |
| `enabled` | `action`, `args` | the action, with those arguments, can take a step |
| `always`, `eventually` | `arg` | `[]arg`, `<>arg` |
| `leads_to` | `args` | `args[0] ~> args[1]` |
| `fair` | `strong`, `action`, `args`, `on`? | `WF_on(action(args))`, `SF_` when `strong`; `on` is every variable when absent |

The levels are semantics.md §2's, and the front-end has checked them.

### 6.1 Operators

Each operator evaluates every argument, left to right, then does what the
table says, except `and`, `or` and `implies`, which evaluate their second
argument only where the first does not decide. `S` is a set, `s` a
sequence, `m` a map, `f` a `fn`.

**Logic and equality**

| Operator | Is |
| --- | --- |
| `not(a)`, `and(a, b)`, `or(a, b)`, `implies(a, b)` | of booleans |
| `eq(a, b)`, `ne(a, b)` | equality of values (§2) |

**Integers**

| Operator | Is |
| --- | --- |
| `int.add`, `int.sub`, `int.mul`, `int.neg`, `int.abs` | arithmetic |
| `int.pow(a, n)` | `a` to the `n`, `n` ≥ 0; `0` to the `0` is 1 |
| `int.div_floor(a, b)`, `int.mod_floor(a, b)` | Python's `//` and `%`: the quotient rounded down, the remainder with `b`'s sign |
| `int.div_trunc(a, b)`, `int.rem_trunc(a, b)` | Rust's and JavaScript's: the quotient rounded towards zero, the remainder with `a`'s sign |
| `int.lt`, `int.le`, `int.gt`, `int.ge` | comparison |
| `int.min(a, b)`, `int.max(a, b)` | the smaller, the larger |
| `int.wrap(a)` | `a` brought into `range` as two's complement wraps it |

Division or remainder by zero fails. An integer operator with `"range":
[lo, hi]` fails when its result is outside `lo..hi`: `i32`'s and
JavaScript's safe integers check that way. A bound beyond 64 bits is no
bound.

**Sequences** (indexes count from 0)

| Operator | Is |
| --- | --- |
| `seq.len(s)` | the length |
| `seq.at(s, i)` | the element at `i`; fails out of range |
| `seq.at_py(s, i)` | Python's `s[i]`: a negative `i` counts from the end |
| `seq.set(s, i, v)` | `s` with `v` at `i`; fails out of range |
| `seq.set_py(s, i, v)` | Python's `s[i] = v` |
| `seq.slice(s, lo, hi)` | the elements from `lo` up to `hi`; fails unless `0 ≤ lo ≤ hi ≤ len` |
| `seq.slice_py(s, lo, hi)` | Python's `s[lo:hi]`, which clamps; `lo`, `hi` may be none |
| `seq.concat(s, t)`, `seq.append(s, v)` | `s` then `t`; `s` then `v` |
| `seq.first(s)`, `seq.last(s)` | fail on an empty sequence |
| `seq.drop_last(s)`, `seq.drop_first(s)` | fail on an empty sequence |
| `seq.contains(s, v)`, `seq.count(s, v)` | |
| `seq.index_of(s, v)` | the first index of `v`, or `-1` |
| `seq.reverse(s)`, `seq.sort(s)` | `sort` orders integers ascending |
| `seq.range(a, b)` | `a, a+1, ..., b-1` |
| `seq.repeat(s, n)` | `s`, `n` times |
| `seq.zip(s, t)`, `seq.enumerate(s)` | sequences of 2-tuples |
| `seq.elems(s)` | the set of its elements |
| `seq.sum(s)`, `seq.min(s)`, `seq.max(s)` | of integers; `min` and `max` fail on an empty sequence |
| `seq.map(s, f)`, `seq.filter(s, f)`, `seq.flat_map(s, f)` | |
| `seq.all(s, f)`, `seq.any(s, f)` | |
| `seq.fold(s, init, f)` | `f(...f(f(init, s[0]), s[1])...)`, `f` of two parameters |

**Sets**

| Operator | Is |
| --- | --- |
| `set.card(S)`, `set.contains(S, v)` | |
| `set.union`, `set.inter`, `set.diff`, `set.symdiff` | |
| `set.subset(S, T)`, `set.psubset(S, T)` | `S ⊆ T`, `S ⊂ T` |
| `set.insert(S, v)`, `set.discard(S, v)` | |
| `set.remove(S, v)` | fails when `v` is not in `S` |
| `set.range(a, b)` | the integers `a..b-1` |
| `set.sorted(S)` | the sequence of its integers, ascending |
| `set.sum(S)`, `set.min(S)`, `set.max(S)` | |
| `set.map(S, f)`, `set.filter(S, f)`, `set.all(S, f)`, `set.any(S, f)` | |
| `set.choose(S, f)` | an element `f` holds of, the same each time (TLA⁺'s `CHOOSE`); fails when there is none |

**Maps**

| Operator | Is |
| --- | --- |
| `map.len(m)`, `map.has(m, k)` | |
| `map.get(m, k)` | the value at `k`; fails when `k` is not a key |
| `map.get_or(m, k, d)` | the value at `k`, else `d` |
| `map.put(m, k, v)` | `m` with `k` mapped to `v` |
| `map.del(m, k)` | `m` without `k`; fails when `k` is not a key |
| `map.remove(m, k)` | `m` without `k`, if it is one |
| `map.keys(m)`, `map.items(m)` | sets: of keys, of 2-tuples |
| `map.values(m)` | the sequence of its values, in an order of no meaning |
| `map.from_set(S, f)` | the map of each `k` in `S` to `f(k)` |

**Tuples and variants**

| Operator | Is |
| --- | --- |
| `tuple.get(t, i)` | the field `i` of a tuple, `i` a literal |
| `variant.is(v, tag)` | whether `v`'s tag is `tag`, a literal string |

### 6.2 Bounded integers

A front-end whose integers are bounded gives each operator that can leave
the bounds a `range`. Rust's `a + b` of `i32` is
`{"k": "op", "op": "int.add", "args": [a, b], "range": [-2147483648, 2147483647]}`,
and fails as Rust's debug build panics. `wrapping_add` is
`int.wrap(int.add(a, b))` with the `range` on `int.wrap`.

### 6.3 Failures

An operator that fails, `fail`, and the statements `fail` and `assert` (§7)
end the behaviour being checked with a FAIL of kind `runtime` (or
`assertion`), naming the action whose step failed. A failure is never an
undefined value and never a step that is not taken.

## 7. Statements

A body is a list of statements, run in order over the state and the locals.
A later statement reads what an earlier one wrote.

| `k` | Fields | Is |
| --- | --- | --- |
| `assign` | `var` or `local`, `value` | the variable, or the local, is now `value` |
| `if` | `cond`, `then`, `else` | |
| `case` | `of`, `arms`, `else`? | as the expression, with statements |
| `while` | `cond`, `body`, `at`? | |
| `for` | `var`, `over`, `body` | `body` once for each element of the sequence `over`, in order, with the local `var` bound to it |
| `break`, `continue` | | of the innermost loop |
| `return` | `value`? | the routine ends, returning `value`, or none |
| `assert` | `cond`, `at` | an obligation: a FAIL of kind `assertion` where `cond` does not hold |
| `refuse` | `at` | the call fails, and the step is not taken: Python's `raise`, JavaScript's `throw` |
| `fail` | `message`, `at` | a failure (§6.3): Rust's `panic!` |

A routine that reaches its end returns none. A loop the checker finds has
not stopped is a failure. Locals need no declaration; a local read before it
is assigned is a failure.

## 8. Printing

A checker prints a counterexample in the source language's terms
(checker.md §8), with each type's `name` where the language has several
types for one IR type:

| IR | `python` | `typescript` | `rust` |
| --- | --- | --- | --- |
| none | `None` | `undefined` | `()` |
| `true` | `True` | `true` | `true` |
| a string | `'a'` | `"a"` | `"a"` |
| a sequence | `(1, 2)`, `[1, 2]` for a `list` | `[1, 2]` | `[1, 2]` |
| a tuple | `(1, 2)` | `[1, 2]` | `(1, 2)` |
| a set | `frozenset({1, 2})` | `Set {1, 2}` | `{1, 2}` |
| a map | `{1: 'a'}` | `Map {1 => "a"}` | `{1: "a"}` |
| a model value | `Proc('p1')` | `"p1"`, as the string it is | `Proc("p1")` |
| a variant | | | `Some(1)`, `None` |

A `blood` document is printed as `rust`'s is, with a Blood integer as a `rust` one.

## 9. What a checker must do

A checker conforms to this version when it reads every document a front-end
of this version writes, gives every expression and statement the meaning
this document gives it, and gives each model the verdict checker.md §8
says. A construct the IR has and a checker cannot check is an ERROR that
names the checker, never a PASS. The conformance cases of each front-end
(`tests/checker` for Python) are written again in each other front-end's
language, with the same verdicts.

## 10. Traces

A trace is a behaviour as IR values: what a checker gives for a FAIL, and
what an implementation logs as it runs. A front-end reads one back to replay
it on the code (`python -m temporal_typing replay`, guide.md); a checker
reads one to check that it is a behaviour of a model (`tanny check
--trace`).

```json
{
  "temporal_trace": 0,
  "steps": [
    {"action": null, "args": {}, "state": {"small": 0, "big": 0}},
    {"action": "fill_big", "args": {}, "state": {"small": 0, "big": 5}}
  ]
}
```

| Key | Is |
| --- | --- |
| `temporal_trace` | The version, `0` (§11). |
| `steps` | Each step: its `action`, `null` for the initial state; its `args`, each argument by its parameter's name; the `state` after it, each variable by its name; and optionally `at`, where the action is defined, as `file:line`. |

A FAIL in `tanny check --json` is a trace, with keys of its own besides
(`file`, `model`, `kind`, ...).

The states an implementation logs are a trace of states alone: ndJSON, a
state a line, or one JSON array of them. A state may give only some of the
variables, and `{}` is any state. A field whose name starts with `#` or
holds `::` is no variable (ITF's `#meta`, Quint's `mbt::actionTaken`), and
the first state names the version in one:

```
{"#temporal_trace": 0, "small": 0, "big": 0}
{"big": 5}
{"small": 3, "big": 2}
```

## 11. Versions

A document names the IR's version in `temporal_ir`, a trace the trace's in
`temporal_trace`: each an integer, 0 now. A reader refuses a version it does
not read, and says so. A trace that names no version is version 0: Tanny
0.12.0 and earlier write none.

Within a version a change only adds: a key, an expression, an operator, a
statement, a type or a diagnostic code. An added key is absent where it is
not used, as `opaque` and `by_contract` are, so a document that uses nothing
added reads as it did. A reader that meets what it does not know refuses it;
it never reads it as something else.

A change that would have a reader of a version read a document otherwise, a
key removed or renamed, a meaning changed, a value written another way, makes
a new version. Its schema is added beside the last one's.

| Version | Written by | Read by |
| --- | --- | --- |
| IR 0 | Temporal Typing 0.8.0 and later: the TypeScript front-end's `--ir`, and the Rust one's, which is not released | Tanny 0.5.0 and later |
| Trace 0 | Tanny 0.5.0 and later: a FAIL's `steps`, of a Python model from 0.7.0 | Temporal Typing 0.10.0 and later: `replay`, and in TypeScript from 0.12.0; Tanny 0.12.0 and later: `--trace` |

Each Tanny release is tested against a Temporal Typing release, the one in
its `tests/temporal-typing`. It reads what that release and every earlier
one writes; what a later release adds, it refuses until a Tanny release
tested against that one.
