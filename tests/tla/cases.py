"""Write MCReference.tla: tests/reference.py's verdicts on abstract models.

    python3 tests/tla/cases.py DIR [--runs N] [--seed S]

Each case is a model of Semantics.tla, drawn at random, written as a
specification: a state n, an action step(k) whose body raises, fails an
assert or moves to the successor the model gives n and k, and a Cover of
the states cov. The reference
checks it by running it, and MCReference.tla holds that Meaning gives the
reference's verdict.
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from typing import TypedDict

sys.path.append(str(Path(__file__).resolve().parent.parent))  # after PYTHONPATH: a mutant
import reference  # noqa: E402

S = (0, 1, 2)
RAISE, FAIL = -1, -2

SOURCE = """
from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Cover, Init, Invariant, Model, State, spec

OUT = {out}


@spec(start=Init(lambda s: s.n in {init}), inv=Invariant(lambda s: s.n in {inv}), cov=Cover(lambda s: s.n in {cov}))
@dataclass
class Abstract:
    n: State[int] = 0

    def step(self, k: int) -> Annotated[None, Action()]:
        o = OUT[self.n][k]
        if o == {RAISE}:
            raise ValueError("disabled")
        assert o != {FAIL}
        self.n = o


model = Model(Abstract, domains={{int: range(2)}}, state_constraint=lambda s: s.n in {con}, check_deadlock={deadlock})
"""


def tla(v: object) -> str:
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, str)):
        return f'"{v}"' if isinstance(v, str) else str(v)
    if isinstance(v, frozenset):
        return "{" + ", ".join(map(tla, sorted(v, key=str))) + "}"
    if isinstance(v, tuple):
        return "<<" + ", ".join(map(tla, v)) + ">>"
    raise TypeError(v)


class Case(TypedDict):
    init: tuple[int, ...]
    out: tuple[tuple[int, int], ...]
    inv: tuple[int, ...]
    con: tuple[int, ...]
    cov: tuple[int, ...]
    deadlock: bool


def draw(rng: random.Random) -> Case:
    outcomes = [*S, RAISE, FAIL]
    return {
        "init": tuple(sorted(rng.sample(S, rng.randint(1, 2)))),
        # each state's two steps, k = 0 and 1
        "out": tuple((rng.choice(outcomes), rng.choice(outcomes)) for _ in S),
        "inv": tuple(sorted(rng.sample(S, rng.randint(1, 3)))),
        "con": tuple(sorted(rng.sample(S, rng.randint(1, 3)))),
        "cov": tuple(sorted(rng.sample(S, rng.randint(1, 3)))),
        "deadlock": rng.random() < 0.5,
    }


def verdict(r: reference.Result) -> str:
    if r.verdict == "PASS":
        return f'<<"PASS", {r.distinct}>>'
    if (r.verdict, r.kind) == ("ERROR", "vacuous"):
        return '<<"vacuous">>'
    if r.verdict == "FAIL":
        kinds = {"assertion": "fail", "runtime": "fail"}
        return tla(("FAIL", frozenset((kinds.get(k, k), n) for k, _, n in r.first)))
    raise SystemExit(f"the reference says {r.verdict} {r.kind}")


def record(m: Case) -> str:
    sets = ", ".join(tla(frozenset(o)) for o in m["out"])
    fields = [
        f"{k} |-> {tla(frozenset(v))}" for k, v in (("init", m["init"]), ("inv", m["inv"]), ("con", m["con"]), ("cov", m["cov"]))
    ]
    return f"[S |-> 0..2, out |-> [s \\in 0..2 |-> <<{sets}>>[s + 1]], {', '.join(fields)}, deadlock |-> {tla(m['deadlock'])}]"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", type=Path)
    ap.add_argument("--runs", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    rng = random.Random(args.seed)
    rows = []
    for i in range(args.runs):
        m = draw(rng)
        path = args.dir / f"case_{i}.py"
        path.write_text(SOURCE.format(RAISE=RAISE, FAIL=FAIL, **m))
        rows.append(f"<<{record(m)}, {verdict(reference.check(path, 'model'))}, {i}>>")
    (args.dir / "MCReference.tla").write_text(
        "---------------------------- MODULE MCReference ----------------------------\n"
        "(* Written by tests/tla/cases.py: tests/reference.py's verdict on each\n"
        "   model, case_<i>.py, a state each. *)\n"
        "EXTENDS Semantics\n\n"
        "VARIABLE case\n\n"
        "Cases == {\n  " + ",\n  ".join(rows) + "}\n\n"
        "Init == case \\in Cases\n"
        "Next == UNCHANGED case\n\n"
        "Pythonic == Meaning(case[1]) = case[2]\n"
        "==============================================================================\n"
    )
    (args.dir / "MCReference.cfg").write_text("INIT Init\nNEXT Next\nINVARIANT Pythonic\nCHECK_DEADLOCK FALSE\n")
    print(f"{len(rows)} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
