# Changelog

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
