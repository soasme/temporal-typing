"""What the front-end gives a checker: specifications, frames, domains and models, resolved."""

from __future__ import annotations

import ast
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from temporal_typing.frontend import Contract, Model, ModelValueRef, Program, Spec, SymmetrySet, TypeRef, load
from temporal_typing.frontend._load import TYPING_EXTENSIONS

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = load([ROOT / "examples"])


def read(source: str) -> Program:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.py"
        path.write_text(HEAD + textwrap.dedent(source), encoding="utf-8")
        return load([path])


def spec(program: Program, name: str) -> Spec:
    return next(s for s in program.specs if s.name == name)


def model(program: Program, name: str) -> Model:
    return next(m for m in program.models if m.name == name)


HEAD = """
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Annotated, Literal, Optional, Protocol
from temporal_typing import (
    Action, ActionInvariant, Constant, Ensures, Ghost, Init, Invariant, Model, ModelValue, Modifies,
    Property, Pure, Refines, Requires, State, Symmetry, Where, eventually, prime, spec,
)
"""


class Examples(unittest.TestCase):
    def test_every_example_reads_clean(self) -> None:
        self.assertEqual(EXAMPLES.diagnostics, ())
        self.assertEqual(len(EXAMPLES.models), 12)
        for m in EXAMPLES.models:
            self.assertIsNotNone(m.spec)
            self.assertEqual(EXAMPLES.errors_of(m), ())

    def test_die_hard_frames_from_predicates_and_from_bodies(self) -> None:
        declared, coded = spec(EXAMPLES, "DieHardSpec"), spec(EXAMPLES, "DieHard")
        self.assertTrue(declared.is_protocol)
        self.assertFalse(coded.is_protocol)
        for s in (declared, coded):
            self.assertEqual(s.actions["fill_small"].frame, ("small",))
            self.assertEqual(s.actions["pour_small_to_big"].frame, ("small", "big"))
        self.assertTrue(all(a.body is None and a.predicate is not None for a in declared.actions.values()))
        self.assertTrue(all(a.body is not None for a in coded.actions.values()))

    def test_bank_account_model(self) -> None:
        m = model(EXAMPLES, "small_account_model")
        self.assertEqual(dict(m.domains), {"deposit.amount": (1, 2, 3), "withdraw.amount": (1, 2, 3)})
        self.assertEqual(m.invariants, ("within_limit", "ledger_matches_balance", "ledger_append_only"))
        self.assertIsNotNone(m.state_constraint)
        s = spec(EXAMPLES, "BankAccount")
        self.assertEqual(s.actions["deposit"].frame, ("balance", "ledger"))
        self.assertEqual(s.variables["ledger"].role, "ghost")
        self.assertTrue(s.operators["available"].is_property)

    def test_model_values_and_symmetry(self) -> None:
        mutex = model(EXAMPLES, "mutex_model")
        procs = mutex.constants["procs"]
        assert isinstance(procs, frozenset)
        self.assertNotIsInstance(procs, SymmetrySet)
        self.assertTrue(all(isinstance(v, ModelValueRef) for v in procs))
        self.assertEqual({v.name for v in procs}, {"p1", "p2", "p3"})
        self.assertEqual({v.sort for v in procs}, {"mutex.Proc"})
        self.assertEqual(mutex.domains["acquire.p"], tuple(sorted(procs, key=repr)))
        self.assertEqual(model(EXAMPLES, "safety_model").symmetry, ("rms",))
        self.assertIsInstance(model(EXAMPLES, "safety_model").constants["rms"], SymmetrySet)
        self.assertEqual(model(EXAMPLES, "two_phase_model").symmetry, ())

    def test_refinement_mapping_maps_a_shared_constant_by_name(self) -> None:
        (r,) = spec(EXAMPLES, "RingBuffer").refinements.values()
        self.assertEqual(r.target, "bounded_queue.BoundedQueue")
        self.assertEqual(ast.unparse(r.mapping["capacity"]), "self.capacity")
        self.assertIn("self.buf", ast.unparse(r.mapping["items"]))

    def test_contracts(self) -> None:
        m = model(EXAMPLES, "search_model")
        self.assertIsInstance(m.spec, Contract)
        self.assertEqual(set(m.domains), {"xs", "target"})
        self.assertEqual(m.domains["target"], tuple(range(-2, 8)))
        self.assertEqual(m.actions, ())


