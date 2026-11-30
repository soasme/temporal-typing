"""Fuzz the evaluator of constants against CPython.

Each round writes a module of random constant definitions, in the grammar
the front-end's evaluator claims, and compares what it gives each name with
what CPython's ``exec`` gives. The evaluator must either refuse a name (a
diagnostic) or give exactly Python's value; where Python raises, it must
refuse. A set iterated into an order must be refused: its order is
Python's hashes', for ints this process's own, and the evaluator's is not.

    python fuzz/values.py --rounds 20000 --seed 1
"""

from __future__ import annotations

import argparse
import ast
import random
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from temporal_typing.frontend import FunctionValue  # noqa: E402
from temporal_typing.frontend._load import Loader  # noqa: E402
from temporal_typing.frontend._report import Report, Unsupported  # noqa: E402
from temporal_typing.frontend._values import MAX_VALUES, Values  # noqa: E402

INTS = ["0", "1", "2", "3", "7", "-1", "-3", "-7", "10", "(2**63)", "(2**63 - 1)", "(-2**63)", "(2**64)"]
STRS = ["''", "'a'", "'b'", "'ab'"]
ATOMS = ["True", "False", "None", "0", "1"]
HUGE = ["range(2**63)", "range(-2**63, 2**63)", "range(0, 2**64, 2**62)", "range(2**63 - 2, 2**63 + 2)"]


