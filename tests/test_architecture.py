"""The architecture's rules, as docs/architecture/README.md states them: each is checked here."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from typing import get_args

import temporal_typing
from temporal_typing.frontend import _vocab
from temporal_typing.frontend.ir import WARNINGS, ClauseKind, Code

ROOT = Path(__file__).resolve().parent.parent


class Codes(unittest.TestCase):
    def test_checker_md_lists_every_code_in_order(self) -> None:
        text = (ROOT / "docs" / "checker.md").read_text(encoding="utf-8")
        section = text[text.index("## 9. Diagnostics") : text.index("## 10.")]
        rows = re.findall(r"^\| `([a-z-]+)` \| (.*) \|$", section, re.MULTILINE)
        self.assertEqual([code for code, _ in rows], list(get_args(Code)))
        self.assertEqual({code for code, when in rows if when.startswith("*warning*")}, WARNINGS)


class Vocabulary(unittest.TestCase):
    GROUPS = (
        set(_vocab.ROLES),
        set(_vocab.CLAUSES),
        _vocab.METHOD_CLAUSES,
        _vocab.TYPE_CLAUSES,
        set(_vocab.TEMPORAL_PRIMITIVES),
        _vocab.FAIRNESS_PRIMITIVES,
        _vocab.STEP_PRIMITIVES,
        _vocab.MODELS,
        _vocab.DECLARING,
        _vocab.RUNTIME,
    )

    def test_every_library_name_is_in_exactly_one_group(self) -> None:
        names = [n for group in self.GROUPS for n in group]
        self.assertEqual(sorted(names), sorted(temporal_typing.__all__))

    def test_the_class_clauses_are_the_library_s(self) -> None:
        library = [c.__name__ for c in temporal_typing._ClassClause.__subclasses__()]
        self.assertEqual(list(_vocab.CLAUSES), library)
        self.assertEqual(list(get_args(ClauseKind)), library)

    def test_the_roles_are_the_library_s(self) -> None:
        for name, role in _vocab.ROLES.items():
            self.assertEqual(getattr(temporal_typing, name).__metadata__, (temporal_typing.Role(role),))


if __name__ == "__main__":
    unittest.main()
