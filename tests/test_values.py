"""The evaluator of constants and domains: Python's value, or a refusal where Python has none."""

from __future__ import annotations

import ast
import importlib.util
import random
import tempfile
import textwrap
import unittest
from pathlib import Path

from temporal_typing.frontend import ModelValueRef, SymmetrySet, load
from temporal_typing.frontend._load import Loader
from temporal_typing.frontend._report import Report, Unsupported
from temporal_typing.frontend._values import Values
from temporal_typing.frontend.ir import Value

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("values_fuzz", ROOT / "fuzz" / "values.py")
assert spec is not None and spec.loader is not None
fuzz = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fuzz)


def value(source: str) -> Value:
    """The value of the last line of ``source``, an expression, as the front-end evaluates it."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.py"
        path.write_text(textwrap.dedent(source), encoding="utf-8")
        loader = Loader([Path(tmp)], Report())
        module = loader.load_path(path)
        assert module is not None
        last = module.tree.body[-1]
        assert isinstance(last, ast.Expr)
        return Values(loader).evaluate(module, last.value)


class Python(unittest.TestCase):
    """Each value is Python's, its bools and ints told apart."""

    def same(self, source: str, expected: object) -> None:
        got = value(source)
        self.assertEqual(fuzz.exact(got), fuzz.exact(fuzz.expected(expected)), source)

    def test_a_repeated_key_keeps_its_first_key_and_last_value(self) -> None:
        self.same("{1: 2, 1: 3}", {1: 3})
        self.same("{1: 0, True: 5}", {1: 5})
        self.same("{True: 0, 1: 5}", {True: 5})
        self.same("{**{1: 2}, True: 3}", {1: 3})

    def test_a_set_keeps_the_first_of_equal_elements(self) -> None:
        self.same("{1, True}", {1})
        self.same("{True, 1}", {True})
        self.same("frozenset([0, False, 0])", frozenset([0]))
        self.same("{1} | {True}", {1})
        self.same("{True} ^ {1}", set())

    def test_arithmetic(self) -> None:
        self.same("10 - 3", 7)
        self.same("-7 // 2, 7 // -2, -7 % 3, 7 % -3", (-4, -4, 2, -2))
        self.same("2 ** 64, 0 ** 0, +5, -(-5), abs(-3)", (2**64, 1, 5, 5, 3))

    def test_ranges(self) -> None:
        self.same("range(10, 0, -3)", range(10, 0, -3))
        self.same("range(0, 10, -1)", ())
        self.same("range(2**63 - 2, 2**63 + 2)", range(2**63 - 2, 2**63 + 2))
        self.same("range(0, 2**64, 2**62)", range(0, 2**64, 2**62))

    def test_collections_and_builtins(self) -> None:
        self.same("[x * x for x in range(4) if x]", [1, 4, 9])
        self.same("{x: y for x, y in [(1, 'a'), (2, 'b')]}", {1: "a", 2: "b"})
        self.same("[[1]] * 2, (1,) * -1, [1] + [2]", ([[1], [1]], (), [1, 2]))
        self.same("sorted({3, 1, 2}), len('abc'), len({1: 2}), sum([]), max(1, 3, 2)", ([1, 2, 3], 3, 1, 0, 3))
        self.same("frozenset({frozenset({1})})", frozenset({frozenset({1})}))
        self.same("[*{1: 2}, *'ab'], not {}, f'{1}{\"a\"}'", ([1, "a", "b"], True, "1a"))

    def test_a_name_is_its_definition(self) -> None:
        self.same("R = 10 - 3\nS = range(R)\n[R, len(S)]", [7, 7])


class Unordered(unittest.TestCase):
    """What a set gives in no order is Python's."""

    def test_each(self) -> None:
        for source, expected in (
            ("sorted({10, 9})", [9, 10]),
            ("frozenset({2, 1})", frozenset({1, 2})),
            ("set({2, 1})", {1, 2}),
            ("len({2, 1})", 2),
            ("sum({2, 1})", 3),
            ("max({2, 1})", 2),
            ("min({2, 1})", 1),
            ("{*{1, 2}, 3}", {1, 2, 3}),
            ("{x * 2 for x in {1, 2}}", {2, 4}),
            ("{x: 0 for x in {2, 1}}", {1: 0, 2: 0}),
            ("{x % 2: 0 for x in (1, 3)}", {1: 0}),
        ):
            got = value(source)
            self.assertEqual(fuzz.exact(fuzz.expected(got)), fuzz.exact(fuzz.expected(expected)), source)


