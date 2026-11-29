"""Each PASS and FAIL verdict the suite and the examples state, against Python.

tests/reference.py checks a model by running its code in CPython, as
semantics.md says to read it. A stated verdict it disagrees with is a
mistake in the suite, or in semantics.md; what it does not check it skips.
"""

from __future__ import annotations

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
                if verdict.startswith("ERROR"):
                    continue
                with self.subTest(f"{path.name}::{name}"):
                    try:
                        r = reference.check(path, name)
                    except reference.Skip:
                        continue
                    checked += 1
                    if verdict == "PASS":
                        self.assertEqual((r.verdict, r.kind), ("PASS", None))
                    else:
                        _, kind, action = verdict.split()
                        self.assertEqual(r.verdict, "FAIL")
                        self.assertIn((kind, action), {(k, n) for k, n, _ in r.first})
        self.assertGreater(checked, 15)


if __name__ == "__main__":
    unittest.main()
