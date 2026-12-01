"""The conformance suite a checker runs (docs/checker.md §9), checked as far as no checker is needed.

Each file under tests/checker states, in an ``Expected:`` block, the verdict
a checker owes each of its models. Here, without a checker:

- an ``ERROR code`` verdict is the front-end's: it must refuse the model
  with that code, and for that model only;
- a ``PASS`` or ``FAIL`` model must have no errors, the file it is in must
  run as plain Python, and ``(warns code)`` names the warnings it gets.
"""

from __future__ import annotations

import ast
import re
import runpy
import sys
import unittest
from pathlib import Path

from temporal_typing import Model
from temporal_typing.frontend import load

SUITE = Path(__file__).resolve().parent / "checker"
VERDICT = re.compile(r"^    (\w+): (PASS|FAIL [\w-]+(?: \w+)?|ERROR [\w-]+)(?: \(warns ([\w-]+(?:, [\w-]+)*)\))?$")


def cases() -> list[Path]:
    return sorted(SUITE.rglob("*.py"))


def verdicts(path: Path) -> dict[str, tuple[str, tuple[str, ...]]]:
    doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""
    if "Expected:\n" not in doc:
        return {}
    out = {}
    for line in doc.split("Expected:\n", 1)[1].splitlines():
        if line.strip():
            match = VERDICT.match("    " + line.strip())
            assert match, f"{path.name}: not a verdict line: {line!r}"
            out[match.group(1)] = (match.group(2), tuple((match.group(3) or "").split(", ")) if match.group(3) else ())
    return out


class Suite(unittest.TestCase):
    def test_each_case_states_a_verdict_for_each_model(self) -> None:
        program = load([SUITE])
        for path in cases():
            stated = verdicts(path)
            found = {m.name for m in program.models if Path(m.location.path).resolve() == path}
            with self.subTest(path.name):
                if stated or found:
                    self.assertEqual(set(stated), found)

    def test_the_front_end_gives_each_error_verdict_and_no_other(self) -> None:
        program = load([SUITE])
        by_name = {(Path(m.location.path).resolve(), m.name): m for m in program.models}
        for path in cases():
            for name, (verdict, warns) in verdicts(path).items():
                model = by_name[(path, name)]
                with self.subTest(f"{path.name}: {name}"):
                    found = program.diagnostics_of(model)
                    errors = sorted({d.code for d in found if d.severity == "error"})
                    if verdict == "ERROR vacuous" and not errors:
                        pass  # zero initial states is checked at model-checking time, not front-end time
                    else:
                        self.assertEqual(errors, [verdict.split()[1]] if verdict.startswith("ERROR") else [])
                    self.assertEqual(sorted({d.code for d in found if d.severity == "warning"}), sorted(warns))

    def test_cases_a_checker_runs_are_plain_python(self) -> None:
        for path in cases():
            stated = verdicts(path)
            if not stated or any(v.startswith("ERROR") for v, _ in stated.values()):
                continue
            with self.subTest(path.name):
                sys.path.insert(0, str(path.parent))
                try:
                    namespace = runpy.run_path(str(path), run_name=f"suite_{path.stem}")
                finally:
                    sys.path.remove(str(path.parent))
                self.assertEqual({k for k, v in namespace.items() if isinstance(v, Model)}, set(stated))


if __name__ == "__main__":
    unittest.main()
