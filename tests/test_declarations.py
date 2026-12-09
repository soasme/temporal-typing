"""The declarations at run time: what each accepts, refuses, compares and prints."""

from __future__ import annotations

import ast
import copy
import dataclasses
import pickle
import sys
import unittest
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Generic, Protocol, TypeVar, cast, get_args, get_type_hints, runtime_checkable

import temporal_typing
from temporal_typing import (
    Action,
    ActionInvariant,
    Assume,
    Constant,
    Ensures,
    Fairness,
    Ghost,
    Init,
    Invariant,
    Model,
    ModelValue,
    Modifies,
    Property,
    Pure,
    Refines,
    Requires,
    Role,
    State,
    Symmetry,
    Where,
    clauses_of,
    spec,
)

T = TypeVar("T")
CLASS_CLAUSES = (Assume, Init, Invariant, ActionInvariant, Property, Fairness)
PREDICATE_CLAUSES = (*CLASS_CLAUSES, Where, Requires, Ensures)


def never(*args: object) -> bool:
    raise AssertionError("a predicate ran")


class Proc(ModelValue):
    pass


class Node(ModelValue):
    pass


class TestRoles(unittest.TestCase):
    def test_each_role_is_annotated_metadata(self) -> None:
        for alias, role in ((Constant, Role.CONSTANT), (State, Role.STATE), (Ghost, Role.GHOST), (Pure, Role.PURE)):
            self.assertEqual(get_args(alias[int]), (int, role))

    def test_a_refined_type_flattens_into_one_annotated(self) -> None:
        positive = Where(lambda x: x > 0)
        Positive = Annotated[int, positive]
        self.assertEqual(get_args(State[Positive]), (int, positive, Role.STATE))

    def test_roles_keep_the_type_for_type_checkers(self) -> None:
        @dataclass
        class Box(Generic[T]):
            value: State[T]
            size: Constant[int] = 1

        hints = get_type_hints(Box, include_extras=True)
        self.assertIs(get_args(hints["value"])[1], Role.STATE)
        self.assertEqual(Box(3).value, 3)

    def test_role_repr(self) -> None:
        self.assertEqual(repr(Role.GHOST), "Role.GHOST")


class TestClauses(unittest.TestCase):
    def test_predicates_never_run(self) -> None:
        for kind in PREDICATE_CLAUSES:
            clause = kind(never, "why")
            self.assertIs(clause.predicate, never)
            self.assertEqual(clause.description, "why")
        self.assertIs(Action(never).predicate, never)

    def test_a_clause_takes_a_callable(self) -> None:
        for kind in PREDICATE_CLAUSES:
            k: Any = kind
            with self.assertRaisesRegex(TypeError, kind.__name__):
                k(True)
            with self.assertRaisesRegex(TypeError, "description"):
                k(never, 3)
        action: Any = Action
        with self.assertRaisesRegex(TypeError, "Action"):
            action("x == 1")
        with self.assertRaisesRegex(TypeError, "description"):
            action(never, 3)

    def test_a_named_function_is_a_predicate(self) -> None:
        def non_negative(s: object) -> bool:
            return True

        self.assertIs(Invariant(non_negative).predicate, non_negative)

    def test_clauses_are_frozen_values(self) -> None:
        clause = Invariant(never)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            cast(Any, clause).predicate = never
        self.assertEqual(Invariant(never), Invariant(never))
        self.assertNotEqual(Invariant(never), Init(never))
        self.assertEqual(hash(Requires(never, "a")), hash(Requires(never, "a")))
        self.assertEqual(Action(), Action())

    def test_reprs(self) -> None:
        self.assertEqual(repr(Init(never)), f"Init({never!r})")
        self.assertEqual(repr(Ensures(never, "ok")), f"Ensures({never!r}, 'ok')")
        self.assertEqual(repr(Action()), "Action()")
        self.assertEqual(repr(Action(never)), f"Action({never!r})")
        self.assertEqual(repr(Action(description="body")), "Action(description='body')")
        self.assertEqual(repr(Modifies()), "Modifies()")
        self.assertEqual(repr(Modifies("a", "b")), "Modifies('a', 'b')")
        self.assertEqual(repr(Refines()), "Refines()")
        self.assertEqual(repr(Refines(a=1, b=(2,))), "Refines(a=1, b=(2,))")

    def test_modifies_takes_distinct_names(self) -> None:
        self.assertEqual(Modifies("a", "b").variables, ("a", "b"))
        self.assertEqual(Modifies().variables, ())
        for bad in (("a", "a"), ("a b",), ("",), (3,), ("s.x",)):
            with self.assertRaises(TypeError):
                cast(Any, Modifies)(*bad)

    def test_refines_is_a_frozen_mapping(self) -> None:
        r: Refines[object] = Refines(items=(1, 2), capacity=3)
        self.assertEqual(dict(r.mapping), {"items": (1, 2), "capacity": 3})
        with self.assertRaises(TypeError):
            cast(Any, r.mapping)["items"] = ()
        self.assertEqual(r, Refines(capacity=3, items=(1, 2)))
        self.assertNotEqual(r, Refines(items=(1, 2)))
        self.assertEqual(hash(r), hash(Refines(capacity=3, items=(1, 2))))
        self.assertEqual(pickle.loads(pickle.dumps(r)), r)
        self.assertEqual(copy.deepcopy(r), r)
        self.assertEqual(Refines(d={1: [2]}).mapping["d"], {1: [2]})  # unhashable values are fine

    def test_clauses_pickle_with_named_predicates(self) -> None:
        for clause in (Invariant(never, "x"), Action(never), Action(), Modifies("a"), Where(never)):
            self.assertEqual(pickle.loads(pickle.dumps(clause)), clause)


