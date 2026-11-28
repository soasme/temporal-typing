"""A short run of fuzz/mutate.py: the front-end survives mutated specifications."""

from __future__ import annotations

import importlib.util
import random
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("mutate", ROOT / "fuzz" / "mutate.py")
assert spec is not None and spec.loader is not None
mutate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mutate)


class Fuzz(unittest.TestCase):
    def test_mutations(self) -> None:
        rng = random.Random(2026)
        files = mutate.corpus()
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(60):
                original = rng.choice(files)
                work = Path(tmp) / f"r{i}"
                shutil.copytree(original.parent, work, ignore=shutil.ignore_patterns("__pycache__"))
                target = work / original.name
                target.write_text(mutate.mutate(original.read_text(encoding="utf-8"), rng), encoding="utf-8")
                with self.subTest(round=i, file=original.name):
                    mutate.check(target, original, execute=False)


if __name__ == "__main__":
    unittest.main()