class Frames(unittest.TestCase):
    PROGRAM = read(
        """
        @spec()
        @dataclass
        class F:
            a: State[int] = 0
            b: State[int] = 0
            log: Ghost[tuple[int, ...]] = ()

            def direct(self) -> Annotated[None, Action()]:
                self.a = 1

            def through_helper(self) -> Annotated[None, Action()]:
                self._reset()

            def _reset(self) -> None:
                self.b = 0

            def through_action(self) -> Annotated[None, Action()]:
                self.direct()

            def framed(self) -> Annotated[None, Action(), Modifies("b")]:
                self.a = 2

            def ghost(self) -> Annotated[None, Action(lambda s: prime(s.log) == s.log + (s.a,))]:
                self.a += 1

            def declared(self) -> Annotated[None, Action(lambda s: prime(s.b) == s.a)]: ...

            def via_operator(self) -> Annotated[None, Action(lambda s: prime(s.total()) == 0)]: ...

            def nothing(self) -> Annotated[None, Action()]:
                pass

            def total(self) -> Pure[int]:
                return self.a + self.b

        m = Model(F)
        """
    )

    def test_frames(self) -> None:
        self.assertEqual(self.PROGRAM.diagnostics, ())
        actions = spec(self.PROGRAM, "F").actions
        frames = {name: a.frame for name, a in actions.items()}
        self.assertEqual(
            frames,
            {
                "direct": ("a",),
                "through_helper": ("b",),
                "through_action": ("a",),
                "framed": ("b",),
                "ghost": ("a", "log"),
                "declared": ("b",),
                "via_operator": ("a", "b", "log"),
                "nothing": (),
            },
        )
        self.assertEqual(actions["framed"].modifies, ("b",))
        self.assertIsNone(actions["direct"].modifies)


class Inheritance(unittest.TestCase):
    PROGRAM = read(
        """
        @spec(init=Init(lambda s: s.n == 0), small=Invariant(lambda s: s.n < s.cap))
        class Base(Protocol):
            cap: Constant[int]
            n: State[int]

            def inc(self, k: int) -> Annotated[None, Requires(lambda s, k: k > 0), Action(lambda s, k: prime(s.n) == s.n + k)]: ...

        @spec(grows=ActionInvariant(lambda s: prime(s.n) >= s.n))
        @dataclass
        class Child(Base):
            cap: Constant[int] = 3
            n: State[int] = 0

            def inc(self, k: int) -> Annotated[None, Ensures(lambda s, k, result: prime(s.n) > s.n)]:
                self.n += k

        child = Model(Child, domains={int: [1, 2]})
        """
    )

    def test_an_override_keeps_the_base_clauses(self) -> None:
        self.assertEqual(self.PROGRAM.diagnostics, ())
        child = spec(self.PROGRAM, "Child")
        inc = child.actions["inc"]
        self.assertEqual(len(inc.requires), 1)
        self.assertEqual(len(inc.ensures), 1)
        self.assertIsNotNone(inc.predicate)
        self.assertIsNotNone(inc.body)
        self.assertEqual(list(child.clauses), ["init", "small", "grows"])
        self.assertTrue(child.constants["cap"].has_default)
        self.assertEqual(child.constants["cap"].default, 3)
        m = model(self.PROGRAM, "child")
        self.assertEqual(dict(m.constants), {"cap": 3})
        self.assertEqual(m.invariants, ("small", "grows"))


