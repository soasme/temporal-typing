"""temporal_typing.testing: a specification run as a Hypothesis state machine, each step checked."""

from __future__ import annotations

import importlib.util
import io
import math
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Any
from unittest import mock

from test_docs import ROOT, blocks
from test_examples import EXAMPLES, expected, load

try:
    from hypothesis import HealthCheck, Phase, Verbosity, settings
    from hypothesis import strategies as st
    from hypothesis.stateful import run_state_machine_as_test
except ImportError:  # the tests run without the dev dependencies too
    raise unittest.SkipTest("Hypothesis is not installed") from None

from temporal_typing import (
    Action,
    ActionInvariant,
    Ensures,
    Init,
    Invariant,
    Model,
    Modifies,
    Opaque,
    Requires,
    State,
    Where,
    implies,
    prime,
    spec,
    unchanged,
)
from temporal_typing.frontend import load as read
from temporal_typing.testing import machine

QUICK = settings(
    max_examples=60,
    stateful_step_count=20,
    deadline=None,
    derandomize=True,
    database=None,
    verbosity=Verbosity.quiet,
    phases=[Phase.generate, Phase.shrink],
    suppress_health_check=[HealthCheck.too_slow],
)


def run(model: Any, **kwargs: Any) -> None:
    run_state_machine_as_test(machine(model, **kwargs), settings=QUICK)


