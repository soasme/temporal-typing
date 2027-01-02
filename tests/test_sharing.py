"""A value held twice: the front-end refuses every body whose result Python and a copying checker would give differently.

Each generated specification has two actions. Python runs them as written; a
checker holds each value once, so here every store, put, loop and call copies,
which is what ``copy.deepcopy`` at those places makes of the same source. Where
the two end in different states, the front-end must have refused the source.
"""

from __future__ import annotations

import ast
import builtins
import copy
import dataclasses
import functools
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
    cube: State[list[list[list[int]]]] = field(default_factory=lambda: [[[4]]])
{methods}
    def view(self) -> list[int]:
        return self.xs

    def pick(self, v: list[int]) -> list[int]:
        return v

    def wrap(self, v: list[int]) -> list[list[int]]:
        return [v]

    def put(self, v: list[int]) -> Annotated[None, Action()]:
        self.ys = v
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
    "self.xs = list(param)",
    "self.xs = param.copy()",
    "self.rows.append(list(param))",
    "self.xs = param[:]",
    "self.rows = list(self.rows)",
    "self.rows.append(list(self.rows))",
    "self.rows.append(self.rows[:])",
    "self.rows = [list(r) for r in self.rows]",
    "self.rows = [r for r in self.rows]",
    "self.table = dict(self.table)",
    "self.ys = list(self.rows)[0]",
    "self.rows[0] += [9]",
    "mine = list(self.rows)\nmine[0] += [9]",
    "mine = []\nmine.extend(self.rows)\nmine[0].append(9)",
    "mine = {}\nmine[0] = self.rows[0]\nmine[0].append(9)",
    "self.ys = self.pick(list(self.rows)[0])",
    "mine = list(self.rows)",
    "mine = list(self.rows)\nself.rows.append([1])",
    "mine = list(self.rows)\nself.ys = mine[0]",
    "mine = list(self.rows)\nself.rows = mine",
    "mine = [[0]]\nself.rows = list(mine)\nmine.append([1])",
    "mine = [[0]]\nself.rows = list(mine)\nmine[0].append(1)",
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
    # the review's cases
    # a value put into a container
    "self.rows.extend(self.rows)",
    "self.rows.extend(self.rows[:])",
    "self.rows.extend(reversed(self.rows))",
    "self.rows.extend([mine])",
    "self.rows.extend(param)",
    "self.rows.insert(0, self.xs)",
    "self.rows.append(self.rows[0])",
    "self.rows.insert(0, self.rows[0])",
    "self.rows[0] = self.rows[0]",
    "self.rows[0] = self.xs",
    "self.rows[0] = mine",
    "self.rows[:] = [self.xs]",
    "self.rows[:] = self.rows + self.rows",
    "self.rows[0:1] = [self.xs, self.xs]",
    "self.rows[::2] = [self.xs]",
    "self.rows += [self.xs]",
    "self.rows += self.rows",
    "self.rows *= 2",
    "self.rows = self.rows * 2",
    "self.rows = 2 * self.rows",
    "self.rows = [[0]] * 2",
    "self.rows = [mine] * 2",
    "self.rows = [mine, mine]",
    "self.rows = [self.xs, self.xs]",
    "self.rows = [[0] for _ in range(2)]",
    "self.rows = [mine for _ in range(2)]",
    "self.rows = [self.xs for _ in range(2)]",
    "self.rows = [list(r) for r in self.rows]",
    "self.rows = [r for r in self.rows]",
    "self.rows = list(self.rows)",
    "self.rows = tuple(self.rows)",
    "self.rows = list(self.rows) + [mine]",
    "self.rows = list(self.rows) + list(self.rows)",
    "self.rows = [*self.rows, *self.rows]",
    "self.rows = sorted(self.rows)",
    "self.rows = list(reversed(self.rows))",
    "self.rows = list(zip(self.rows, self.rows))",
    "self.rows = [self.xs, self.ys][:1]",
    "self.rows = [self.xs][0:1]",
    "self.rows = list([self.xs])",
    "self.rows = sorted([self.xs, self.ys])",
    "self.rows = list(enumerate(self.rows))",
    "self.rows = [self.xs if self.n == 0 else self.ys]",
    "self.rows = [self.xs or self.ys]",
    "self.rows = [mine if mine else self.ys]",
    "self.rows = self.rows + self.rows",
    "self.rows = self.rows[:] + self.rows[:]",
    "self.rows = [self.rows[0], self.rows[0]]",
    "self.rows = [self.table[0]]",
    "self.rows = [min(self.rows)]",
    "self.rows = [max(self.rows)]",
    "self.rows = [self.rows[0]][:]",
    "self.ys = min(self.rows)",
    "self.ys = max(self.rows)",
    "self.ys = self.rows[-1]",
    "self.ys = sorted(self.rows)[0]",
    "self.ys = list(reversed(self.rows))[0]",
    "self.ys = list(self.rows)[0]",
    "self.ys = (self.rows + [])[0]",
    "self.ys = ([*self.rows])[0]",
    "self.ys = list(enumerate(self.rows))[0][1]",
    "self.ys = list(zip(self.rows, self.rows))[0][0]",
    "self.ys = self.rows.copy()[0]",
    "self.ys = self.table.copy()[0]",
    "self.ys = dict(self.table)[0]",
    "self.ys = (self.table | {})[0]",
    "self.ys = {**self.table}[0]",
    "self.ys = {**self.table, 1: mine}[1]",
    "self.ys = {0: self.xs}[0]",
    "self.ys = {k: v for k, v in self.table.items()}[0]",
    "self.ys = {k: v for k, v in self.table.items()}.get(0, [])",
    "self.ys = list(self.table.values())[0]",
    "self.ys = self.table.pop(0)",
    "self.ys = self.rows.pop()",
    "self.ys = self.table.setdefault(1, [])",
    "self.ys = self.table.setdefault(1, self.xs)",
    "self.table.setdefault(1, self.xs)",
    "self.table.setdefault(1, mine)",
    "self.table.setdefault(1, [])",
    "self.table.update({1: mine})",
    "self.table.update(self.table)",
    "self.table.update({1: self.table[0]})",
    "self.table.update(dict(self.table))",
    "self.table.update({5: list(self.xs)})",
    "self.table.update(((1, self.xs),))",
    "self.table.update([(1, self.xs)])",
    "self.table.update(x=self.xs)",
    "self.table |= {1: self.xs}",
    "self.table |= self.table",
    "self.table[1] = self.table[0]",
    "self.table = {**self.table, **self.table}",
    "self.table = {k: self.xs for k in range(2)}",
    "self.table = {k: mine for k in range(2)}",
    "self.table = {k: [k] for k in range(2)}",
    "self.table = {k: v for k, v in self.table.items()}",
    "self.table = {k: list(v) for k, v in self.table.items()}",
    "self.table = dict(self.table)",
    "self.table = dict(self.table) | {1: self.xs}",
    "self.table = dict(zip([1, 2], [self.xs, self.ys]))",
    "self.table = dict(zip([1, 2], [self.xs, self.xs]))",
    "self.table = dict([(1, self.xs)])",
    "self.table = self.table.copy()",
    "self.table = {1: self.xs}",
    "self.table = {1: self.ys, 2: self.ys}",
    "self.table = dict(self.table.items())",
    "self.table = dict(reversed(list(self.table.items())))",
    "self.table = {v[0]: v for v in self.rows}",
    "self.table = {v[0]: v for v in [self.xs, self.ys]}",
    "self.table = {r[0]: r for r in self.rows}",
    "for r in self.rows:\n    self.ys = r",
    "for r in self.rows:\n    self.table[r[0]] = r",
    "for r in self.rows:\n    mine = r",
    "for a, b in self.table.items():\n    self.ys = b",
    "for k, v in self.table.items():\n    self.rows.append(v)",
    "for v in self.table.values():\n    self.ys = v",
    "for v in list(self.rows):\n    self.rows.append(v)",
    "for v in self.rows[:]:\n    self.rows.append(v)",
    "for i, r in enumerate(self.rows):\n    self.ys = r",
    "for r in self.rows:\n    r.append(1)",
    "for r in self.rows:\n    self.xs = r",
    "for a, b in zip(self.rows, self.rows):\n    self.xs = b",
    "a, b = self.rows[0], self.xs",
    "a, b = self.rows",
    "a, *b = self.rows",
    "*a, b = self.rows",
    "a, b = self.xs, self.xs",
    "a = b = self.xs",
    "a = self.rows",
    "a, b = self.rows\nself.ys = a",
    "a, *b = self.rows\nself.rows = b",
    "a, *b = self.rows\nself.rows = b\nself.ys = a",
    "a, b = mine, mine",
    "a = b = mine",
    "a = b = [[0]]",
    "a = b = self.rows",
    "a, b = param, param",
    "mine += [self.xs]",
    "mine += self.rows",
    "mine += mine",
    "mine *= 2",
    "mine = mine * 2",
    "mine = [mine] * 2",
    "mine = [mine, mine]",
    "mine = [[0]] * 2",
    "mine = [[0]] * 2\nmine[0].append(15)",
    "mine = [[0], [0]]\nmine[0].append(15)",
    "mine = [[0]]\nmine = mine + mine\nmine[0].append(15)",
    "mine = [self.xs] + [self.xs]",
    "mine = self.rows + []",
    "mine = self.rows + []\nmine[0].append(15)",
    "mine = self.rows[:]\nmine[0].append(15)",
    "mine = list(self.rows)\nmine[0].append(15)",
    "mine = self.rows.copy()\nmine[0].append(15)",
    "mine = [r for r in self.rows]\nmine[0].append(15)",
    "mine = [list(r) for r in self.rows]\nmine[0].append(15)",
    "mine = [[*r] for r in self.rows]\nmine[0].append(15)",
    "mine = {**self.table}\nmine[0].append(15)",
    "mine = dict(self.table)\nmine[0].append(15)",
    "mine = self.table | {}\nmine[0].append(15)",
    "mine = [self.xs if True else self.ys]\nmine[0].append(15)",
    "mine = sorted(self.rows)\nmine[0].append(15)",
    "mine = list(reversed(self.rows))\nmine[0].append(15)",
    "mine = list(zip(self.rows, self.rows))\nmine[0][0].append(15)",
    "mine = list(enumerate(self.rows))\nmine[0][1].append(15)",
    "mine = tuple(self.rows)\nmine[0].append(15)",
    "mine = min(self.rows)\nmine.append(15)",
    "mine = max(self.rows)\nmine.append(15)",
    "mine = self.rows.pop()\nmine.append(15)",
    "mine = self.table.get(0, [])\nmine.append(15)",
    "mine = self.table.setdefault(2, [])\nmine.append(15)",
    "mine = list(self.table.values())\nmine[0].append(15)",
    "mine = list(self.table.items())\nmine[0][1].append(15)",
    "mine = {1: self.xs}\nmine[1].append(15)",
    "self.seen.update(self.xs)",
    "self.seen.update({1, 2})",
    "self.seen |= {1}",
    "self.seen = self.seen | {1}",
    "self.seen = set(self.xs) | self.seen",
    "self.seen = {x for x in self.xs}",
    "self.seen = self.seen.union(self.xs)",
    "self.seen.add(self.n)",
    "self.seen.add(len(mine))",
    "self.seen.add(tuple(self.xs))",
    "self.seen.add((1, 2))",
    "self.seen = frozenset(self.xs)",
    "self.seen.discard(1)",
    "self.seen.intersection_update(self.xs)",
    "self.seen.difference_update(self.xs)",
    "self.seen.symmetric_difference_update(self.xs)",
    "self.xs.extend(self.xs)",
    "self.xs += self.ys",
    "self.xs *= 2",
    "self.xs = self.xs * 2",
    "self.xs = self.xs + self.ys",
    "self.xs = [0] * 3",
    "self.xs = [0 for _ in range(3)]",
    "self.xs[0:1] = self.ys",
    "self.xs.insert(0, self.n)",
    "self.xs.insert(0, self.xs[0])",
    "self.xs.append(self.xs[0])",
    "self.xs.remove(0)",
    "self.xs.sort()",
    "self.xs.reverse()",
    "self.xs.clear()",
    "self.xs.pop()",
    "del self.xs[0]",
    "del self.rows[0]",
    "del self.table[0]",
    "self.rows.remove(self.xs)",
    "self.rows.clear()",
    "self.rows.sort()",
    "self.rows.reverse()",
    "self.table.clear()",
    "self.table.popitem()",
    "self.table.pop(0, None)",
    "self.ys = self.xs[:]",
    "self.ys = self.xs[::-1]",
    "self.ys = self.xs * 2",
    "self.ys = self.xs + self.xs",
    "self.ys = [*self.xs, *self.xs]",
    "self.ys = [x for x in self.xs]",
    "self.ys = sorted(self.xs)",
    "self.ys = list(reversed(self.xs))",
    "self.ys = self.xs.copy()",
    "self.ys = param[:]",
    "self.ys = param + []",
    "self.ys = [*param]",
    "self.ys = list(param)",
    "self.rows = [param]",
    "self.rows = [param, param]",
    "self.rows = [param] * 2",
    "self.rows.append(param)",
    "self.rows.extend([param, param])",
    "self.ys = self.rows[0] + []",
    "self.ys = mine[0] if mine and isinstance(mine[0], list) else []",
    "self.ys = self.xs if self.n == 0 else self.xs",
    "self.ys = self.xs or self.ys",
    "self.ys = self.xs and self.ys",
    "self.ys = (self.xs, self.ys)[0]",
    "self.ys = [self.xs, self.ys][0]",
    "self.ys = [self.xs, self.ys][1:][0]",
    "self.ys = [[self.xs]][0][0]",
    "self.ys = [*[self.xs]][0]",
    "self.ys = self.pick(self.xs)",
    "self.ys = self.pick(list(self.xs))",
    "self.put(self.xs)",
    "self.put(list(self.xs))",
    "self.put(mine)",
    "self.put(param)",
    "self.put([1])",
    "self.rows = self.wrap(self.xs)",
    "self.rows = self.wrap(list(self.xs))",
    "self.rows = self.wrap(mine)",
    "self.xs = self.pick(self.xs)",
    "self.ys = self.pick(mine)",
    "self.ys = self.pick(param)",
    "self.ys = self.pick(self.rows[0])",
    "self.ys = self.pick(self.rows)",
    "mine = self.pick(self.xs)\nmine.append(18)",
    "mine = self.pick(self.rows[0])\nmine.append(18)",
    "mine = self.wrap(self.xs)\nmine[0].append(18)",
    "mine = self.view()\nmine.append(18)",
    "self.seen = {self.n}",
]


