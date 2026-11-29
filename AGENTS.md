# AGENTS.md

## Code taste

Before you finish, ask:

- What can I delete until nothing cannot be deleted?
- Would a newcomer read this without help?
- Did I solve the real problem?
- Did I followed YAGNI (You ain't gonna need it)?
- Does it match its neighbours?

Trust your discomfort. If something feels ugly, find out why and fix it. Check what means not ugly:

* **Is simple.** Remove parts until nothing more can go. As few concepts and branches as possible.
* **Solves the right problem.** Check the problem first. A neat answer to the wrong question is waste.
* **Looks easy.** Hard work hides behind a clear result. Keep refining until it 
* **Is timeless.** Prefer designs that will still make sense in ten years over fashion.
* **Uses symmetry.** Make similar things look and behave alike. Break the pattern only for a reason.
* **Fits its parts to the whole.** Follow how the system already works. Do not fight it.
* **Is suggestive.** A good core makes the next feature obvious. Prefer general tools over special cases.
* **Is strong, not fussy.** Skip needless ornament, config, comment and abstration.
* **Is redesigned.** Expect the first draft/implementation to be wrong. Rewrite it when you see better.
* **Can borrow.** Copy good designs, then adopt. Imitation teaches taste.
* **May be odd.** A bold or unusual choice is fine when it is simpler or truer.
* **Keep stable, strong, and speedy.** API stability, rock solid testing and verification, and high performance are features.
* **Polishing.** Good code does not yield once at a time. They come after iterations until no extra can be simplified or trimmed.

These preferences do not authorize sending messages, publishing, or pushing
changes. Routine local implementation, testing, and documentation are authorized
by the task and do not require repeated confirmation.

## Workflow

* Commit as often as you can when you made progress.
* Tests, typing checks, the conformance suite, examples and docs must not
  break, and the benchmark must not regress, before push or release unless
  the user accepts.
* Commit subjects become CHANGELOG.md lines (scripts/bumpversion.py), so
  write each as a line a user would read. The message body comes with a
  brief of test or bench results.
* `make check` runs everything a release needs except the benchmark.
* Before a release, run `make fuzz` and re-measure `docs/benchmark.md` with
  `make bench` at the release commit and commit the report. Stop at any
  regression against the last report and report it instead of releasing.
* `tests/reference.py` checks a model by running it in CPython; each PASS
  and FAIL the suite states must agree with it (`tests/test_reference.py`).
  A verdict it disagrees with is the suite's mistake, or semantics.md's.
* `make tla` (Java needed) checks `tests/tla/Semantics.tla`, the verdict
  semantics.md §5 and §9 give, against the reference's search and the
  reference itself, and that each planted bug is found. A change to how
  the reference or semantics.md reads a verdict changes the model, with a
  mutant in `tests/tla/check.py` that breaks it. Run it before a release.
* The package has no runtime dependencies. Development tools live in the
  `dev` dependency group.
