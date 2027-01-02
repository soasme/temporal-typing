# Changelog

## Unreleased

* Add an experimental Blood front-end, in the repository and not released: specifications as doc directives on plain Blood, read with the compiler's own parser (docs/languages/blood.md)

## 1.0.0

* Freeze the API: the Python library and commands, the TypeScript package and commands, the Temporal IR and trace at version 0, the 27 diagnostic codes, and the meaning in docs/semantics.md; a minor release adds, a patch fixes, and the Rust front-end stays experimental and outside it (ROADMAP.md)
* Refuse, in the Python front-end, a list, set or dict held under two names and changed in place, which a checker passed wrongly ([#24](https://github.com/soasme/temporal-typing/issues/24))
* Read TypeScript with the user's typescript, 5.9.3 to 6 as a peer dependency where it was a dependency of 6.0.3, and say so where TypeScript 7 has no compiler API
* Say in semantics.md that a value is held once, and that a body holding one twice and changing it in place is refused
* Give a trace step an optional at, where its action is defined, which Tanny writes and the trace v0 schema refused
* Compare the guide's verdicts in Python and TypeScript on the blocks that declare, not those that replay, test or guard, which Tanny refused whole
* Show each docs example's command and its real output in its language tab, checked in CI ([#23](https://github.com/soasme/temporal-typing/pull/23))
* Say what an aliasing specification must be judged by ([#17](https://github.com/soasme/temporal-typing/pull/17))

## 0.13.1

* Refuse, in the TypeScript front-end, an array, set or map held twice and changed in place, which a checker passed wrongly (in temporal-typing 0.13.0 on npm) ([#16](https://github.com/soasme/temporal-typing/pull/16))
* Rebuild the docs when the TypeScript package's dependencies change ([#14](https://github.com/soasme/temporal-typing/pull/14))
* Build(deps): Bump the cargo group across 1 directory with 3 updates ([#9](https://github.com/soasme/temporal-typing/pull/9))
* Back to typescript ~6.0.3, which main needs; dependabot ignores 7 and later ([#13](https://github.com/soasme/temporal-typing/pull/13))
* Test with Manyan 0.32.2
* Build(deps): Bump the actions group with 4 updates
* Build(deps): Bump the npm group in /typescript with 2 updates
* Dependabot proposes weekly updates of the dependencies and GitHub Actions

## 0.13.0

* Re-measure the front-end benchmark at the 0.13.0 release commit
* Refuse code that runs at import and changes what a module declares: the front-ends read the source as written and could PASS code that runs otherwise
* npx temporal-typing replay --test FILE writes each TypeScript counterexample replayed as a node --test test, as --pytest does in Python
* replay drives the code from an ITF trace of tanny check --itf: from_itf in Python and fromItf in TypeScript make it a verdict, and replay takes each action with its picks and names the first step whose state differs
* replay and the Rust front-end's --playback read a trace's version: one of a version they do not read is NOT CONFIRMED, or skipped, and a trace that names none is version 0
* Give the Temporal IR and the trace JSON Schemas, docs/schemas/ir.v0.json and trace.v0.json, and say in docs/ir.md how each is versioned and which reader reads which version
* Add a page of the constructs each front-end reads and refuses, generated from the tests

## 0.12.1

* temporal-typing's front-end loads on Node 22.0 to 22.14 again, which 0.12.0's replay broke: replay looks module.registerHooks up as it runs, and on a Node without it says it needs 22.15

## 0.12.0

* npx temporal-typing replay runs a TypeScript counterexample from tanny check --json on the code, as python -m temporal_typing replay does for Python

## 0.11.0

* Under the guard, check each loaded module's name for a function Opaque(f) stands for, so math.isqrt is checked on Python 3.15, where it is math.integer's
* Take a call from an action's body to a function of another module by its contract where no checker can read its body, warning unread-body, and give a function of a module no checker reads, as json.loads, a contract with Opaque(json.loads)
* The bounded queue example checks what pop returns and that a freed slot is empty, so a pop that returns nothing or leaves its item behind fails

## 0.10.1

* The bounded queue example covers a full ring buffer, so a push that never counts its item fails, and the agent skill names tanny mutate
* Say in the agent skill how to show a specification reaches what it is about with Cover, when to take a call by its contract or mark a function Opaque, and to label each change to a specification as tightening or weakening
* docs/benchmark.md measured at 0.10.0

## 0.10.0

* Fix the replay test of a runtime failure on Python 3.10 to 3.13, whose ZeroDivisionError says integer division or modulo by zero where 3.14 says division by zero
* Check an opaque function's contract on every call a property test's step makes, so what a checker trusts is tested: a body that breaks its postconditions fails the test, naming the call
* Show the runtime guard in the guide, the README and the agent skill: what with guard(...) checks on each call, and what it does not
* Check a specification's clauses on the real calls of its code with temporal_typing.guard: inside with guard(Spec, contract_fn, module), a call that breaks a clause raises GuardError naming it
* Fail a property test whose action body changes the state and then raises: a raise refuses the call, and the model takes no step, but Python keeps the change
* Read and evaluate a specification's clauses at run time in one private module, which the property tests use
* Point the TLA mutant that makes a raise a failure at where tests/reference.py now runs an action's body, which calls by contract moved
* Give the TypeScript opaque contract in semantics.md a postcondition that takes the function's parameter, as TypeScript needs to infer its arguments
* Mark a function whose body no checker reads with Opaque() in its return type, and opaque: true in a TypeScript contract: its contract, trusted and not checked, stands for each call from an action's body, and the model names it trusted
* Check calls to a contract by the contract with Model(..., by_contract=[f]), and byContract in TypeScript: the contract is checked first, then each call in an action body checks f's precondition and gives each value of the return type's domain its postconditions allow
* Check that a model reaches a state with Cover(p) in @spec, and cover(p) in TypeScript: a model whose search completes with no other failure and reaches no state satisfying it fails with kind cover
* Say in semantics.md, checker.md and ir.md what Cover, calls by contract and opaque functions mean, what a checker must check of them, and how the IR carries them
* Say in the agent skill that a raise in an action's body refuses the call, as semantics.md says, where it said a raise is a FAIL; a runtime error Python raises, or a failed assert, is
* Show property tests in the guide, the README and the agent skill: what temporal_typing.testing checks, what it does not, and its testing extra
* Test a Python specification's own code with temporal_typing.testing: machine(model) runs it as a Hypothesis state machine and checks every step against the clauses
* Say in the roadmap what replaying a counterexample on TypeScript code needs: a module hook compiling the user's .ts, the predicates kept at run time, and an assert of its own error class
* Replay a counterexample on the Python code with python -m temporal_typing replay REPORT: each FAIL's steps from tanny check --json, then its failure, as REPRODUCED, DIVERGED at the step where the code and the checker part, or NOT CONFIRMED with why; --pytest writes each as a test
* Type-check with ty and Pyright, where mypy --strict ran too: make typecheck and the pre-commit hooks no longer run mypy, and it is no longer a dev dependency
* Check make tla's TLA+ models with Manyan, from the dev dependencies, where TLC needed Java and a downloaded jar: 1.5x faster (105 s, was 155 s), and a mutant is found only by an invariant violated
* Pin make tla's TLA+ tools to the 1.7.4 release, where the v1.8.0 prerelease's jar was rebuilt in place and its checksum refused every fresh download
* Fix the Rust front-end's verdict tests racing: each check writes its document to its own folder, where two tests of one first file shared one and one deleted it under the other

## 0.9.0

* Say in why.md what a review of a specified change reads: the clauses, the code they call, a body that is its own transition, and the model
* Teach the agent skill to write a predicate from what an action must do, to plant a bug to show a specification can fail, and to ask before weakening one
* Check a TypeScript specification with tanny check on the .ts file in the docs and the agent skill, as Tanny 0.5.0 runs the front-end itself
* Write the tour's lessons in Markdown, rendered as the docs' pages are, where their prose was HTML and their titles were in modules.json
* Check every lesson of the tour in Python and in TypeScript in CI: the two give the same verdicts, and each solution passes
* Show the tour in Python or in TypeScript, with a switch on every page, and check either in the browser
* Read TypeScript specifications in a browser: the front-end bundled with TypeScript's compiler, on files in memory
* Render the tour's pages from docs/tour/src at build time, where each of its 25 pages was a 114 KB copy of one template, its CSS and its script
* Fix the release workflow's npm publish: give the package as a path, where npm read it as a GitHub repository and v0.8.1 was not published to npm

## 0.8.1

* Fix the release workflow's npm pack: make the folder it packs into, where the v0.8.0 build failed and nothing was published

## 0.8.0

* Fix the front-end fuzzer's growth: a call copied into its own arguments only when it is small, where nested calls grew a file to gigabytes and CI's check job was cancelled
* Publish the TypeScript package to npm from the release tag, with the Python package's version, and pack its compiled front-end, where the package held no code
* Teach the agent skill TypeScript: its declarations beside Python's, its front-end and IR, the rules of JavaScript's meaning, and the hour clock
* Say the checker specification holds for every language: each language's front-end does stage 1 and writes the Temporal IR, which a checker should read
* Build the documentation site from docs/*.md and the README, each example in Python and TypeScript as tabs, where its pages were Python written apart
* Define the semantics for every language: each declaration named by what it is, with its form in Python and in TypeScript
* Introduce Temporal Typing for Python and TypeScript in the README: both installs, the hour clock and the declarations in each
* Give every example of the guide in Python and in TypeScript, with the same verdicts, tested
* Give each language a page of its declarations and meaning: docs/languages/python.md, typescript.md and rust.md
* Test that tanny gives the TypeScript examples their verdicts, where TANNY names it
* Fuzz the TypeScript front-end against node: random specifications, explored as compiled JavaScript and checked through the IR
* Read a TypeScript condition the compiler knows is never evaluated as false
* Do not refuse a TypeScript comparison or arithmetic whose side the compiler knows is never evaluated
* Read a TypeScript branch the compiler knows is dead with its variables as declared
* Write a TypeScript front-end's IR document longer than 64 KiB whole to a pipe
* Add a TypeScript front-end: specifications as decorators and types, written out as Temporal IR
* Define the Temporal IR: the JSON document a front-end of any language gives a checker
* Add dedicated ty typecheck job to GitHub Actions CI
* Tighten type signatures for ty and add pre-commit configuration and hooks
* Publish llms-full.txt and the agent skill on the docs site, with links to Tanny and Manyan
* Add an agent skill for writing and checking specifications with Tanny
* Use Tanny as the product name across docs and tour
* Use Temporal Typing as the product name across docs and tour
* Fix mypy --strict on Python 3.15 for DictComp.value being expr | None
* Add an experimental Rust front-end, in the repository and not released: specifications as attributes, bodies read as rustc's MIR (docs/languages/rust.md)

## 0.7.0

* Add 177 Python conformance models in tests/checker/spec/ mirroring Manyan's tests/spec suite
* Fix file discovery under dot-prefixed parent directories
* Names are resolved by one walk of Python's scopes, not symtable's
* Refused fields keep their role, and Protocol variables without defaults are no longer no-init
* Sets iterated where order is visible and non-computable constants are refused
* Literal[0, False, 1, True] has four distinct values
* Python 3.15's {**m for m in ms} reads cleanly without crashing
* Add A Tour of Temporal Typing (docs/tour/) running tanny in WebAssembly and a mobile-friendly documentation site

## 0.6.0

* docs/benchmark.md measured at 0.6.0
* TLA+ models of the verdict semantics.md gives, checked against tests/reference.py, with planted bugs
* bodies.py::guarded is checked with check_deadlock=False: at n == cap no step is enabled
* A reference checker runs each model's code in CPython, and checks the suite's verdicts against it
* README in the usual open-source shape, its example Lamport's hour clock, which examples/ now holds
* typing_extensions has no_type_check_decorator below Python 3.15 only, as its own __all__ does

## 0.5.0

* docs/benchmark.md measured at 0.5.0
* ROADMAP: 0.5.0 refuses library names used as decorators
* Decorators are found by walking statements only, so checking them costs no time on large files
* A temporal_typing name used as a decorator, other than @spec on a class, is misplaced-clause
* ROADMAP: what 0.5.0 does
* An expression's operators are read by a loop, so a chain of any length reads instead of being refused as too deep
* @dataclass(slots=True) above @spec is misplaced-clause: the class it makes has no clauses at run time
* Two files of one module name are refused as duplicate-module, so a qualified name names one specification
* Names imported from typing_extensions are checked against its __all__, as typing's are
* Spec.path, Contract.path and Model.path are gone: location.path is a definition's one path
* CHANGELOG: 0.4.0 does not repeat 0.3.0's Python 3.15 line

## 0.4.0

* docs/benchmark.md measured at 0.4.0
* A method's state is its first positional parameter, never a keyword-only one
* ROADMAP: what 0.4.0 does, and the two decisions it leaves to the maintainer
* checker.md: a TypeRef is whole, so a checker reads its arguments by its kind
* docs/architecture: the syntax layer, units by file, and why a type is read whole (ADR 0005)
* A member's kind and a field's role are Literal types, so mypy rejects one misspelt
* load() sorts specifications, contracts and models one way, by their location
* Why an imported name cannot be read is said by its binding, Unresolved.message, not in eleven places
* A type with a part that cannot be read is not read, and a TypeRef checks its own arity
* Two files of one module name are read as two modules: each predicate in its own namespace, each model its own unit
* The front-end's layers, its CLI's public-only use and its lack of module state are tested
* Fixtures for the keyword-only parameters a contract binds and a method's arity does not count
* The checker checks every predicate and body through one interface, and _shared.py is gone
* Types and values are two modules, and reading an annotation is the types module's alone
* A public method that sorts, deletes from or changes nested state in place is warned about as unannotated-mutator
* The library's vocabulary has one table, _vocab, checked against temporal_typing's exports; levels are a Level enum
* Diagnostic codes have one source, ir.Code, and a code's severity follows from it; reporting is a module of its own

## 0.3.0

* Python 3.15's unpacking in a comprehension, {**d for d in ds} and [*x for x in xs], is read as Python reads it; CI tests 3.15
* docs/benchmark.md re-measured for 0.3.0
* checker.md: every model gets a verdict, and the front-end reads any input in bounded time
* Tests pin what the front-end gives a checker: frames, inherited clauses, domain lookup, values and refinements
* The front-end's scanner is split by job, with no change in what it reports
* The front-end reads any input in bounded time, and every model is reported, the unreadable ones refused
* docs/checker.md describes 0.3.0 and the front-end, with every diagnostic code; the documents' code is tested
* A conformance suite for checkers, and a model refused only for errors in what it reads
* @spec no longer adds an attribute to the class: clauses_of(cls) gives its clauses, and a Protocol keeps only its own members on Python 3.10 and 3.11
* The front-end rejects what Python would: compile errors, unbound names, and unknown typing or dataclasses names
* A front-end every checker shares: python -m temporal_typing reads the declarations from source and reports what is wrong with them
* One way to say each thing, and declarations no longer part of a class's type
* ROADMAP: every fix goes into 0.3.0
* A checker specification, and the roadmap from the 0.2.0 review

## 0.2.0

* Port the temporal declarations from manyan as temporal_typing

## 0.1.0

* Rename to temporal-typing and publish via GitHub Actions
* Initialize temporal package 0.1.0