def copied(value: Any) -> Any:
    """A copy as a checker makes it: a value held twice inside the value is two values, which ``copy.deepcopy`` keeps one."""
    if isinstance(value, (list, tuple)):
        return type(value)(copied(v) for v in value)
    if isinstance(value, dict):
        return {k: copied(v) for k, v in value.items()}
    if isinstance(value, set):
        return {copied(v) for v in value}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.replace(value, **{f.name: copied(getattr(value, f.name)) for f in dataclasses.fields(value)})
    return value


class Copies(ast.NodeTransformer):
    """The same body, as a checker that holds each value once runs it."""

    @staticmethod
    def copy_of(node: ast.expr) -> ast.expr:
        return ast.Call(ast.Name("copied", ast.Load()), [node], [])

    def visit_AugAssign(self, node: ast.AugAssign) -> ast.AST:
        self.generic_visit(node)
        node.value = self.copy_of(node.value)
        return node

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
        if isinstance(node.func, ast.Name) and not hasattr(builtins, node.func.id):  # a function of the module
            node.args = [self.copy_of(a) for a in node.args]
            for kw in node.keywords:
                kw.value = self.copy_of(kw.value)
            return self.copy_of(node)
        if isinstance(node.func, ast.Attribute):
            if node.func.attr in ("append", "add", "insert", "setdefault", "extend", "update"):
                node.args = [self.copy_of(a) for a in node.args]
                for kw in node.keywords:
                    kw.value = self.copy_of(kw.value)
            elif isinstance(node.func.value, ast.Name) and node.func.value.id == "self":
                node.args = [self.copy_of(a) for a in node.args]
                for kw in node.keywords:
                    kw.value = self.copy_of(kw.value)
                return self.copy_of(node)
        return node


