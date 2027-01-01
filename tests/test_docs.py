"""The documents' code runs, and their transcripts are what the commands print."""

from __future__ import annotations
import __future__

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

from temporal_typing.frontend import load

ROOT = Path(__file__).resolve().parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "docs" / "guide.md",
    ROOT / "docs" / "semantics.md",
    ROOT / "docs" / "checker.md",
    ROOT / "docs" / "languages" / "python.md",
    ROOT / "docs" / "languages" / "typescript.md",
    ROOT / "docs" / "languages" / "rust.md",
]
LAZY = __future__.annotations.compiler_flag  # a fragment may name what a later one defines, as code under this future import may
# A transcript's commands run as the reader types them: a script stands in for each tool the reader installs or builds.
SHIMS = {
    "python": 'exec "$PYTHON" "$@"',
    "temporal-typing": 'exec node "$ROOT/typescript/dist/src/cli.js" "$@"',
    "npx": '[ "$1" = temporal-typing ] && shift && exec node "$ROOT/typescript/dist/src/cli.js" "$@"; exit 127',
}
# what a transcript needs of the machine: skipped, and said so, where it is not there
NEEDS = (
    ("node", r"\.ts\b|npx", lambda: shutil.which("node") is not None and (ROOT / "typescript/dist/src/cli.js").is_file()),
    ("tanny", r"\btanny\b", lambda: shutil.which("tanny") is not None),
    ("cargo", r"\bcargo\b", lambda: shutil.which("cargo") is not None),
)
BLOCK = re.compile(r"^```(\w*)\n(.*?)^```", re.S | re.M)


def blocks(path: Path, language: str) -> list[str]:
    """Each fenced block in ``language``, padded so that its line numbers are the document's."""
    text = path.read_text(encoding="utf-8")
    return ["\n" * text.count("\n", 0, m.start(2)) + m.group(2) for m in BLOCK.finditer(text) if m.group(1) == language]


def transcript(lines: list[str]) -> list[tuple[str, list[str]]]:
    """Each command of a transcript, with the lines printed under it."""
    steps: list[tuple[str, list[str]]] = []
    for line in lines:
        if line.startswith("$ "):
            steps.append((line[2:], []))
        else:
            steps[-1][1].append(line)
    return steps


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

    def test_transcripts_are_what_the_commands_print(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin = Path(tmp)
            for name, script in SHIMS.items():
                (bin / name).write_text(f"#!/bin/sh\n{script}\n")
                (bin / name).chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{bin}{os.pathsep}{os.environ['PATH']}",
                "TANNY_TYPESCRIPT": str(bin / "temporal-typing"),
            }
            env["ROOT"], env["PYTHON"] = str(ROOT), sys.executable
            for path in DOCS:
                for body in blocks(path, ""):
                    lines = body.strip("\n").splitlines()
                    if not lines or not lines[0].startswith("$ "):
                        continue
                    with self.subTest(f"{path.name}: {lines[0]}"):
                        before = set(os.listdir(ROOT))  # a command may write a file, as `> report.json` does
                        try:
                            skipped = ""  # a command may use what an earlier one wrote
                            for command, printed in transcript(lines):
                                with self.subTest(command):
                                    skipped = skipped or next(
                                        (
                                            f"{tool} is not installed"
                                            for tool, uses, present in NEEDS
                                            if re.search(uses, command) and not present()
                                        ),
                                        "",
                                    )
                                    if skipped:
                                        self.skipTest(skipped)
                                    run = subprocess.run(
                                        ["sh", "-c", command],
                                        cwd=ROOT,
                                        env=env,
                                        text=True,
                                        stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT,
                                    )
                                    self.assertEqual(run.stdout.splitlines(), printed)
                        finally:
                            for name in set(os.listdir(ROOT)) - before:
                                (ROOT / name).unlink()


if __name__ == "__main__":
    unittest.main()