class Gen:
    """Random expressions of a kind: int, bool, str, seq (a list or tuple), set, dict, huge (a range too long to iterate), or any."""

    def __init__(self, rng: random.Random, names: dict[str, str]) -> None:
        self.rng = rng
        self.names = names  # earlier constants, by name, and their kind

    def pick(self, *options: str) -> str:
        return self.rng.choice(options)

    def one(self, *options: Callable[[], str]) -> str:
        """One of ``options``, the only one built."""
        return self.rng.choice(options)()

    def expr(self, kind: str, depth: int) -> str:
        named = [n for n, k in self.names.items() if k == kind or kind == "any"]
        if named and self.rng.random() < 0.2:
            return self.rng.choice(named)
        if kind == "any":
            kind = self.pick("int", "int", "bool", "str", "seq", "set", "dict")
        leaf = depth <= 0 or self.rng.random() < 0.25
        return str(getattr(self, f"kind_{kind}")(depth - 1, leaf))

    def kind_int(self, d: int, leaf: bool) -> str:
        if leaf:
            return self.pick(*INTS)

        def e() -> str:
            return self.expr("int", d)

        return self.one(
            lambda: f"({e()} {self.pick('+', '-', '*', '//', '%')} {e()})",
            lambda: f"({e()} ** {self.pick('0', '1', '2', '3', '64', '-1')})",
            lambda: f"({self.pick('-', '+')}{e()})",
            lambda: f"len({self.iterable(d)})",
            lambda: f"sum({self.ints(d)})",
            lambda: f"{self.pick('min', 'max')}({self.ints(d)})",
            lambda: f"{self.pick('min', 'max')}({e()}, {e()})",
            lambda: f"abs({e()})",
            lambda: f"len({self.pick(*HUGE)})",
        )

    def kind_huge(self, d: int, leaf: bool) -> str:
        """A range too long to iterate: only ever a value, or what len() takes."""
        return self.pick(*HUGE)

    def kind_bool(self, d: int, leaf: bool) -> str:
        return self.pick("True", "False") if leaf else f"(not {self.expr('any', d)})"

    def kind_str(self, d: int, leaf: bool) -> str:
        if leaf:
            return self.pick(*STRS)

        def concat() -> str:
            return f"({self.expr('str', d)} + {self.expr('str', d)})"

        if sys.version_info < (3, 12):  # an f-string holds no quote of its own before 3.12
            return concat()
        return self.one(concat, lambda: f"f'<{{{self.expr('int', d)}}}{{{self.expr('str', d)}}}>'")

    def element(self, d: int) -> str:
        return self.pick(*ATOMS) if self.rng.random() < 0.4 else self.expr("any", d)

    def elements(self, d: int) -> str:
        out = [self.element(d) for _ in range(self.rng.randrange(4))]
        if self.rng.random() < 0.2:
            out.append(f"*{self.ordered(d)}")
        self.rng.shuffle(out)
        return ", ".join(out)

    def ordered(self, d: int) -> str:
        """Something to iterate in order: a sequence, a small range, a str or a dict; now and then a set."""
        if self.rng.random() < 0.1:
            return self.expr("set", d)
        return self.one(lambda: self.expr("seq", d), self.small_range, lambda: self.expr("str", d), lambda: self.expr("dict", d))

    def iterable(self, d: int) -> str:
        return self.one(lambda: self.ordered(d), lambda: self.expr("set", d))

    def ints(self, d: int) -> str:
        return self.one(lambda: f"[{', '.join(self.expr('int', d) for _ in range(self.rng.randrange(4)))}]", self.small_range)

    def small_range(self) -> str:
        base = self.pick("", "", "2**63 + ", "-2**63 + ")  # small, or near the edge of a 64-bit int
        n = self.rng.randrange(2 if base else 1, 4)
        args = [base + self.pick("0", "1", "3", "-3", "5", "-5") for _ in range(n)]
        if n == 3:
            args[2] = self.pick("1", "2", "-1", "-2", "0")
        return f"range({', '.join(args)})"

    def loop(self, d: int, over: Callable[[int], str]) -> tuple[str, str]:
        """A comprehension's loop over what ``over`` gives, and an element that may use its variable."""
        var = self.pick("x", "y")
        cond = f" if {self.pick(var, 'not ' + var)}" if self.rng.random() < 0.3 else ""
        element = self.one(lambda: var, lambda: f"({var}, {var})", lambda: self.element(d))
        return element, f"for {var} in {over(d)}{cond}"

    def kind_seq(self, d: int, leaf: bool) -> str:
        if leaf:
            return self.pick("()", "[]", "(1,)", "[1, True]", "('a', 'b')")
        return self.one(
            lambda: f"[{self.elements(d)}]",
            lambda: f"({self.elements(d)},)".replace("(,)", "()"),
            lambda: f"{self.pick('list', 'tuple')}({self.ordered(d)})",
            lambda: f"sorted({self.one(lambda: self.ints(d), lambda: self.expr('set', d))})",
            lambda: "[{} {}]".format(*self.loop(d, self.ordered)),
            lambda: "tuple({} {})".format(*self.loop(d, self.ordered)),
            lambda: f"({self.expr('seq', d)} + {self.expr('seq', d)})",
            lambda: f"({self.expr('seq', d)} * {self.pick('0', '2', '-1')})",
            self.small_range,
        )

    def kind_set(self, d: int, leaf: bool) -> str:
        if leaf:
            return self.pick("set()", "frozenset()", "{1, True}", "{0, False}", "frozenset([0, False, 0])")
        return self.one(
            lambda: f"{{{self.elements(d)}}}".replace("{}", "set()"),
            lambda: f"{self.pick('set', 'frozenset')}({self.iterable(d)})",
            lambda: "{{{} {}}}".format(*self.loop(d, self.iterable)),
            lambda: "frozenset({} {})".format(*self.loop(d, self.iterable)),
            lambda: f"({self.expr('set', d)} {self.pick('|', '&', '-', '^')} {self.expr('set', d)})",
        )

    def kind_dict(self, d: int, leaf: bool) -> str:
        if leaf:
            return self.pick("{}", "dict()", "{1: 2, 1: 3}", "{1: 0, True: 5}", "{'a': 1}")

        def display() -> str:
            pairs = [f"{self.element(d)}: {self.element(d)}" for _ in range(self.rng.randrange(4))]
            if self.rng.random() < 0.3:
                pairs.append(f"**{self.expr('dict', d)}")
            self.rng.shuffle(pairs)
            return f"{{{', '.join(pairs)}}}"

        return self.one(display, lambda: "{{{0}: {2} {1}}}".format(*self.loop(d, self.ordered), self.element(d)))