def action(name: str, statements: list[str]) -> str:
    body = textwrap.indent("\n".join(statements), "        ")
    return f"    def {name}(self, param: list[int]) -> Annotated[None, Action()]:\n        mine = [0]\n{body}\n"


def program(rng: random.Random) -> tuple[str, list[list[str]]]:
    pools = [rng.sample(STATEMENTS, rng.randint(1, 3)) for _ in range(2)]
    methods = "\n".join(action(name, pool) for name, pool in zip("ab", pools, strict=True))
    return HEAD.replace("{methods}", methods), pools


@functools.cache
def compiled(source: str, copying: bool) -> Any:
    tree = ast.parse(source)
    if copying:
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
            for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("a", "b")):
                fn.body = [Copies().visit(stmt) for stmt in fn.body]
    return compile(ast.fix_missing_locations(tree), "<sharing>", "exec")


def run(source: str, copying: bool, order: tuple[str, ...]) -> Any:
    namespace: dict[str, Any] = {"copied": copied}
    exec(compiled(source, copying), namespace)  # noqa: S102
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


REVIEW = [
    "self.rows.extend([self.xs]); self.xs.append(6)",
    "self.table.update({1: self.xs}); self.xs.append(6)",
    "self.rows = self.rows + [self.xs]; self.xs.append(6)",
    "self.table = self.table | {1: self.xs}; self.xs.append(6)",
    "self.rows = [self.xs] * 2; self.xs.append(6)",
    "self.ys = [r for r in self.rows][0]; self.ys.append(7)",
    "mine = [*self.rows]; mine[0].append(12)",
]
"""The bodies a review found read, though Python runs them differently from a copying checker."""