class TestSpec(unittest.TestCase):
    def test_spec_attaches_its_clauses_and_returns_the_class(self) -> None:
        init, small = Init(never), Invariant(never)

        @spec(init=init, small=small)
        class Counter:
            x: State[int]

        self.assertEqual(dict(clauses_of(Counter)), {"init": init, "small": small})
        self.assertEqual(list(clauses_of(Counter)), ["init", "small"])
        with self.assertRaises(TypeError):
            cast(Any, clauses_of(Counter))["x"] = init
        self.assertNotIn("__temporal__", vars(Counter))
        self.assertEqual(dict(clauses_of(int)), {})

    def test_spec_takes_class_clauses_only(self) -> None:
        bad: object
        for bad in (Requires(never), Ensures(never), Where(never), Action(), Modifies(), Refines(), never, None):
            with self.assertRaisesRegex(TypeError, "spec\\(bad="):
                cast(Any, spec)(bad=bad)

    def test_every_class_clause_is_accepted(self) -> None:
        @spec(**{kind.__name__.lower(): kind(never) for kind in CLASS_CLAUSES})
        class All:
            pass

        self.assertEqual(len(clauses_of(All)), len(CLASS_CLAUSES))

    def test_spec_decorates_classes_only_once(self) -> None:
        with self.assertRaisesRegex(TypeError, "decorates a class"):
            cast(Any, spec())(lambda: None)
        with self.assertRaisesRegex(TypeError, "twice"):

            @spec()
            @spec()
            class Twice:
                pass

    def test_a_subclass_has_its_own_spec(self) -> None:
        @spec(a=Init(never))
        class Base:
            pass

        @spec(b=Init(never))
        class Sub(Base):
            pass

        self.assertEqual(list(clauses_of(Sub)), ["b"])
        self.assertEqual(list(clauses_of(Base)), ["a"])

    def test_spec_leaves_a_protocol_structural(self) -> None:
        @spec(init=Init(never), small=Invariant(never))
        @runtime_checkable
        class Counter(Protocol):
            x: State[int]

            def inc(self) -> Annotated[None, Action(never)]: ...

        class Impl:
            x = 0

            def inc(self) -> None:
                self.x += 1

        self.assertIsInstance(Impl(), Counter)
        self.assertEqual(list(clauses_of(Counter)), ["init", "small"])

    def test_spec_works_with_dataclasses_in_either_order(self) -> None:
        @spec(i=Init(never))
        @dataclass
        class A:
            x: State[int] = 0

        @dataclass
        @spec(i=Init(never))
        class B:
            x: State[int] = 0

        self.assertEqual((A().x, B(2).x), (0, 2))
        self.assertEqual([f.name for f in dataclasses.fields(B)], ["x"])

    def test_spec_with_slots_dataclass_keeps_the_clauses(self) -> None:
        @spec(i=Init(never))
        @dataclass(slots=True)
        class S:
            x: State[int] = 0

        self.assertIn("i", clauses_of(S))
        self.assertEqual(S().x, 0)


