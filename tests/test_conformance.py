"""Each file under tests/conformance marks the diagnostics the front-end must give it.

A mark is a comment on the line the diagnostic is at: ``# E: code`` for an
error, ``# W: code`` for a warning, several codes to a mark if need be. A
line with no mark must have no diagnostic. A directory is one fixture: its
files are loaded together.
"""

from __future__ import annotations

import io
import re
import tokenize
import unittest
from collections import Counter
from pathlib import Path

from temporal_typing.frontend import load

HERE = Path(__file__).parent / "conformance"
CODES = frozenset(
    {
        "syntax-error",
        "unresolved-import",
        "unknown-name",
        "bad-binding",
        "bad-clause",
        "role-conflict",
        "level-error",
        "misplaced-clause",
        "duplicate-clause",
        "no-init",
        "no-actions",
        "no-transition",
        "missing-type",
        "missing-domain",
        "unbound-constant",
        "vacuous",
        "bad-domain",
        "bad-model",
        "unsupported",
        "bad-write",
        "missing-mapping",
        "bad-arity",
        "unannotated-mutator",
        "symmetry-dropped",
        "unused-domain",
    }
)
MARK = re.compile(r"\b([EW]):((?:\s+[a-z][a-z-]*)+)")


def marks(path: Path) -> Counter[tuple[str, int, str, str]]:
    out: Counter[tuple[str, int, str, str]] = Counter()
    source = path.read_text(encoding="utf-8")
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            for severity, codes in MARK.findall(tok.string):
                for code in codes.split():
                    out[(path.name, tok.start[0], "error" if severity == "E" else "warning", code)] += 1
    return out


def fixtures() -> list[Path]:
    return sorted(p for p in HERE.iterdir() if p.suffix == ".py" or (p.is_dir() and not p.name.startswith(("_", "."))))


class Conformance(unittest.TestCase):
    def test_fixtures(self) -> None:
        for fixture in fixtures():
            with self.subTest(fixture.name):
                files = sorted(fixture.rglob("*.py")) if fixture.is_dir() else [fixture]
                program = load([fixture])
                got: Counter[tuple[str, int, str, str]] = Counter(
                    (Path(d.location.path).name, d.location.line, d.severity, d.code) for d in program.diagnostics
                )
                want: Counter[tuple[str, int, str, str]] = Counter()
                for f in files:
                    want += marks(f)
                detail = "\n".join(map(str, program.diagnostics))
                self.assertEqual(sorted(got - want), [], f"unexpected diagnostics:\n{detail}")
                self.assertEqual(sorted(want - got), [], f"missing diagnostics:\n{detail}")

    def test_every_code_is_exercised(self) -> None:
        seen = {code for f in HERE.rglob("*.py") for (_, _, _, code) in marks(f)}
        self.assertEqual(sorted(CODES - seen), [])
        self.assertEqual(sorted(seen - CODES), [])

    def test_deterministic(self) -> None:
        for fixture in fixtures():
            with self.subTest(fixture.name):
                self.assertEqual(load([fixture]).diagnostics, load([fixture]).diagnostics)


if __name__ == "__main__":
    unittest.main()
