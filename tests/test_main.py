"""python -m temporal_typing: what it prints of a model, as text and as JSON, and its exit status."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from temporal_typing.__main__ import main, span

ROOT = Path(__file__).resolve().parent.parent

BROKEN = """from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Model, State, spec


@spec()
@dataclass
class Broken:
    n: State[int] = 0

    def halve(self) -> Annotated[None, Action()]:
        self.n = self.n / 2


broken_model = Model(Broken)
unread_model = Model(Nowhere)
"""


def run(*args: str) -> tuple[int, list[str]]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = main(list(args))
    return status, out.getvalue().splitlines()


class Span(unittest.TestCase):
    def test_consecutive_ints_are_a_range(self) -> None:
        self.assertEqual(span((-1, 0, 1)), "-1..1")
        self.assertEqual(span((1, 2)), "{1, 2}")
        self.assertEqual(span((1, 3, 5)), "{1, 3, 5}")
        self.assertEqual(span((False, True, 2)), "{False, True, 2}")

    def test_more_than_eight_values_are_counted(self) -> None:
        self.assertEqual(span(tuple(range(0, 20, 2))), "{0, 2, 4, 6, 8, 10, 12, 14, ... 2 more}")


class Main(unittest.TestCase):
    def test_a_model_line_says_what_is_checked(self) -> None:
        status, lines = run(str(ROOT / "examples" / "two_phase_commit.py"))
        self.assertEqual(status, 0)
        safety = next(line for line in lines if " safety_model: " in line)
        self.assertIn("TwoPhaseCommit; 6 actions; invariants consistent, commit_requires_all_prepared; symmetry of rms", safety)
        self.assertEqual(lines[-1], "1 file: 1 specification, 0 contracts, 2 models; 0 errors, 0 warnings")

    def test_contracts_and_constraints(self) -> None:
        _, lines = run(str(ROOT / "examples" / "contracts.py"), str(ROOT / "examples" / "bank_account.py"))
        self.assertTrue(any(line.endswith(" sqrt_model: the contract of integer_sqrt; n in 0..49") for line in lines), lines)
        self.assertTrue(any(" small_account_model: " in line and "; bounded by a constraint;" in line for line in lines), lines)

    def test_errors_exit_1_and_an_unread_model_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.py"
            path.write_text(BROKEN, encoding="utf-8")
            status, lines = run(str(path))
            quiet_status, quiet = run("-q", str(path))
        self.assertEqual((status, quiet_status), (1, 1))
        self.assertTrue(any(line.endswith("unread_model: cannot be read") for line in lines), lines)
        self.assertEqual(lines[-1], "1 file: 1 specification, 0 contracts, 2 models; 3 errors, 0 warnings")
        self.assertEqual(quiet, lines[:3])  # the diagnostics, and nothing else

    def test_json(self) -> None:
        status, lines = run("--json", str(ROOT / "examples" / "contracts.py"))
        self.assertEqual(status, 0)
        data = json.loads("\n".join(lines))
        self.assertEqual(data["diagnostics"], [])
        sqrt = next(m for m in data["models"] if m["name"] == "sqrt_model")
        self.assertEqual(sqrt["spec"], "integer_sqrt")
        self.assertEqual(sqrt["domains"]["n"], [repr(n) for n in range(50)])


if __name__ == "__main__":
    unittest.main()