class Refusals(unittest.TestCase):
    """Where Python raises, or a value is too large for a checker, the evaluator refuses, at the line."""

    def refused(self, source: str, message: str, line: int = 1, code: str = "unsupported") -> None:
        with self.assertRaises(Unsupported) as caught:
            value(source)
        self.assertIn(message, str(caught.exception))
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(getattr(caught.exception.node, "lineno", None), line)

    def test_a_sets_order(self) -> None:
        # Python's is its hashes', for a str another in each run
        for source in (
            "tuple({10, 9})",
            "list(frozenset({3}))",
            "[x for x in {10, 9}]",
            "(*{10, 9},)",
            "[*{1}]",
            "tuple(x for x in {1})",
            "[y for x in (1,) for y in {x}]",
            "{x % 2: x for x in {1, 3}}",
        ):
            self.refused(source, "a set's order is its hashes'")

    def test_what_python_cannot_hash(self) -> None:
        self.refused("{[1]}", "cannot be a set element")
        self.refused("{(1, [2])}", "cannot be a set element")
        self.refused("{{1}}", "cannot be a set element")
        self.refused("{ {1: 2} }", "cannot be a set element")
        self.refused("frozenset([[1]])", "cannot be a set element")
        self.refused("{x for x in [[1]]}", "cannot be a set element")
        self.refused("{[1]: 2}", "cannot be a set element or dict key")
        self.refused("{x: 1 for x in [[1]]}", "cannot be a set element or dict key")

    def test_what_python_cannot_add(self) -> None:
        self.refused("[1] + (2,)", "has no value")
        self.refused("range(2) + (2,)", "has no value")
        self.refused("from temporal_typing import Symmetry\n{1} | Symmetry()", "has no value", line=2)

    def test_a_range_too_long(self) -> None:
        self.refused("range(2**63)", "more than 1,000,000 values")
        self.refused("len(range(-2**63, 2**63))", "more than 1,000,000 values")

    def test_an_int_python_cannot_print(self) -> None:
        self.refused("X = 1\nY = ((2**64)**64)**4\nf'{Y}'", "more digits than Python prints", line=2)
        self.refused("[x for x in {((2**64)**64)**4, 1}]", "more digits than Python prints")
        nines = value("((10**64)**64 * (10**64)**3 * 10**11 - 1) * 10 + 9")  # 4,300 nines, the most it holds
        self.assertEqual(str(nines), "9" * 4300)
        self.refused("((10**64)**64 * (10**64)**3 * 10**11 - 1) * 10 + 10", "more digits than Python prints")

    def test_what_a_model_cannot_hold(self) -> None:
        for source, message in [
            ("-'a'", "\"-'a'\" has no value a model can hold"),
            ("~1", "'~1' has no value a model can hold"),
            ("1 << 2", "'1 << 2' has no value a model can hold"),
            ("{1} * {2}", "'{1} * {2}' has no value a model can hold"),
            ("1 if True else 2", "'1 if True else 2' is not a value a model can hold"),
            ("1.5", "a float is not a value a model can hold"),
            ("f'{None}'", "an f-string here formats only ints and strs"),
            ("f'{1!r}'", "an f-string here takes no conversion or format"),
            ("f'{1:3}'", "an f-string here takes no conversion or format"),
            ("{**[1]}", "** takes a dict"),
            ("[1] * 1_000_001", "too many values"),
            ("[x for x in range(1000) for y in range(1001)]", "too many values"),
            ("len(5)", "5 is not a collection"),
            ("[a for a, b in [1]]", "cannot unpack 1 into (a, b)"),
            ("[a for a, b in [(1, 2, 3)]]", "cannot unpack (1, 2, 3) into (a, b)"),
            ("[1 for x[0] in [1]]", "cannot bind x[0]"),
            ("range(stop=3)", "range() here takes no keyword arguments"),
            ("range(*[3])", "a call here takes no *args"),
            ("range()", "range() takes one to three ints"),
            ("range('a')", "range() takes one to three ints"),
            ("range(1, 2, 0)", "range() takes a non-zero step"),
            ("set([1], [2])", "set() takes at most one argument"),
            ("sorted([1, 'a'])", "sorted() here takes values of one ordered type"),
            ("len()", "len() here takes one argument"),
            ("abs(1, 2)", "abs() here takes one argument"),
            ("sum([1], 2)", "sum() here takes one argument"),
            ("sum(['a'])", "sum() here takes ints"),
            ("min()", "min() is not a value a model can hold"),
            ("max([])", "max() of nothing has no value"),
            ("dict([(1, 2)])", "dict() is not a value a model can hold"),
            ("print(1)", "print() is not a value a model can hold"),
            ("2 ** 65", "a power here takes an exponent from 0 to 64"),
            ("2 ** -1", "a power here takes an exponent from 0 to 64"),
            ("1 // 0", "division by zero"),
            ("1 % 0", "division by zero"),
        ]:
            with self.subTest(source):
                self.refused(source, message)

    def test_names(self) -> None:
        self.refused("A = (B,)\nB = (A,)\nA", "A is defined in terms of itself", line=2)
        self.refused("def f(): ...\nf", "f is not a value a model can hold", line=2)
        self.refused(
            "from nowhere import X\nX", "nowhere.X is imported from a module no search root holds", 2, "unresolved-import"
        )
        self.refused("import enum\nclass E(enum.Enum):\n    A = 1\nE.B", "E has no member 'B'", 4, "unknown-name")
        self.refused("class P: ...\nP('a')", "P() is not a value a model can hold", line=2)
        self.refused("class P: ...\nP.x", "'P.x' is not defined", 2, "unknown-name")
        self.refused("nowhere", "'nowhere' is not defined", 1, "unknown-name")
        self.refused("A = (1,) * 600_000\n(A, A)", "this value holds more than 1,000,000 values", line=2)

    def test_model_values(self) -> None:
        head = "from enum import Enum\nfrom temporal_typing import ModelValue, Symmetry\n"
        head += "class Color(Enum):\n    RED = 1\nclass Proc(ModelValue): ...\n"
        self.assertEqual(value(head + "Color.RED"), ModelValueRef("case.Color", "RED"))
        self.assertEqual(value(head + "Symmetry({Proc('p')})"), SymmetrySet([ModelValueRef("case.Proc", "p")]))
        self.refused(head + "Proc(1)", "Proc() takes one name, an identifier string", line=6)
        self.refused(head + "Proc('a b')", "Proc() takes one name, an identifier string", line=6)
        self.refused(head + "Symmetry([1])", "Symmetry holds model values", 6, "bad-domain")
        self.refused(head + "Symmetry([Proc('p')], 2)", "Symmetry holds model values", 6, "bad-domain")
        self.refused(head + "not Proc('p')", "has no truth value here", line=6)

    def test_a_huge_domain_is_a_diagnostic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.py"
            path.write_text(
                "from dataclasses import dataclass\n"
                "from typing import Annotated\n"
                "from temporal_typing import Action, Model, State, spec\n"
                "@spec()\n@dataclass\nclass C:\n    n: State[int] = 0\n"
                "    def inc(self, k: int) -> Annotated[None, Action()]:\n        self.n = k\n"
                "m = Model(C, domains={int: range(2**63)})\n",
                encoding="utf-8",
            )
            program = load([path])
        self.assertEqual([(d.code, d.location.line) for d in program.errors], [("missing-domain", 10), ("unsupported", 10)])


class Fuzz(unittest.TestCase):
    def test_against_python(self) -> None:
        rng = random.Random(2026)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "values.py"
            for i in range(300):
                source, names = fuzz.module(rng)
                with self.subTest(round=i, source=source):
                    fuzz.check(source, names, path)


if __name__ == "__main__":
    unittest.main()