READ = [
    ("list[int]", "self.xs = list(param); self.xs.append(6)"),
    ("list[int]", "self.xs = param.copy(); self.xs.append(6)"),
    ("list[int]", "self.rows.append(list(param)); self.rows[-1].append(6)"),
    ("list[int]", "self.xs = param[:]; self.xs.append(6)"),
    ("list[int]", "self.xs = [x for x in param]; self.xs.append(6)"),
    ("list[int]", "self.seen = set(param); self.seen.add(6)"),
    ("list[int]", "self.ys = [1, 2]; self.ys.append(6)"),
    ("list[int]", "self.rows = [[1], [2]]; self.rows[0].append(6)"),
    ("list[list[int]]", "self.rows = list(param); self.rows.append([6])"),
    ("list[list[int]]", "self.rows = param[:]; self.rows[0] = [6]"),
    ("list[list[int]]", "self.rows = [list(r) for r in param]; self.rows[0].append(6)"),
    ("list[list[int]]", "self.rows.append(list(param[0])); self.rows[-1].append(9)"),
    ("list[int]", "mine = list(self.rows); self.rows.append([6])"),
    ("list[int]", "self.rows = list(self.rows); self.rows.append([6])"),
    ("list[int]", "self.rows = list(self.rows); self.rows[0].append(6)"),
    ("list[int]", "self.rows.append(self.rows[:]); self.rows.append([6])"),
]
"""A copy is a value of its own, so storing it and changing it or what it was copied from, but not what they share, is read."""

