"""Check the TLA+ models of temporal-typing's semantics, and that they find bugs planted.

    python3 tests/tla/check.py [MANYAN]

MANYAN is Manyan's command; without it, the dev environment's manyan package's.

MCSemantics checks Search, the search tests/reference.py runs, against
Meaning, semantics.md's verdict, on every abstract model of its domains.
MCReference, which cases.py writes, checks tests/reference.py itself against
Meaning on random ones. Each must report no error. Then each mutant below
changes one line of Semantics.tla's Search or of tests/reference.py, a bug a
checker could have, and some model must find it.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "reference.py"

# (file, name, old, new): the bug, as the text it puts in place of old
MUTANTS = [
    ("Semantics.tla", "a state the constraint excludes is explored", "t \\notin seen /\\ t \\in m.con}", "t \\notin seen}"),
    (
        "Semantics.tla",
        "a successor the constraint excludes is not checked",
        "{x \\in Succ(m, s) \\ seen : x \\notin m.inv}",
        "{x \\in (Succ(m, s) \\cap m.con) \\ seen : x \\notin m.inv}",
    ),
    (
        "Semantics.tla",
        "an initial state the constraint excludes is not checked",
        'LET E == {<<"invariant", 1>> : s \\in m.init \\ m.inv}',
        'LET E == {<<"invariant", 1>> : s \\in (m.init \\cap m.con) \\ m.inv}',
    ),
    (
        "Semantics.tla",
        "a state whose every step fails is deadlocked",
        "IF m.deadlock /\\ m.out[s] \\subseteq {Raise}",
        "IF m.deadlock /\\ m.out[s] \\subseteq {Raise, Fail}",
    ),
    (
        "Semantics.tla",
        "check_deadlock is ignored",
        "IF m.deadlock /\\ m.out[s] \\subseteq {Raise}",
        "IF m.out[s] \\subseteq {Raise}",
    ),
    ("Semantics.tla", "a raise is a failure", "(IF Fail \\in m.out[s] THEN", "(IF m.out[s] \\cap {Fail, Raise} # {} THEN"),
    ("Semantics.tla", "the initial states are round 0", "Rounds(m, start, start, 1)", "Rounds(m, start, start, 0)"),
    (
        "Semantics.tla",
        "a Cover is decided before the search is complete",
        "     ELSE Rounds(m, start, start, 1)",
        "     ELSE IF start \\cap m.cov = {} THEN Covered(m, start) ELSE Rounds(m, start, start, 1)",
    ),
    (
        "Semantics.tla",
        "a state the constraint excludes covers",
        "IF frontier = {} THEN Covered(m, seen)",
        "IF frontier = {} THEN Covered(m, seen \\cup UNION {Succ(m, s) : s \\in seen})",
    ),
    (
        "reference.py",
        "a state whose every step fails is deadlocked",
        "if not steps and not failed and self.m.check_deadlock:",
        "if not steps and self.m.check_deadlock:",
    ),
    (
        "reference.py",
        "a state the constraint excludes is explored",
        "kept = self.in_model(post) and self.step_in_model(obj, post)",
        "kept = self.step_in_model(obj, post)",
    ),
    (
        "reference.py",
        "a raise is a failure",
        "except Raised:\n                        continue",
        'except Raised:\n                        raise Failed("runtime", "raise")',
    ),
    (
        "reference.py",
        "a state the constraint excludes covers",
        "                    if k in seen:\n                        continue\n",
        "                    if k in seen:\n                        continue\n                    self.cover(post, covered)\n",
    ),
    (
        "reference.py",
        "a Cover is decided before the search is complete",
        '        if not frontier:\n            return Result("ERROR", "vacuous", "")\n',
        '        if not frontier:\n            return Result("ERROR", "vacuous", "")\n        if not covered:\n            return Result("FAIL", "cover", "cov", first={("cover", "cov", 0)})\n',
    ),
    (
        "reference.py",
        "the search goes on past a round with events",
        "            if events:\n                return self.fail(events, seen)\n            frontier = nxt",
        "            frontier = nxt",
    ),
]


def stage(directory: Path, replace: tuple[str, str, str] | None = None) -> None:
    for p in [*HERE.glob("*.tla"), *HERE.glob("*.cfg"), REFERENCE]:
        shutil.copy(p, directory)
    if replace:
        file, old, new = replace
        text = (directory / file).read_text()
        if text.count(old) != 1:
            raise SystemExit(f"mutant of {file}: {old!r} is not there once")
        (directory / file).write_text(text.replace(old, new))
    env = dict(os.environ, PYTHONPATH=str(directory))
    subprocess.run([sys.executable, str(HERE / "cases.py"), str(directory)], check=True, capture_output=True, env=env)


def run(manyan: list[str], directory: Path, model: str) -> tuple[bool, str]:
    done = subprocess.run(
        [*manyan, "-config", f"{model}.cfg", f"{model}.tla"],
        cwd=directory,
        capture_output=True,
        text=True,
    )
    out = done.stdout + done.stderr
    return done.returncode == 0 and "No error has been found" in out, out


# the quick one first: a mutant is found by the first model that fails
MODELS = ["MCReference", "MCSemantics"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manyan", nargs="?")
    args = ap.parse_args()
    if args.manyan:
        manyan = args.manyan.split()
    else:
        from manyan import find_manyan_bin

        manyan = [str(find_manyan_bin())]
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        stage(d)
        for m in MODELS:
            ok, out = run(manyan, d, m)
            print(f"{m}: {'ok' if ok else 'FAILS'}")
            if not ok:
                bad += 1
                print(out[-1500:])
    for file, name, old, new in MUTANTS:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            stage(d, (file, old, new))
            found = None
            for m in MODELS:
                ok, out = run(manyan, d, m)
                if ok:
                    continue
                # found is an invariant violated, not Manyan failing to read or evaluate the mutant
                if re.search(r"Invariant \w+ is violated", out):
                    found = f"found by {m}"
                else:
                    found = f"{m} fails with no invariant violated:\n{out[-1500:]}"
                    bad += 1
                break
            if not found:
                bad += 1
            print(f"mutant {file}: {name}: {found or 'NOT FOUND'}")
    print(f"{len(MUTANTS)} mutants; {bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