class Domains(unittest.TestCase):
    PROGRAM = read(
        """
        class Proc(ModelValue):
            pass

        class Color(Enum):
            RED = 1
            BLUE = 2

        Small = Annotated[int, Where(lambda n: 0 <= n < 3)]
        Big = Annotated[int, Where(lambda n: n > 100)]
        PROCS = frozenset({Proc("p2"), Proc("p1")})

        @spec()
        @dataclass
        class D:
            n: State[int] = 0

            def a(self, small: Small, big: Big, plain: int) -> Annotated[None, Action()]:
                self.n = small

            def b(self, who: Optional[Proc], flag: bool, c: Color, mode: Literal["x", "y"]) -> Annotated[None, Action()]:
                self.n = 0

        m = Model(D, domains={Small: range(3), int: [7, 7, 8], Proc: PROCS})
        only_b = replace(m, actions=["b"])
        """
    )

    def test_lookup_order(self) -> None:
        self.assertEqual(self.PROGRAM.errors, ())
        d = model(self.PROGRAM, "m").domains
        self.assertEqual(d["a.small"], (0, 1, 2))  # its alias, as written
        self.assertEqual(d["a.big"], (7, 8))  # the type under its Where, duplicates once
        self.assertEqual(d["a.plain"], (7, 8))
        self.assertEqual(d["b.who"], (ModelValueRef("case.Proc", "p1"), ModelValueRef("case.Proc", "p2"), None))
        self.assertEqual(d["b.flag"], (False, True))
        self.assertEqual(d["b.c"], (ModelValueRef("case.Color", "RED"), ModelValueRef("case.Color", "BLUE")))
        self.assertEqual(d["b.mode"], ("x", "y"))

    def test_a_replaced_model_narrows_its_domains(self) -> None:
        narrowed = model(self.PROGRAM, "only_b")
        self.assertEqual(narrowed.actions, ("b",))
        self.assertEqual({k.split(".")[0] for k in narrowed.domains}, {"b"})
        self.assertEqual(self.PROGRAM.warnings, ())

    def test_types_keep_their_where(self) -> None:
        a = spec(self.PROGRAM, "D").actions["a"]
        small = a.params[0].type
        self.assertEqual(small.bare(), TypeRef("int"))
        self.assertEqual(len(small.wheres), 1)
        self.assertEqual(small.aliases[0], "case.Small")


class Types(unittest.TestCase):
    """A type with a part that cannot be read is not read: it is never a smaller type."""

    def test_an_unread_part_unreads_the_whole(self) -> None:
        program = read("""
            @spec()
            @dataclass
            class C:
                pairs: State[tuple[int, Nowhere]] = (0, 0)
                items: State[frozenset[Nowhere]] = frozenset()
                either: State[int | Nowhere] = 0
        """)
        self.assertEqual(sorted(d.code for d in program.diagnostics), ["unknown-name"] * 3)
        self.assertEqual(spec(program, "C").variables, {})

    def test_a_literal_keeps_a_bool_and_an_int_of_one_value_apart(self) -> None:
        program = read("""
            @spec()
            @dataclass
            class L:
                c: Constant[Literal[1, 2]]
                n: State[int] = 0

                def put(self, k: Literal[0, False, 1, True]) -> Annotated[None, Action()]:
                    self.n = k

            m = Model(L, constants={"c": True})
        """)
        self.assertEqual([d.code for d in program.diagnostics], ["bad-domain"])
        values = model(program, "m").domains["put.k"]
        self.assertEqual([(type(v), v) for v in values], [(int, 0), (bool, False), (int, 1), (bool, True)])

    def test_every_type_reads_back_as_written(self) -> None:
        for t in spec(EXAMPLES, "TwoPhaseCommit").variables.values():
            self.assertTrue(str(t.type))


class TypingExtensions(unittest.TestCase):
    """typing_extensions is not a dependency: its names are vendored, and held to the installed module."""

    def test_the_vendored_names_are_the_installed_ones(self) -> None:
        try:
            import typing_extensions
        except ImportError:
            self.skipTest("typing_extensions is not installed")
        self.assertEqual(sorted(TYPING_EXTENSIONS), sorted(typing_extensions.__all__))