SHARED = [
    "self.rows.append(list(self.rows)); self.rows[0].append(6)",
    "self.ys = list(self.rows)[0]; self.ys.append(6)",
    "self.ys = self.rows[:][0]; self.ys.append(6)",
    "self.ys = [r for r in self.rows][0]; self.ys.append(6)",
    "mine = list(self.rows); self.rows[0].append(6); self.ys = mine[0]",
    "mine = list(self.rows); self.ys = mine[0]; self.ys.append(6)",
    "mine = [[0]]; self.rows = list(mine); mine[0].append(6)",
    "self.rows = list(self.rows) + list(self.rows); self.rows[0].append(6)",
]
"""A copy is shallow: what it holds of a list of lists is still the inner lists, which storing and changing is refused."""

PARAMS = [
    ("list[list[int]]", "self.rows = list(param); self.rows[0].append(6)"),
    ("list[list[int]]", "self.ys = list(param)[0]; self.ys.append(6)"),
    ("list[list[int]]", "self.rows = param[:]; self.rows[0].append(6)"),
    ("list[list[int]]", "self.rows.append(list(param)); self.rows[-1][0].append(6)"),
]
"""A copy of a list of lists the caller holds, with an inner list stored and changed; the caller's is the second name."""

CALLEES = [
    "mine = list(p)\nmine[0].append(9)",
    "mine = p[:]\nmine[0].append(9)",
    "mine = p.copy()\nmine[-1].append(9)",
    "mine = [r for r in p]\nmine[0].append(9)",
    "mine = [*p]\nmine[0].append(9)",
    "mine = p + [[1]]\nmine[0].append(9)",
    "mine = sorted(p)\nmine[0].append(9)",
    "mine = list(p)\nx = mine[0]\nx.append(9)",
    "mine = list(p)\nfor r in mine:\n    r.append(9)",
    "mine = list(p)\nmine[0][0] = 9",
    "mine = list(p)\nmine[0] += [9]",
    "mine = list(p)\nq = list(mine)\nq[0].append(9)",
    "for r in list(p):\n    r.append(9)",
    "mine = []\nmine.append(p[0])\nmine[0].append(9)",
    "mine = []\nmine.extend(p)\nmine[0].append(9)",
    "mine = []\nmine += p\nmine[0].append(9)",
    "mine = {}\nmine[0] = p[0]\nmine[0].append(9)",
    "mine = [[0]]\nmine[0] = p[0]\nmine[0].append(9)",
    "mine = []\nfor r in p:\n    mine += [r]\nmine[0].append(9)",
    "mine = []\nmine.extend([r for r in p])\nmine[0].append(9)",
    "mine = [[0]]\nmine[0].append(p[0])\nmine[0][1].append(9)",
    "mine = [[0]]\nmine[0] += p\nmine[0][1].append(9)",
    "mine = [[]]\nmine[0].extend(p)\nmine[0][0].append(9)",
    "mine = p or []\nmine.append([1])",
    "if p:\n    mine = [p[0]]\nelse:\n    mine = []\nmine[0].append(9)",
    "mine = [p[0]]\nfor i in range(0):\n    mine = []\nmine[0].append(9)",
    "mine = []\nfor r in p:\n    mine = mine + [r]\nmine[0].append(9)",
]
"""What a callee of ``self.h(self.rows)`` (``p: list[list[int]]``) does with a copy of, or a value made of, its parameter that changes an inner list, which Python shares with the field."""