def module(rng: random.Random) -> tuple[str, list[str]]:
    """A module of a few constants, each of them free to use the ones before."""
    names: dict[str, str] = {}
    lines = []
    for i in range(rng.randrange(1, 4)):
        kind = rng.choice(["int", "bool", "str", "seq", "set", "dict", "huge", "any"])
        text = Gen(rng, names).expr(kind, rng.randrange(1, 6))
        name = f"C{i}"
        names[name] = kind
        lines.append(f"{name} = {text}")
    return "\n".join(lines) + "\n", list(names)


REFUSED = object()


def expected(value: object) -> object:
    """Python's value as the evaluator gives it, or REFUSED where the evaluator must refuse it."""
    if isinstance(value, range):
        try:
            n = len(value)
        except OverflowError:
            return REFUSED
        return REFUSED if n > MAX_VALUES else tuple(value)
    if isinstance(value, (list, tuple)):
        items = [expected(v) for v in value]
        return REFUSED if REFUSED in items else tuple(items)
    if isinstance(value, (set, frozenset)):
        items = [expected(v) for v in value]
        return REFUSED if REFUSED in items else frozenset(items)
    if isinstance(value, dict):
        pairs = [(expected(k), expected(v)) for k, v in value.items()]
        return REFUSED if any(REFUSED in p for p in pairs) else FunctionValue(tuple(pairs))
    return value


def exact(value: object) -> object:
    """``value`` with each atom tagged by its type, so ``True`` and ``1`` differ, and a dict by its pairs, in no order."""
    if isinstance(value, tuple):
        return ("tuple", tuple(exact(v) for v in value))
    if isinstance(value, frozenset):
        return ("set", frozenset(exact(v) for v in value))
    if isinstance(value, FunctionValue):
        return ("dict", frozenset((exact(k), exact(v)) for k, v in value.items))
    return (type(value).__name__, value)


def evaluate(path: Path, names: list[str]) -> dict[str, object]:
    """What the evaluator gives each name: a value, or the Unsupported it raised."""
    loader = Loader([path.parent], Report())
    mod = loader.load_path(path)
    assert mod is not None
    values = Values(loader)
    out: dict[str, object] = {}
    for name in names:
        try:
            out[name] = values.evaluate(mod, ast.Name(name, ast.Load(), lineno=1, col_offset=0))
        except Unsupported as e:
            out[name] = e
    return out


def check(source: str, names: list[str], path: Path) -> int:
    """Compare the evaluator with Python on one module; the number of names it refused."""
    path.write_text(source, encoding="utf-8")
    python: dict[str, object] = {}
    for stmt in ast.parse(source).body:
        try:
            exec(compile(ast.Module([stmt], []), str(path), "exec"), python)
        except Exception:
            pass  # a name Python could not define is one the evaluator must refuse
    got = evaluate(path, names)
    refused = 0
    for name in names:
        want = expected(python[name]) if name in python else REFUSED
        if isinstance(got[name], Unsupported):
            refused += 1
            continue
        assert want is not REFUSED, f"{name}: Python raises or the value is too large, yet the evaluator gives {got[name]!r}"
        assert exact(got[name]) == exact(want), f"{name}: the evaluator gives {got[name]!r}, Python {want!r}"
    return refused


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    started = time.perf_counter()
    failures = refused = total = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "values.py"
        for i in range(args.rounds):
            source, names = module(rng)
            total += len(names)
            try:
                refused += check(source, names, path)
            except Exception:
                failures += 1
                print(f"round {i} failed:\n{source}")
                traceback.print_exc()
                if failures >= 5:
                    break
    elapsed = time.perf_counter() - started
    print(
        f"{i + 1} rounds, {total} names, {refused} refused, seed {args.seed}, {failures} failure{'s' * (failures != 1)}, {elapsed:.1f}s"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
