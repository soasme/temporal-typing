"""A value held twice: the front-end refuses every body whose result Python and a copying checker would give differently.

Each generated specification has two actions. Python runs them as written; a
checker holds each value once, so here every store, put, loop and call copies,
which is what ``copy.deepcopy`` at those places makes of the same source. Where
the two end in different states, the front-end must have refused the source.
"""

from __future__ import annotations

import ast
import copy
import itertools
import random
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any

from temporal_typing.frontend import load

HEAD = """from dataclasses import dataclass, field
from typing import Annotated

from temporal_typing import Action, State, spec


@spec()
@dataclass
class S:
    xs: State[list[int]] = field(default_factory=lambda: [0])
    ys: State[list[int]] = field(default_factory=lambda: [1])
    rows: State[list[list[int]]] = field(default_factory=lambda: [[2]])
    seen: State[set[int]] = field(default_factory=set)
    table: State[dict[int, list[int]]] = field(default_factory=lambda: {0: [3]})
    n: State[int] = 0
{methods}
    def view(self) -> list[int]:
        return self.xs
"""

STATEMENTS = [
    "self.ys = self.xs",
    "self.xs = self.ys",
    "self.ys = list(self.xs)",
    "self.ys = self.xs + [5]",
    "self.ys = self.xs if self.n == 0 else self.ys",
    "self.xs.append(6)",
    "self.ys.append(7)",
    "self.ys.extend(self.xs)",
    "self.xs[0] = 8",
    "self.rows.append(self.xs)",
    "self.rows = [self.ys]",
    "self.rows[0].append(9)",
    "self.ys = self.rows[0]",
    "self.ys = self.rows[0][:]",
    "self.table[0] = self.xs",
    "self.table[1] = list(self.ys)",
    "self.table[0].append(10)",
    "self.ys = self.table[0]",
    "self.ys = self.table.get(0, [])",
    "self.ys = self.view()",
    "self.seen.add(self.xs[0])",
    "self.n = len(self.xs)",
    "self.rows.extend([self.xs])",
    "self.table.update({1: self.xs})",
    "self.rows = self.rows + [self.xs]",
    "self.table = self.table | {1: self.xs}",
    "self.rows = [self.xs] * 2",
    "self.ys = [r for r in self.rows][0]",
    "mine = [*self.rows]",
    "self.rows = [*self.rows, self.xs]",
    "self.table = {**self.table, 1: self.xs}",
    "self.xs.extend(self.ys)",
    "self.ys = self.xs + self.ys",
    "self.n = self.n + 1",
    "self.ys = [self.n + 1]",
    "mine = self.xs",
    "mine = self.ys",
    "mine = [self.xs]",
    "mine = []",
    "mine.append(11)",
    "mine[0].append(12)",
    "self.ys = mine",
    "self.rows = mine",
    "self.rows.append(mine)",
    "self.xs = param",
    "self.ys = param",
    "param.append(13)",
    "for x in self.xs:\n    if len(self.xs) < 4:\n        self.xs.append(x)",
    "for x in self.rows:\n    x.append(14)",
    "for k in self.table:\n    self.table[k] = [k]",
    "for i in range(2):\n    mine = []\n    self.xs = mine",
    "for i in range(2):\n    mine.append(i)\n    self.ys = mine",
]


class Copies(ast.NodeTransformer):
    """The same body, as a checker that holds each value once runs it."""

    @staticmethod
    def copy_of(node: ast.expr) -> ast.expr:
        return ast.Call(ast.Attribute(ast.Name("copy", ast.Load()), "deepcopy", ast.Load()), [node], [])

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        self.generic_visit(node)
        node.value = self.copy_of(node.value)
        return node

    def visit_For(self, node: ast.For) -> ast.AST:
        self.generic_visit(node)
        node.iter = self.copy_of(node.iter)
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.func, ast.Attribute):
            if node.func.attr in ("append", "add", "insert", "setdefault", "extend", "update"):
                node.args = [self.copy_of(a) for a in node.args]
            elif isinstance(node.func.value, ast.Name) and node.func.value.id == "self":
                return self.copy_of(node)
        return node


def action(name: str, statements: list[str]) -> str:
    body = textwrap.indent("\n".join(statements), "        ")
    return f"    def {name}(self, param: list[int]) -> Annotated[None, Action()]:\n        mine = [0]\n{body}\n"


def program(rng: random.Random) -> tuple[str, list[list[str]]]:
    pools = [rng.sample(STATEMENTS, rng.randint(1, 3)) for _ in range(2)]
    methods = "\n".join(action(name, pool) for name, pool in zip("ab", pools, strict=True))
    return HEAD.replace("{methods}", methods), pools


def run(source: str, copying: bool, order: tuple[str, ...]) -> Any:
    tree = ast.parse(source)
    if copying:
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
            for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in "ab"):
                fn.body = [Copies().visit(stmt) for stmt in fn.body]
    namespace: dict[str, Any] = {"copy": copy}
    exec(compile(ast.fix_missing_locations(tree), "<sharing>", "exec"), namespace)  # noqa: S102
    state = namespace["S"]()
    for name in order:
        getattr(state, name)([20])
    return copy.deepcopy(vars(state))


def differs(source: str) -> bool:
    for order in itertools.chain.from_iterable(itertools.product("ab", repeat=n) for n in (1, 2, 3)):
        try:
            mine = run(source, False, order)
        except Exception:
            mine = "raises"
        try:
            copied = run(source, True, order)
        except Exception:
            copied = "raises"
        if mine != copied:
            return True
    return False


class Sharing(unittest.TestCase):
    def test_no_body_python_and_a_copying_checker_run_differently_is_read(self) -> None:
        rng = random.Random(2027)
        wrong, differing, refused = [], 0, 0
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(400):
                source, pools = program(rng)
                path = Path(tmp) / f"case{i}.py"
                path.write_text(source, encoding="utf-8")
                errors = load([path]).errors
                if differs(source):
                    differing += 1
                    if not errors:
                        wrong.append(pools)
                elif errors:
                    refused += 1
        self.assertEqual(wrong, [])
        self.assertGreater(differing, 40)  # the sweep finds sharing...
        self.assertGreater(refused, 0)  # ...and the front-end refuses a little more than it


if __name__ == "__main__":
    unittest.main()