TABLE_CALLEES = [
    "mine = dict(p)\nmine[0].append(9)",
    "mine = p.copy()\nmine[0].append(9)",
    "mine = {**p}\nmine[0].append(9)",
    "mine = list(p.values())\nmine[0].append(9)",
    "mine = {}\nmine.update(p)\nmine[0].append(9)",
    "mine = {}\nmine |= p\nmine[0].append(9)",
    "mine = {}\nmine.setdefault(0, p[0])\nmine[0].append(9)",
    "mine = {}\nmine[0] = p[0]\nmine[0].append(9)",
]
"""The same, for ``self.h(self.table)`` (``p: dict[int, list[int]]``)."""

INNER = "mine = list(p)\nmine[0].append(9)"

# each way a field reaches a parameter: the call, the parameters, how the callee is made, and what it does (the inner list by default)
LIST = "p: list[list[int]]"
WAYS = [
    ("positional", "self.h(self.rows)", LIST, "", INNER),
    ("keyword", "self.h(p=self.rows)", LIST, "", INNER),
    ("default, given by keyword", "self.h(p=self.rows)", "p: list[list[int]] | None = None", "", INNER),
    ("a local that holds the field", "x = self.rows\n        self.h(x)", LIST, "", INNER),
    ("a copy of the field", "self.h(list(self.rows))", LIST, "", INNER),
    ("a slice of the field", "self.h(self.rows[:])", LIST, "", INNER),
    ("two parameters", "self.h(self.rows, self.rows)", LIST + ", q: list[list[int]]", "", "mine = list(q)\nmine[0].append(9)"),
    ("starred", "self.h(*self.rows)", "p: list[int]", "", "mine = [p]\nmine[0].append(9)"),
    ("a method", "self.h(self.rows)", LIST, "method", INNER),
    ("a helper that a helper calls", "self.h(self.rows)", LIST, "helper", INNER),
    ("what a call gives", "self.h(self.g(self.rows))", LIST, "gives", INNER),
    ("a copy that a call gives", "self.h(self.g(self.rows))", LIST, "copies", INNER),
    ("a function of the module", "f(self.rows)", LIST, "function", INNER),
    ("a function of the module, by keyword", "f(p=self.rows)", LIST, "function", INNER),
]

