"""Fuzz the front-end: mutate real specifications, and check it never fails.

Each round takes a file from examples/ and tests/conformance/, applies a few
random syntax-tree mutations, writes the result next to a copy of its
siblings, and loads it. The front-end must not raise, must give the same
diagnostics twice, and must point every diagnostic at a line of a file it
read.

    python fuzz/mutate.py --rounds 2000 --seed 1
"""

from __future__ import annotations

import argparse
import ast
import copy
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from temporal_typing.frontend import Program, load  # noqa: E402

NAMES = [
    "s",
    "self",
    "x",
    "n",
    "result",
    "prime",
    "enabled",
    "Action",
    "State",
    "Constant",
    "Pure",
    "spec",
    "Model",
    "int",
    "None",
    "items",
    "p",
]
CALLS = [
    "prime",
    "unchanged",
    "enabled",
    "always",
    "eventually",
    "leads_to",
    "weak_fairness",
    "len",
    "range",
    "Symmetry",
    "Init",
    "Action",
    "Refines",
]


def corpus() -> list[Path]:
    return sorted(
        [
            *(ROOT / "examples").glob("*.py"),
            *(ROOT / "tests" / "conformance").rglob("*.py"),
            *(ROOT / "tests" / "checker").rglob("*.py"),
        ]
    )


COPIED = 50  # nodes: a call larger than this is not copied into its own arguments


def size(node: ast.AST) -> int:
    return sum(1 for _ in ast.walk(node))


class Mutator(ast.NodeTransformer):
    def __init__(self, rng: random.Random, rate: float) -> None:
        self.rng = rng
        self.rate = rate

    def hit(self) -> bool:
        return self.rng.random() < self.rate

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if self.hit():
            node.id = self.rng.choice(NAMES)
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if self.hit():
            node.value = self.rng.choice([0, -1, 1, 10**9, "", "x", "p1", None, True, 1.5, ..., b"b"])
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        r = self.rng.random()
        if r < self.rate:
            node.args = node.args[:-1] if node.args else [ast.Constant(1)]
        elif r < 2 * self.rate and size(node) <= COPIED:
            # A call copied into itself doubles at every level of nesting it is copied at:
            # unbounded, eight nested calls are 256 times the file, and gigabytes.
            node.args = [*node.args, copy.deepcopy(node)]
        elif r < 3 * self.rate:
            node.func = ast.Name(self.rng.choice(CALLS), ast.Load())
        elif r < 4 * self.rate and node.keywords:
            self.rng.shuffle(node.keywords)
            node.keywords[0].arg = self.rng.choice([None, "x", "init", "domains", "constants", "on"])
        return node

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        self.generic_visit(node)
        if self.hit():
            node.attr = self.rng.choice(["x", "items", "inc", "n", "missing", "__init__", "append"])
        return node

    def visit_Subscript(self, node: ast.Subscript) -> ast.AST:
        self.generic_visit(node)
        if self.hit():
            return ast.Subscript(node, node.slice, ast.Load())
        if self.hit():
            return node.value
        return node

    def visit_Lambda(self, node: ast.Lambda) -> ast.AST:
        self.generic_visit(node)
        if self.hit() and node.args.args:
            node.args.args.pop()
        elif self.hit():
            node.args.args.append(ast.arg(self.rng.choice(["s", "t", "result"])))
        return node

    def generic_visit(self, node: ast.AST) -> ast.AST:
        for name, value in ast.iter_fields(node):
            if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
                out = []
                for stmt in value:
                    r = self.rng.random()
                    if r < self.rate:
                        continue  # drop it
                    new = self.visit(stmt)
                    out.append(new)
                    if r > 1 - self.rate:
                        out.append(copy.deepcopy(self.rng.choice(value)))  # duplicate a sibling
                setattr(node, name, out or [ast.Pass()])
        return super().generic_visit(node)


def mutate(source: str, rng: random.Random) -> str:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    tree = Mutator(rng, rng.choice([0.002, 0.005, 0.01, 0.03, 0.1])).visit(tree)
    ast.fix_missing_locations(tree)
    try:
        text = ast.unparse(tree)
    except Exception:  # an AST unparse cannot write: keep the original
        text = source
    if rng.random() < 0.05:
        text = text[: rng.randrange(len(text) + 1)]  # a truncated file
    return text