class Identity(unittest.TestCase):
    """A module is known by its name, as in Python: of two files of one name, the second is refused."""

    def test_two_files_of_one_name(self) -> None:
        sources = {
            "a": "LIMIT = 3\n\n@spec(small=Invariant(lambda s: s.n < LIMIT))",
            "b": "def bound(n: int) -> bool:\n    return n < 5\n\n@spec(small=Invariant(lambda s: bound(s.n)))",
        }
        with tempfile.TemporaryDirectory() as tmp:
            paths: list[Path] = []
            for where, head in sources.items():
                (Path(tmp) / where).mkdir()
                body = f"{head}\n@dataclass\nclass C:\n    n: State[int] = 0\n\n    def inc(self) -> Annotated[None, Action()]:\n        self.n += 1\n\nm = Model(C)\n"
                (Path(tmp) / where / "spec.py").write_text(HEAD + body, encoding="utf-8")
                paths.append((Path(tmp) / where / "spec.py").resolve())
            for first, second in (paths, paths[::-1]):
                program = load([first, second])
                [refused] = program.diagnostics
                self.assertEqual(
                    (refused.code, refused.location.path, refused.location.line), ("duplicate-module", str(second), 1)
                )
                [m] = program.models
                self.assertEqual((m.location.path, m.qualname), (str(first), "spec.m"))
                self.assertEqual(program.diagnostics_of(m), ())


@unittest.skipIf(sys.version_info < (3, 15), "unpacking in a comprehension is Python 3.15's")
class Unpacking(unittest.TestCase):
    PROGRAM = read(
        """
        PAIRS = ((1, 2), (3,))
        MAPS = ({1: "a"}, {2: "b"})

        @spec(seen=Invariant(lambda s: s.n in {*p for p in PAIRS}))
        @dataclass
        class U:
            n: State[int] = 1
            names: State[dict[int, str]] = field(default_factory=dict)

            def step(self, k: int) -> Annotated[None, Action()]:
                self.n = [*p for p in PAIRS][k]
                self.names = {**m for m in MAPS}

        m = Model(U, constants={}, domains={int: [*p for p in PAIRS]})
        """
    )

    def test_values_and_bodies(self) -> None:
        self.assertEqual(self.PROGRAM.diagnostics, ())
        self.assertEqual(model(self.PROGRAM, "m").domains["step.k"], (1, 2, 3))


class Contracts(unittest.TestCase):
    PROGRAM = read(
        """
        from temporal_typing import Opaque

        def double(x: int) -> Annotated[int, Ensures(lambda x, result: result == 2 * x)]:
            return 2 * x

        def roll() -> Annotated[int, Opaque(), Ensures(lambda result: result > 0)]:
            try:
                return 1
            except ValueError:
                return 2

        @spec()
        @dataclass
        class S:
            n: State[int] = 0

            def step(self) -> Annotated[None, Action()]:
                self.n = double(self.n) % 3

            def jump(self) -> Annotated[None, Action()]:
                self._set()

            def _set(self) -> None:
                self.n = roll() % 3

        named = Model(S, domains={int: range(3)}, by_contract=[double])
        stepping = Model(S, actions=["step"])
        """
    )

    def test_by_contract_gives_each_function_its_domains(self) -> None:
        self.assertEqual(self.PROGRAM.diagnostics, ())
        calls = model(self.PROGRAM, "named").by_contract
        self.assertEqual([(c.contract.name, c.contract.opaque) for c in calls], [("double", False), ("roll", True)])
        self.assertEqual(dict(calls[0].domains), {"x": (0, 1, 2), "return": (0, 1, 2)})
        self.assertEqual(dict(calls[1].domains), {"return": (0, 1, 2)})

    def test_an_action_calls_an_opaque_function_through_the_methods_it_calls(self) -> None:
        s = spec(self.PROGRAM, "S")
        self.assertEqual([c.name for c in s.actions["jump"].opaque_calls], ["roll"])
        self.assertEqual(s.actions["step"].opaque_calls, ())
        self.assertEqual(model(self.PROGRAM, "stepping").by_contract, ())


if __name__ == "__main__":
    unittest.main()
