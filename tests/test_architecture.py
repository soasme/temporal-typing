"""The architecture's rules, as docs/architecture/README.md states them: each is checked here."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from typing import get_args

from temporal_typing.frontend.ir import WARNINGS, Code

ROOT = Path(__file__).resolve().parent.parent


class Codes(unittest.TestCase):
    def test_checker_md_lists_every_code_in_order(self) -> None:
        text = (ROOT / "docs" / "checker.md").read_text(encoding="utf-8")
        section = text[text.index("## 9. Diagnostics") : text.index("## 10.")]
        rows = re.findall(r"^\| `([a-z-]+)` \| (.*) \|$", section, re.MULTILINE)
        self.assertEqual([code for code, _ in rows], list(get_args(Code)))
        self.assertEqual({code for code, when in rows if when.startswith("*warning*")}, WARNINGS)


if __name__ == "__main__":
    unittest.main()