CUBE = "list[list[list[int]]]"
COPIES = ["list({x})", "{x}[:]", "{x}.copy()", "[e for e in {x}]", "[*{x}]", "sorted({x})", "{x} + []"]
"""Each copy of ``p`` (depth 0), ``p[0]`` (depth 1) and ``p[0][0]`` (depth 2): it holds the parts one level down."""
PATHS = ["p", "p[0]", "p[0][0]"]
PUTS = [
    ("", "m = {F}"),
    ("[0]", "m = []\nm.append({F})"),
    ("[0]", "m = [{F}]"),
    ("[0]", "m = [[0]]\nm[0] = {F}"),
    ("[0]", "m = []\nm += [{F}]"),
    ("[0]", "m = {}\nm[0] = {F}"),
    ("[0]", "m = []\nm.extend([{F}])"),
]
"""Each way to put the copy in a local: the copy is ``m`` itself, or ``m[0]``."""
CHANGES = [
    "m{at}.append(9)",
    "m{at}[0].append(9)",
    "m{at}[0][0].append(9)",
    "m{at}.clear()",
    "m{at}[0] += [9]",
    "m{at}[0][0] += [9]",
]
"""Each change in place of the copy, of an element of it, and of an element of that."""

PROBES = ["self.xs.append(6)", "self.ys.append(7)", "self.rows[0].append(9)", "self.rows[0] += [9]", "self.table[0].append(10)"]
"""What the other action changes in place, to see whether a statement's values are held twice."""


def specification(*bodies: list[str]) -> str:
    methods = "\n".join(action(name, body) for name, body in zip("ab", bodies, strict=True))
    return HEAD.replace("{methods}", methods)


def calling(caller: str, params: str, body: str, way: str = "") -> str:
    """A specification whose action ``a`` makes the call ``caller``; ``h`` has ``params`` and ``body``, as an action, or by ``way`` a method, a module's function (``f``), or a callee of what a helper (``g``) gives."""
    at = textwrap.indent
    main = f"    def a(self, param: list[int]) -> Annotated[None, Action()]:\n        {caller}\n\n"
    if way == "function":
        source = HEAD.replace("{methods}", main + action("b", ["self.n = 0"]))
        return source.replace("@spec()", f"def f({params}) -> None:\n{at(body, '    ')}\n\n\n@spec()", 1)
    head = f"    def h(self, {params}) -> {'None' if way == 'method' else 'Annotated[None, Action()]'}:\n"
    others = {
        "helper": f"    def g(self, {params}) -> None:\n{at(body, '        ')}\n\n",
        "gives": "    def g(self, q: list[list[int]]) -> list[list[int]]:\n        return q\n\n",
        "copies": "    def g(self, q: list[list[int]]) -> list[list[int]]:\n        return list(q)\n\n",
    }.get(way, "")
    callee = head + at("self.g(p)" if way == "helper" else body, "        ") + "\n\n"
    return HEAD.replace("{methods}", main + callee + others + action("b", ["self.n = 0"]))


