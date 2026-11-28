"""Inputs built to be slow or deep: the front-end reads each in time, and refuses what it cannot read."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from temporal_typing.frontend import Program, load

HEAD = """from dataclasses import dataclass
from typing import Annotated, Union

from temporal_typing import Action, Invariant, Model, State, Where, spec
"""


def run(test: unittest.TestCase, source: str, seconds: float = 2.0) -> Program:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.py"
        path.write_text(HEAD + source, encoding="utf-8")
        started = time.perf_counter()
        program = load([path])
        test.assertLess(time.perf_counter() - started, seconds)
    for model in program.models:
        if model.spec is None:
            test.assertTrue(program.errors_of(model), model.name)
    return program


def codes(program: Program) -> list[str]:
    return sorted({d.code for d in program.errors})


class Limits(unittest.TestCase):
    def test_a_value_that_doubles_at_each_name(self) -> None:
        values = "\n".join(["v0 = 1", *(f"v{i} = (v{i - 1}, v{i - 1})" for i in range(1, 40))])
        program = run(self, values + COUNTER + "m = Model(Counter, domains={int: [v39]})\n")
        self.assertIn("unsupported", codes(program))

    def test_a_type_alias_that_doubles_at_each_name(self) -> None:
        aliases = "\n".join(
            ["T0 = Annotated[int, Where(lambda x: x > 0)]", *(f"T{i} = Union[T{i - 1}, T{i - 1}]" for i in range(1, 40))]
        )
        program = run(self, aliases + COUNTER.replace("k: int", "k: T39") + "m = Model(Counter, domains={T0: [1]})\n")
        self.assertEqual(codes(program), [])

    def test_an_alias_that_names_itself_twice(self) -> None:
        program = run(self, "Action = Action(Action, Action(Action))\n" + "m = Model(Action)\n")
        self.assertTrue(program.errors)

    def test_a_lattice_of_bases(self) -> None:
        lines = ["@spec()", "class C0:", "    v0: State[int] = 0", "@spec()", "class C1(C0):", "    v1: State[int] = 0"]
        for i in range(2, 60):
            lines += ["@spec()", f"class C{i}(C{i - 1}, C{i - 2}):", f"    v{i}: State[int] = 0"]
        lines += ["    def go(self) -> Annotated[None, Action()]:", "        self.v0 = 1", "m = Model(C59)"]
        program = run(self, "\n".join(lines) + "\n")
        self.assertEqual(codes(program), [])
        self.assertEqual(len(program.specs), 60)

    def test_a_chain_of_operators_reads_at_any_length(self) -> None:
        for n in (100, 3000, 30000):
            with self.subTest(n=n):
                chain = " + ".join(["s.n"] * n)
                program = self.counter(f"lambda s: {chain} < 3")
                if [d.code for d in program.errors] == ["syntax-error"]:
                    continue  # this Python cannot compile it: there is no model to know of
                self.assertEqual(program.diagnostics, ())

    def test_a_nesting_deeper_than_python_recurses_is_refused(self) -> None:
        program = self.counter("lambda s: s.n" + "[0]" * 3000 + " < 3")
        if [d.code for d in program.errors] == ["syntax-error"]:
            self.skipTest("this Python cannot compile it")
        self.assertEqual({d.code for d in program.errors_of(program.models[0])}, {"unsupported"})

    def counter(self, invariant: str) -> Program:
        source = COUNTER.replace("lambda s: s.n < 3", invariant)
        program = run(self, source + "m = Model(Counter, domains={int: [1]})\n")
        self.assertLessEqual(len(program.models), 1)
        return program

    def test_many_models_and_actions(self) -> None:
        actions = "".join(
            f"\n    def a{i}(self, k: bool) -> Annotated[None, Action()]:\n        self.n = {i}\n" for i in range(300)
        )
        models = "".join(f"m{i} = Model(Big, actions=['a{i}'])\n" for i in range(300))
        program = run(self, "@spec()\n@dataclass\nclass Big:\n    n: State[int] = 0\n" + actions + models, seconds=5)
        self.assertEqual(codes(program), [])
        self.assertEqual(len(program.models), 300)


COUNTER = """

@spec(small=Invariant(lambda s: s.n < 3))
@dataclass
class Counter:
    n: State[int] = 0

    def inc(self, k: int) -> Annotated[None, Action()]:
        self.n = k


"""

if __name__ == "__main__":
    unittest.main()