class TestPrimitives(unittest.TestCase):
    def test_every_primitive_refuses_to_run(self) -> None:
        calls: dict[str, Callable[[], object]] = {
            "implies": lambda: temporal_typing.implies(True, False),
            "choose": lambda: temporal_typing.choose({1}),
            "prime": lambda: temporal_typing.prime(1),
            "unchanged": lambda: temporal_typing.unchanged(1, 2),
            "enabled": lambda: temporal_typing.enabled(None),
            "always": lambda: temporal_typing.always(True),
            "eventually": lambda: temporal_typing.eventually(True),
            "leads_to": lambda: temporal_typing.leads_to(True, True),
            "weak_fairness": lambda: temporal_typing.weak_fairness(None, on=1),
            "strong_fairness": lambda: temporal_typing.strong_fairness(None),
        }
        for name, call in calls.items():
            with self.assertRaisesRegex(NotImplementedError, f"^{name}\\(\\)"):
                call()


class TestModelValues(unittest.TestCase):
    def test_equal_by_sort_and_name(self) -> None:
        self.assertEqual(Proc("a"), Proc("a"))
        self.assertNotEqual(Proc("a"), Proc("b"))
        self.assertNotEqual(Proc("a"), Node("a"))
        self.assertNotEqual(Proc("a"), ModelValue("a"))
        self.assertNotEqual(Proc("a"), "a")
        self.assertEqual(len({Proc("a"), Proc("a"), Node("a")}), 2)

    def test_unordered(self) -> None:
        with self.assertRaises(TypeError):
            _ = cast(Any, Proc("a")) < Proc("b")

    def test_name_is_an_identifier(self) -> None:
        for bad in ("", "a b", "1a", 3, None):
            with self.assertRaises(TypeError):
                cast(Any, Proc)(bad)

    def test_str_repr_pickle_copy(self) -> None:
        p = Proc("p1")
        self.assertEqual((str(p), repr(p)), ("p1", "Proc('p1')"))
        self.assertEqual(pickle.loads(pickle.dumps(p)), p)
        self.assertEqual(copy.copy(p), p)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            cast(Any, p).name = "q"


class TestSymmetry(unittest.TestCase):
    def test_a_frozenset_of_model_values(self) -> None:
        s = Symmetry({Proc("a"), Proc("b")})
        self.assertIsInstance(s, frozenset)
        self.assertEqual(s, frozenset({Proc("a"), Proc("b")}))
        self.assertEqual(Symmetry(), frozenset())
        self.assertEqual(Symmetry(iter([Proc("a")])), {Proc("a")})

    def test_holds_model_values_only(self) -> None:
        for bad in ({1, 2}, {"a"}, {Proc("a"), None}):
            with self.assertRaisesRegex(TypeError, "model values"):
                Symmetry(bad)

    def test_reprs_are_stable(self) -> None:
        self.assertEqual(repr(Symmetry()), "Symmetry()")
        self.assertEqual(repr(Symmetry({Proc("b"), Proc("a")})), "Symmetry({Proc('a'), Proc('b')})")

    def test_pickle_keeps_the_type(self) -> None:
        s = Symmetry({Proc("a")})
        back = pickle.loads(pickle.dumps(s))
        self.assertIs(type(back), Symmetry)
        self.assertEqual(back, s)
        self.assertIs(type(copy.deepcopy(s)), Symmetry)

    def test_set_operations_give_frozensets(self) -> None:
        s = Symmetry({Proc("a")}) | {Proc("b")}
        self.assertEqual(s, {Proc("a"), Proc("b")})


