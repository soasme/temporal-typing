"""The documents' code runs, and their transcripts are what the commands print."""

from __future__ import annotations
import __future__

import ast
import contextlib
import io
import os
import re
import shlex
import sys
import tempfile
import types
import unittest
from pathlib import Path

from temporal_typing.__main__ import main
from temporal_typing.frontend import load

ROOT = Path(__file__).resolve().parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "docs" / "guide.md",
    ROOT / "docs" / "semantics.md",
    ROOT / "docs" / "checker.md",
    ROOT / "docs" / "languages" / "python.md",
]
LAZY = __future__.annotations.compiler_flag  # a fragment may name what a later one defines, as code under this future import may
BLOCK = re.compile(r"^```(\w*)\n(.*?)^```", re.S | re.M)


def blocks(path: Path, language: str) -> list[str]:
    """Each fenced block in ``language``, padded so that its line numbers are the document's."""
    text = path.read_text(encoding="utf-8")
    return ["\n" * text.count("\n", 0, m.start(2)) + m.group(2) for m in BLOCK.finditer(text) if m.group(1) == language]


def declares(block: str) -> bool:
    """Whether a block only declares, as a module a checker reads does: one that runs code, as a replay or a guard, uses them."""
    return all(
        isinstance(s, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef, ast.Assign)) for s in ast.parse(block).body
    )


class Docs(unittest.TestCase):
    def test_python_blocks_run_in_order(self) -> None:
        for path in DOCS:
            with self.subTest(path.name):
                module = types.ModuleType(f"doc_{path.stem}")
                sys.modules[module.__name__] = module
                cwd = os.getcwd()
                os.chdir(ROOT)  # the documents name files as paths from the repository's root
                try:
                    for body in blocks(path, "python"):
                        try:
                            exec(compile(body, str(path), "exec", flags=LAZY, dont_inherit=True), module.__dict__)
                        except ImportError as e:
                            if e.name != "hypothesis":  # the testing extra, not installed without the dev dependencies
                                raise
                finally:
                    os.chdir(cwd)
                    del sys.modules[module.__name__]

    def test_every_model_a_document_defines_is_one_a_checker_can_check(self) -> None:
        for path in DOCS:
            source = "\n".join(b.strip("\n") for b in blocks(path, "python") if declares(b))
            if "Model(" not in source:
                continue
            with self.subTest(path.name), tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / f"{path.stem}.py"
                file.write_text("from __future__ import annotations\n" + source, encoding="utf-8")
                program = load([file])
                self.assertTrue(program.models)
                for model in program.models:
                    self.assertEqual(program.errors_of(model), (), model.name)

    def test_transcripts_are_what_the_front_end_prints(self) -> None:
        for path in DOCS:
            for body in blocks(path, ""):
                lines = body.strip("\n").splitlines()
                if not lines or not lines[0].startswith("$ python -m temporal_typing "):
                    continue
                with self.subTest(f"{path.name}: {lines[0]}"):
                    args = shlex.split(lines[0])[4:]
                    out = io.StringIO()
                    cwd = os.getcwd()
                    os.chdir(ROOT)
                    try:
                        with contextlib.redirect_stdout(out):
                            main(args)
                    finally:
                        os.chdir(cwd)
                    self.assertEqual(out.getvalue().splitlines(), lines[1:])


if __name__ == "__main__":
    unittest.main()
