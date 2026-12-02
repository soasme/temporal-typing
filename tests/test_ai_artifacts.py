"""The agent skill runs, and llms.txt and llms-full.txt point to it."""

from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path

from temporal_typing.frontend import load

ROOT = Path(__file__).resolve().parent.parent
SKILL_FILES = [
    ROOT / "skills" / "temporal-typing" / "SKILL.md",
    ROOT / "skills" / "temporal-typing" / "references" / "patterns.md",
]
PY_BLOCK = re.compile(r"^```python\n(.*?)^```", re.S | re.M)


def _load_build_docs() -> types.ModuleType:
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec = importlib.util.spec_from_file_location("build_docs", ROOT / "scripts" / "build_docs.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AIArtifacts(unittest.TestCase):
    def test_skill_frontmatter(self) -> None:
        text = SKILL_FILES[0].read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        frontmatter = text.split("---\n", 2)[1]
        self.assertIn("name: temporal-typing", frontmatter)
        self.assertIn("description:", frontmatter)

    def test_skill_python_blocks_run_and_load_without_errors(self) -> None:
        for path in SKILL_FILES:
            blocks = PY_BLOCK.findall(path.read_text(encoding="utf-8"))
            self.assertTrue(blocks, f"expected Python examples in {path}")
            for i, body in enumerate(blocks):
                with self.subTest(f"{path.name}[{i}]"), tempfile.TemporaryDirectory() as tmp:
                    module = types.ModuleType(f"skill_{path.stem}_{i}")
                    sys.modules[module.__name__] = module
                    try:
                        exec(compile(body, str(path), "exec"), module.__dict__)
                    finally:
                        del sys.modules[module.__name__]
                    file = Path(tmp) / f"block_{i}.py"
                    file.write_text("from __future__ import annotations\n" + body, encoding="utf-8")
                    program = load([file])
                    self.assertTrue(program.models, f"no Model in {path.name}[{i}]")
                    for model in program.models:
                        self.assertEqual(program.errors_of(model), (), f"{path.name}[{i}]::{model.name}")

    def test_build_docs_emits_llms_full(self) -> None:
        build_docs = _load_build_docs()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            build_docs.build(out)
            llms = (out / "llms.txt").read_text(encoding="utf-8")
            llms_full = (out / "llms-full.txt").read_text(encoding="utf-8")
            self.assertIn("llms-full.txt", llms)
            self.assertIn("skills/temporal-typing/SKILL.md", llms)
            self.assertIn("# Temporal Typing", llms_full)
            self.assertIn("<!-- source: docs/semantics.md -->", llms_full)
            self.assertIn("<!-- source: skills/temporal-typing/SKILL.md -->", llms_full)
            self.assertTrue((out / "skills" / "temporal-typing" / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