class TestModel(unittest.TestCase):
    def test_defaults(self) -> None:
        m = Model(int)
        self.assertEqual((dict(m.constants), dict(m.domains)), ({}, {}))
        self.assertEqual((m.actions, m.invariants, m.properties), (None, None, None))
        self.assertIsNone(m.state_constraint)
        self.assertTrue(m.check_deadlock)
        self.assertEqual(repr(m), "Model(<class 'int'>)")

    def test_spec_is_the_only_positional_field(self) -> None:
        with self.assertRaises(TypeError):
            cast(Any, Model)(int, {"a": 1})

    def test_keeps_its_own_copies(self) -> None:
        constants: dict[str, object] = {"n": 1}
        domains: dict[object, Iterable[object]] = {int: range(3)}
        invariants = ["a"]
        m = Model(int, constants=constants, domains=domains, invariants=invariants)
        constants["n"] = 2
        domains[str] = ["x"]
        invariants.append("b")
        self.assertEqual(dict(m.constants), {"n": 1})
        self.assertEqual(list(m.domains), [int])
        self.assertEqual(m.invariants, ("a",))
        with self.assertRaises(TypeError):
            cast(Any, m.constants)["n"] = 3

    def test_refuses_what_a_checker_could_not_use(self) -> None:
        bad: list[dict[str, Any]] = [
            {"constants": [("n", 1)]},
            {"constants": {1: 1}},
            {"domains": {"deposit.amount": range(3)}},
            {"domains": {int: 3}},
            {"domains": {str: "abc"}},
            {"domains": [int]},
            {"invariants": "inv"},
            {"actions": [1]},
            {"properties": ("p", None)},
            {"state_constraint": True},
            {"action_constraint": "x"},
            {"check_deadlock": 0},
            {"by_contract": "f"},
            {"by_contract": [abs, 1]},
        ]
        for kwargs in bad:
            with self.assertRaises(TypeError, msg=str(kwargs)):
                Model(int, **kwargs)

    def test_domains_by_type(self) -> None:
        Positive = Annotated[int, Where(lambda x: x > 0)]
        m = Model(int, domains={Positive: range(1, 4), T: frozenset({Proc("a")}), Proc: Symmetry({Proc("a")})})
        self.assertEqual(len(m.domains), 3)
        self.assertEqual(list(m.domains[Positive]), [1, 2, 3])

    def test_empty_selections_are_kept(self) -> None:
        m = Model(int, properties=(), invariants=[])
        self.assertEqual((m.properties, m.invariants), ((), ()))
        self.assertIn("properties=()", repr(m))

    def test_replace_validates_again(self) -> None:
        m = Model(int, constants={"n": 1})
        self.assertFalse(dataclasses.replace(m, check_deadlock=False).check_deadlock)
        with self.assertRaises(TypeError):
            dataclasses.replace(m, invariants="x")

    def test_repr_lists_what_is_set(self) -> None:
        m = Model(int, constants={"n": 1}, invariants=["a"], check_deadlock=False)
        self.assertEqual(repr(m), "Model(<class 'int'>, constants={'n': 1}, invariants=('a',), check_deadlock=False)")

    def test_by_contract_is_a_tuple_of_functions(self) -> None:
        m = Model(int, by_contract=[abs])
        self.assertEqual(m.by_contract, (abs,))
        self.assertEqual(repr(m), "Model(<class 'int'>, by_contract=(<built-in function abs>,))")


class TestPackage(unittest.TestCase):
    def test_exports_are_sorted_and_present(self) -> None:
        names = temporal_typing.__all__
        self.assertEqual(names, sorted(names))
        for name in names:
            self.assertTrue(hasattr(temporal_typing, name), name)

    def test_the_declarations_need_only_the_standard_library(self) -> None:
        source = Path(temporal_typing.__file__).read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                self.assertIn(name.split(".")[0], {*sys.stdlib_module_names, "__future__"}, name)

    def test_version(self) -> None:
        self.assertRegex(temporal_typing.__version__, r"^\d+\.\d+\.\d+")

    def test_optional_and_union_types_keep_their_metadata(self) -> None:
        @dataclass
        class C:
            holder: State[Proc | None] = None

        hint = get_type_hints(C, include_extras=True)["holder"]
        self.assertEqual(get_args(hint)[1], Role.STATE)


if __name__ == "__main__":
    unittest.main()