class Sharing(unittest.TestCase):
    def test_a_callee_that_changes_a_copy_of_an_element_of_its_argument_is_read(self) -> None:
        for body in [
            "mine = []\n        mine.append(list(param[0]))\n        mine[0].append(9)",
            "mine = [list(param[0])]\n        mine[0].append(9)",
            "mine = [[0]]\n        mine[0] = list(param[0])\n        mine[0].append(9)",
            "mine = []\n        mine += [list(param[0])]\n        mine[0].append(9)",
            "d = {}\n        d[0] = list(param[0])\n        d[0].append(9)",
        ]:
            callee = f"    def b(self, param: list[list[int]]) -> Annotated[None, Action()]:\n        {body}\n"
            caller = "    def a(self, param: list[int]) -> Annotated[None, Action()]:\n        self.b(self.rows)\n"
            source = HEAD.replace("{methods}", f"{caller}\n{callee}\n" + action("c", ["self.n = 0"]))
            with self.subTest(body), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "case.py"
                path.write_text(source, encoding="utf-8")
                self.assertFalse(differs(source))
                self.assertEqual(load([path]).errors, ())

    def test_a_change_is_refused_exactly_where_a_copy_shares_what_it_changes(self) -> None:
        """A copy holds the parts one level down: ``list(p)`` of a ``list[list[list[int]]]`` shares ``p[*]``, ``list(p[0])`` shares ``p[0][*]``, and ``list(p[0][0])`` shares nothing."""
        wrong, cases = [], 0
        for copy_of, path, (at, put), change in itertools.product(COPIES, PATHS, PUTS, CHANGES):
            body = put.replace("{F}", copy_of.replace("{x}", path)) + "\n" + change.replace("{at}", at)
            source = calling("self.h(self.cube)", f"p: {CUBE}", body)
            try:
                run(source, False, ("a",))
            except Exception:  # an element that is a number has no append
                continue
            cases += 1
            if differs(source) != bool(self.errors(source)):
                wrong.append((differs(source), body))
        self.assertEqual(wrong, [])
        self.assertGreater(cases, 400)

    def refused(self, source: str) -> None:
        self.assertTrue(differs(source))
        self.assertGreater(self.errors(source), 0)

    def test_a_callee_that_changes_an_inner_list_of_what_it_made_of_its_parameter_is_refused(self) -> None:
        for body in CALLEES:
            with self.subTest(body):
                self.refused(calling("self.h(self.rows)", "p: list[list[int]]", body))
        for body in TABLE_CALLEES:
            with self.subTest(body):
                self.refused(calling("self.h(self.table)", "p: dict[int, list[int]]", body))

    def test_each_way_a_field_reaches_a_parameter_is_refused_where_the_callee_changes_an_inner_list_of_a_copy(self) -> None:
        for label, caller, params, way, body in WAYS:
            with self.subTest(label):
                self.refused(calling(caller, params, body, way))

    def test_a_callee_that_changes_a_copy_of_what_is_a_value_of_its_own_is_read(self) -> None:
        for kind, body in [
            ("list[list[int]]", "mine = list(p)\nmine.append([1])\nmine.pop()"),
            ("list[list[int]]", "mine = [list(r) for r in p]\nmine[0].append(9)"),
            ("list[list[int]]", "mine = list(p)\nmine[0] = [1]"),
            ("list[int]", "mine = list(p)\nmine.append(9)"),
            ("list[int]", "mine = p[:]\nmine.append(9)"),
            ("list[int]", "mine = [x for x in p]\nmine.append(9)"),
            ("list[int]", "mine = []\nmine.extend(p)\nmine.append(9)"),
            ("list[int]", "mine = {}\nmine[0] = p[0]\nmine[0] += 1"),
            ("list[int]", "mine = list(p)\nmine[0] += 1"),
            ("dict[int, list[int]]", "mine = {k: list(v) for k, v in p.items()}\nmine[0] = []"),
        ]:
            with self.subTest(body):
                field = {"list[int]": "xs", "list[list[int]]": "rows"}.get(kind, "table")
                source = calling(f"self.h(self.{field})", f"p: {kind}", body)
                self.assertEqual(self.errors(source), 0)
                self.assertFalse(differs(source))

    def errors(self, source: str) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.py"
            path.write_text(source, encoding="utf-8")
            return len(load([path]).errors)

    def test_each_review_case_runs_differently_and_is_refused(self) -> None:
        for body in REVIEW:
            with self.subTest(body):
                source = specification(body.split("; "), [])
                self.assertTrue(differs(source))
                self.assertGreater(self.errors(source), 0)

    def test_each_copy_is_read_and_python_runs_it_as_a_copying_checker_does(self) -> None:
        for kind, body in READ:
            with self.subTest(body):
                source = specification(body.split("; "), []).replace("param: list[int]", f"param: {kind}")
                self.assertEqual(self.errors(source), 0)
                if kind == "list[int]":
                    self.assertFalse(differs(source))

    def test_each_shallow_copy_that_holds_an_inner_list_twice_is_refused_as_python_runs_it_differently(self) -> None:
        for body in SHARED:
            with self.subTest(body):
                source = specification(body.split("; "), [])
                self.assertTrue(differs(source))
                self.assertGreater(self.errors(source), 0)

    def test_a_copy_of_a_parameter_that_holds_lists_still_shares_them(self) -> None:
        for kind, body in PARAMS:
            with self.subTest(body):
                source = specification(body.split("; "), []).replace("param: list[int]", f"param: {kind}")
                self.assertGreater(self.errors(source), 0)

    def test_each_statement_is_refused_where_another_action_shows_it_differs(self) -> None:
        wrong = [
            (statement, probe)
            for statement in STATEMENTS
            for probe in PROBES
            if differs(source := specification([statement], [probe])) and not self.errors(source)
        ]
        self.assertEqual(wrong, [])

    def test_no_body_python_and_a_copying_checker_run_differently_is_read(self) -> None:
        rng = random.Random(2027)
        wrong, differing, refused = [], 0, 0
        for _ in range(400):
            source, pools = program(rng)
            errors = self.errors(source)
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
