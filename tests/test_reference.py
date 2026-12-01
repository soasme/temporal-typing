"""Each PASS and FAIL verdict the suite and the examples state, against Python.

tests/reference.py checks a model by running its code in CPython, as
semantics.md says to read it. A stated verdict it disagrees with is a
mistake in the suite, or in semantics.md; what it does not check it skips.
"""

from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path

import reference
from test_checker_suite import verdicts

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted([*(ROOT / "tests/checker").rglob("*.py"), *(ROOT / "examples").glob("*.py")])


class Reference(unittest.TestCase):
    def test_python_gives_each_pass_and_fail_verdict_stated(self) -> None:
        checked = 0
        for path in FILES:
            for name, (verdict, _) in verdicts(path).items():
                if verdict.startswith("ERROR") and verdict != "ERROR vacuous":
                    continue
                with self.subTest(f"{path.name}::{name}"):
                    try:
                        r = reference.check(path, name)
                    except reference.Skip:
                        continue
                    checked += 1
                    if verdict == "PASS":
                        self.assertEqual((r.verdict, r.kind), ("PASS", None))
                    elif verdict == "ERROR vacuous":
                        self.assertEqual((r.verdict, r.kind), ("ERROR", "vacuous"))
                    else:
                        parts = verdict.split()
                        kind = parts[1]
                        action = parts[2] if len(parts) > 2 else ""
                        self.assertEqual(r.verdict, "FAIL")
                        self.assertIn((kind, action), {(k, n) for k, n, _ in r.first})
        self.assertGreater(checked, 15)


CONSTRAINTS = """
from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Model, State, prime, spec


@spec()
@dataclass
class Flip:
    n: State[int] = 0

    def flip(self) -> Annotated[None, Action()]:
        self.n = (self.n + 1) % 2


raising_state = Model(Flip, check_deadlock=False, state_constraint=lambda s: (0,).index(s.n) == 0)
raising_action = Model(Flip, check_deadlock=False, action_constraint=lambda s: (5,).index(prime(s.n)) == 0)
into_seen = Model(Flip, check_deadlock=False, action_constraint=lambda s: (1,).index(s.n + 1) >= 0 and prime(s.n) != 7)
"""


class Constraints(unittest.TestCase):
    """As TLC 1.8.0 does: a constraint is evaluated on every step, into a seen state too, and one that fails is a runtime error."""

    def check(self, name: str) -> reference.Result:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "constraints.py"
            path.write_text(textwrap.dedent(CONSTRAINTS), encoding="utf-8")
            return reference.check(path, name)

    def test_a_constraint_that_fails_is_a_runtime_error(self) -> None:
        self.assertEqual(self.check("raising_state").first, {("runtime", "", 2)})
        self.assertEqual(self.check("raising_action").first, {("runtime", "", 2)})

    def test_a_constraint_is_evaluated_on_a_step_into_a_seen_state(self) -> None:
        r = self.check("into_seen")  # 0 -> 1 -> 0: the constraint fails on the step back
        self.assertEqual((r.verdict, r.kind, r.first), ("FAIL", "runtime", {("runtime", "", 3)}))


if __name__ == "__main__":
    unittest.main()