RUN = """
import resource, runpy, sys, traceback
for limit in (resource.RLIMIT_AS, resource.RLIMIT_DATA):
    try:
        resource.setrlimit(limit, (1 << 30, resource.getrlimit(limit)[1]))
    except (ValueError, OSError):
        pass
sys.path.insert(0, sys.argv[2])
try:
    runpy.run_path(sys.argv[1], run_name="fuzzed")
except BaseException as e:
    lines = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == sys.argv[1]]
    print(lines[-1] if lines else 0, file=sys.stderr)
    traceback.print_exception(e, limit=0)
    sys.exit(1)
"""


RAN = [0]


def read_lines(program: Program, path: Path) -> set[int]:
    """The lines of ``path`` the front-end reads: its specifications, contracts and models."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    starts = {s.location.line for s in program.specs} | {c.location.line for c in program.contracts}
    starts |= {m.location.line for m in program.models}
    out: set[int] = set()
    for stmt in tree.body:
        first = min([stmt.lineno, *(d.lineno for d in getattr(stmt, "decorator_list", []))])
        if any(first <= line <= (stmt.end_lineno or stmt.lineno) for line in starts):
            out |= set(range(first, (stmt.end_lineno or stmt.lineno) + 1))
    return out


def run(path: Path, program: Program) -> None:
    """A file the front-end accepts must also run, where the front-end reads it: the declarations' own checks agree."""
    RAN[0] += 1
    done = subprocess.run(
        [sys.executable, "-c", RUN, str(path), str(ROOT / "src")],
        cwd=path.parent,
        capture_output=True,
        text=True,
        timeout=20,
    )
    if done.returncode != 0:
        err = done.stderr.strip().splitlines()
        line = int(err[0]) if err and err[0].isdigit() else 0
        last = err[-1] if err else f"exit {done.returncode}"
        if last.startswith("ModuleNotFoundError"):
            return  # a module the front-end cannot read may well be installed where the code runs
        if line and line not in read_lines(program, path):
            return  # it fails in code no model reads
        raise AssertionError(f"accepted with no errors, but running it fails: {last}")


DEADLINE = 20  # seconds: a load that takes longer is a hang


class Hang(Exception):
    pass


def check(path: Path, original: Path, execute: bool) -> None:
    def hang(signum: int, frame: object) -> None:
        raise Hang(f"loading took more than {DEADLINE}s")

    previous = signal.signal(signal.SIGALRM, hang)
    signal.alarm(DEADLINE)
    try:
        _check(path, original, execute)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _check(path: Path, original: Path, execute: bool) -> None:
    first = load([path.parent])
    second = load([path.parent])
    assert first.diagnostics == second.diagnostics, "diagnostics differ between two loads"
    assert [m.name for m in first.models] == [m.name for m in second.models]
    for d in first.diagnostics:
        lines = Path(d.location.path).read_text(encoding="utf-8").count("\n") + 1
        assert 1 <= d.location.line <= lines, f"{d} points past the end of the file"
        assert d.location.column >= 1, f"{d} has column {d.location.column}"
        assert d.message, f"{d} has no message"
    for m in first.models:
        assert m.location.path, m
        assert m.spec is not None or first.errors_of(m), f"{m.name} cannot be read, yet has no error"
    if execute and not first.errors and path.read_text(encoding="utf-8") != original.read_text(encoding="utf-8"):
        run(path, first)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=500)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--execute", action="store_true", help="also run each file accepted with no errors")
    parser.add_argument("--keep", type=Path, help="where to copy a failing input")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    files = corpus()
    started = time.perf_counter()
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(args.rounds):
            original = rng.choice(files)
            work = Path(tmp) / f"r{i}"
            shutil.copytree(original.parent, work, ignore=shutil.ignore_patterns("__pycache__"))
            target = work / original.name
            target.write_text(mutate(original.read_text(encoding="utf-8"), rng), encoding="utf-8")
            try:
                check(target, original, args.execute)
            except Exception:
                failures += 1
                print(f"round {i} ({original.relative_to(ROOT)}) failed:")
                traceback.print_exc()
                if args.keep:
                    args.keep.mkdir(parents=True, exist_ok=True)
                    shutil.copy(target, args.keep / f"r{i}_{original.name}")
                if failures >= 5:
                    break
            finally:
                shutil.rmtree(work, ignore_errors=True)
    elapsed = time.perf_counter() - started
    ran = f", {RAN[0]} run" if args.execute else ""
    print(f"{i + 1} rounds{ran}, seed {args.seed}, {failures} failure{'s' * (failures != 1)}, {elapsed:.1f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