def passes(case: type[unittest.TestCase]) -> bool:
    """Whether the test case ``machine(...).TestCase`` passes, run as unittest runs it."""
    setattr(case, "settings", QUICK)  # noqa: B010 -- Hypothesis reads it from the class
    result = unittest.TextTestRunner(stream=io.StringIO()).run(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    return result.wasSuccessful() and result.testsRun == 1


Positive = Annotated[int, Where(lambda x: x > 0, "positive")]
Small = Annotated[int, Where(lambda x: x <= 5, "at most five")]


@spec(
    init=Init(lambda s: s.x == 0 and s.y in range(0, 3)),
    below=Invariant(lambda s: s.x < 50),
    grows=ActionInvariant(lambda s: implies(prime(s.x) != 0, prime(s.x) >= s.x)),
)
@dataclass
class Counter:
    x: State[int]
    y: State[Small]

    def bump(
        self, n: Positive
    ) -> Annotated[
        Positive,
        Requires(lambda s, n: s.x + n < 40),
        Action(lambda s, n: prime(s.x) == s.x + n and unchanged(s.y)),
        Ensures(lambda s, n, result: result == prime(s.x), "the new count"),
        Modifies("x"),
    ]:
        self.x += n
        return self.x

    def reset(self) -> Annotated[None, Action(lambda s: prime(s.x) == 0), Modifies("x")]:
        self.x = 0


counter = Model(Counter, domains={Positive: range(1, 4)})


class TheExamples(unittest.TestCase):
    def test_every_example_that_passes_passes(self) -> None:
        for path in sorted(EXAMPLES.glob("*.py")):
            module = load(path.stem)
            for name, verdict in expected(module).items():
                model = getattr(module, name)
                if verdict == "PASS" and isinstance(model.spec, type):
                    with self.subTest(f"{path.stem}.{name}"):
                        run(model)

    def test_a_contract_is_not_a_machine(self) -> None:
        with self.assertRaisesRegex(TypeError, "a model of a specification class"):
            machine(load("contracts").clamp_model)

    def test_the_guide_s_property_tests_pass(self) -> None:
        source = "\n".join(b.strip("\n") for b in blocks(ROOT / "docs" / "guide.md", "python"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "guide.py"
            path.write_text("from __future__ import annotations\n" + source, encoding="utf-8")
            spec = importlib.util.spec_from_file_location("guide", path)
            assert spec is not None and spec.loader is not None
            guide = importlib.util.module_from_spec(spec)
            with mock.patch.dict(sys.modules, {"guide": guide}):
                spec.loader.exec_module(guide)
                cases = {name: case for name, case in vars(guide).items() if name.startswith("Test")}
                self.assertEqual(set(cases), {"TestMutex", "TestTally"})
                for name, case in cases.items():
                    with self.subTest(name):
                        self.assertTrue(passes(case))

    def test_one_line_makes_a_test_case(self) -> None:
        self.assertTrue(passes(machine(load("hour_clock").hour_clock_model).TestCase))


class PlantedBugs(unittest.TestCase):
    """Each bug is found, and the failure names the clause it breaks."""

    def caught(self, cls: type, clause: str) -> str:
        with self.assertRaises(AssertionError) as raised:
            run(replace(counter, spec=cls))
        message = str(raised.exception)
        self.assertTrue(message.startswith(clause), message)
        return message

    def test_the_specification_passes(self) -> None:
        run(counter)

    def test_a_body_that_does_not_do_what_its_action_says(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n + 1
                return self.x

        message = self.caught(Bug, "Action of bump does not hold after bump(n=1)")
        self.assertIn("before: x=0, y=0\n  after:  x=2, y=0", message)

    def test_a_wrong_result(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n
                return n

        self.caught(Bug, "Ensures 'the new count' of bump does not hold")

    def test_a_change_outside_the_frame(self) -> None:
        class Bug(Counter):
            def reset(self) -> Any:
                self.x = 0
                self.y = 1

        self.caught(Bug, "Modifies of reset does not hold: it changes y")

    def test_a_variable_out_of_its_type(self) -> None:
        class Bug(Counter):
            def spill(self) -> Annotated[None, Action()]:
                self.y = 6

        self.caught(Bug, "Where 'at most five' of variable y does not hold after spill()")

    def test_a_broken_invariant(self) -> None:
        class Bug(Counter):
            def leap(self) -> Annotated[None, Requires(lambda s: s.x > 3), Action()]:
                self.x = 60

        self.caught(Bug, "Invariant 'below' does not hold after leap()")

    def test_a_broken_action_invariant(self) -> None:
        class Bug(Counter):
            def back(self) -> Annotated[None, Requires(lambda s: s.x > 1), Action()]:
                self.x -= 1

        self.caught(Bug, "ActionInvariant 'grows' does not hold after back()")

    def test_a_body_that_fails(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n
                return [self.x][n]

        self.caught(Bug, "bump's body raised IndexError: list index out of range at line")

    def test_an_assertion_that_fails(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                assert n < 3
                self.x += n
                return self.x

        self.caught(Bug, "bump's body raised AssertionError at line")

    def test_a_predicate_may_close_over_a_local(self) -> None:
        def capped(limit: int) -> type:
            @spec(capped=ActionInvariant(lambda s: prime(s.x) - s.x <= limit))
            class Capped(Counter):
                pass

            return Capped

        run(replace(counter, spec=capped(3)))
        self.caught(capped(2), "ActionInvariant 'capped' does not hold after bump(n=3)")


class Raising(unittest.TestCase):
    def test_a_raise_means_no_step_not_a_failure(self) -> None:
        taken = []

        class Picky(Counter):
            def bump(self, n: Any) -> Any:
                if n == 2:
                    raise ValueError("no twos")
                taken.append(n)
                self.x += n
                return self.x

        run(replace(counter, spec=Picky))
        self.assertTrue(taken)
        self.assertNotIn(2, taken)

    def test_a_raise_after_a_change_is_a_failure(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n
                if n == 2:
                    raise ValueError("no twos")
                return self.x

        with self.assertRaises(AssertionError) as raised:
            run(replace(counter, spec=Bug))
        message = str(raised.exception)
        self.assertTrue(message.startswith("a refused call changed x: bump raised ValueError: no twos at line"), message)
        self.assertIn("in bump(n=2)\n  before: x=0, y=0", message)


class BeyondTheModel(unittest.TestCase):
    def test_wider_domains_reach_a_bug_the_model_cannot(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n if n < 4 else n + 1
                return self.x

        run(replace(counter, spec=Bug))
        with self.assertRaisesRegex(AssertionError, "Action of bump does not hold"):
            run(replace(counter, spec=Bug), domains={Positive: st.integers()})

    def test_a_where_narrows_a_strategy(self) -> None:
        seen = []

        class Seen(Counter):
            def bump(self, n: Any) -> Any:
                seen.append(n)
                return super().bump(n)

        run(replace(counter, spec=Seen), domains={int: st.integers(-5, 5)})  # through Positive's int
        self.assertTrue(seen)
        self.assertTrue(all(n > 0 for n in seen))


Celsius = Annotated[float, Where(lambda t: -50.0 <= t <= 50.0)]


@spec(
    init=Init(lambda s: s.target == 20.0 and s.heating is False),
    heats_when_cold=Invariant(lambda s: implies(s.heating, s.target > 18.5)),
)
@dataclass
class Thermostat:
    target: State[Celsius]
    heating: State[bool]

    def set(self, t: Celsius) -> Annotated[None, Action(lambda s, t: prime(s.target) == t), Modifies("target", "heating")]:
        self.target = t
        self.heating = self.heating and t > 18.5

    def toggle(self) -> Annotated[None, Requires(lambda s: s.target > 18.5), Action()]:
        self.heating = not self.heating


thermostat = Model(Thermostat, domains={float: (15.0, 18.5, 21.25)})


class Unsupported(unittest.TestCase):
    def test_a_specification_a_checker_refuses_still_runs(self) -> None:
        program = read([__file__])
        model = next(m for m in program.models if m.name == "thermostat")
        self.assertIn("unsupported", {d.code for d in program.errors_of(model)})
        run(thermostat)
        run(thermostat, domains={float: st.floats(-60, 60)})


class Hypothesis(unittest.TestCase):
    def test_importing_the_module_does_not_import_hypothesis(self) -> None:
        code = "import sys, temporal_typing.testing; print('hypothesis' in sys.modules)"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=Path(__file__).parent)
        self.assertEqual(out.stdout.strip(), "False")

    def test_without_hypothesis_machine_says_what_to_install(self) -> None:
        with mock.patch.dict(sys.modules, {"hypothesis": None, "hypothesis.stateful": None}):
            with self.assertRaisesRegex(ImportError, r"temporal-typing\[testing\]"):
                machine(counter)


def halve(n: int) -> Annotated[int, Opaque(), Ensures(lambda n, result: 0 <= result <= n, "a half of n")]:
    return n // 2


def halve_badly(n: int) -> Annotated[int, Opaque(), Ensures(lambda n, result: 0 <= result <= n, "a half of n")]:
    return n - 3  # below zero for a small n: the contract a checker trusts is false


@spec(init=Init(lambda s: s.n == 8))
@dataclass
class Halving:
    n: State[int]

    def step(self) -> Annotated[None, Action()]:
        self.n = halve(self.n)


@spec(init=Init(lambda s: s.n == 8))
@dataclass
class HalvingBadly:
    n: State[int]

    def step(self) -> Annotated[None, Action()]:
        self.n = halve_badly(self.n)


def root(n: int) -> Annotated[int, Opaque(math.isqrt), Ensures(lambda n, result: result * result <= n, "a root of n")]:
    """The contract of math.isqrt."""
    raise NotImplementedError


def root_wrongly(n: int) -> Annotated[int, Opaque(math.factorial), Ensures(lambda n, result: result <= n, "at most n")]:
    """A contract math.factorial breaks."""
    raise NotImplementedError


@spec(init=Init(lambda s: s.n == 9))
@dataclass
class Rooting:
    n: State[int]

    def step(self) -> Annotated[None, Action()]:
        self.n = math.isqrt(self.n)


@spec(init=Init(lambda s: s.n == 3))
@dataclass
class Growing:
    n: State[int]

    def step(self) -> Annotated[None, Action()]:
        self.n = math.factorial(self.n)


class OpaqueFunctions(unittest.TestCase):
    """A checker trusts an opaque function's contract; a property test checks it on each call."""

    def test_an_opaque_function_that_keeps_its_contract_passes(self) -> None:
        run(Model(Halving))

    def test_an_opaque_function_that_breaks_its_contract_fails_naming_it(self) -> None:
        with self.assertRaisesRegex(AssertionError, r"a half of n[\s\S]*halve_badly\(n=2\)|halve_badly\(n=2\)[\s\S]*a half of n"):
            run(Model(HalvingBadly))

    def test_a_contract_of_a_function_of_another_module_is_checked_on_each_call(self) -> None:
        run(Model(Rooting))
        real = math.factorial
        with self.assertRaisesRegex(AssertionError, r"at most n[\s\S]*root_wrongly\(n=3\)|root_wrongly\(n=3\)[\s\S]*at most n"):
            run(Model(Growing))
        self.assertIs(math.factorial, real)

    def test_after_a_step_the_opaque_function_is_itself_again(self) -> None:
        code = halve_badly.__code__
        with self.assertRaises(AssertionError):
            run(Model(HalvingBadly))
        self.assertIs(halve_badly.__code__, code)


if __name__ == "__main__":
    unittest.main()
