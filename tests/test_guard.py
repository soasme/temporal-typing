"""temporal_typing.guard: the clauses checked on real calls, inside a with block only."""

from __future__ import annotations

import math
import subprocess
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from test_examples import EXAMPLES, expected, load

from temporal_typing import (
    Action,
    ActionInvariant,
    Ensures,
    Ghost,
    Init,
    Invariant,
    Model,
    Modifies,
    Opaque,
    Requires,
    State,
    Where,
    enabled,
    implies,
    prime,
    spec,
    unchanged,
)
from temporal_typing.guard import GuardError, guard

Positive = Annotated[int, Where(lambda x: x > 0, "positive")]
Small = Annotated[int, Where(lambda x: x <= 5, "at most five")]


@spec(
    init=Init(lambda s: s.x == 0 and s.y in range(0, 3)),
    below=Invariant(lambda s: s.x < 50),
    grows=ActionInvariant(lambda s: implies(prime(s.x) != 0, prime(s.x) >= s.x)),
)
@dataclass
class Counter:
    x: State[int] = 0
    y: State[Small] = 0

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


def halve(n: int) -> Annotated[int, Requires(lambda n: n % 2 == 0, "even"), Ensures(lambda n, result: result * 2 == n)]:
    return n // 2


def isqrt(
    n: int,
) -> Annotated[int, Opaque(math.isqrt), Requires(lambda n: n >= 0), Ensures(lambda n, result: result * result <= n)]:
    """The contract of math.isqrt."""
    raise NotImplementedError


def isqrt_wrong(n: int) -> Annotated[int, Opaque(math.isqrt), Ensures(lambda n, result: result == n, "itself")]:
    """A contract math.isqrt breaks."""
    raise NotImplementedError


def caught(test: unittest.TestCase, clause: str, target: Any, call: Any) -> str:
    """The GuardError ``call()`` raises with ``target`` guarded, which starts with ``clause``."""
    with test.assertRaises(GuardError) as raised, guard(target):
        call()
    message = str(raised.exception)
    test.assertTrue(message.startswith(clause), message)
    return message


class TheExamples(unittest.TestCase):
    def test_the_example_classes_pass_under_the_guard(self) -> None:
        try:
            from hypothesis import HealthCheck, Verbosity, settings
            from hypothesis.stateful import run_state_machine_as_test
        except ImportError:  # the tests run without the dev dependencies too
            self.skipTest("Hypothesis is not installed")
        from temporal_typing.testing import machine

        quick = settings(max_examples=30, stateful_step_count=15, deadline=None, derandomize=True, database=None)
        quick = settings(quick, verbosity=Verbosity.quiet, suppress_health_check=[HealthCheck.too_slow])
        guarded = 0
        for path in sorted(EXAMPLES.glob("*.py")):
            module = load(path.stem)
            for name, verdict in expected(module).items():
                model = getattr(module, name)
                if verdict == "PASS" and isinstance(model.spec, type) and any(a.has_body for a in _actions(model.spec)):
                    guarded += 1
                    with self.subTest(f"{path.stem}.{name}"), guard(model.spec):
                        run_state_machine_as_test(machine(model), settings=quick)
        self.assertGreaterEqual(guarded, 4)

    def test_the_example_contracts_pass_under_the_guard(self) -> None:
        c = load("contracts")
        with guard(c):
            for n in range(200):
                c.integer_sqrt(n)
            for xs in ((), (1,), (1, 3), (1, 3, 5), (2, 2, 4), (-1, 0, 0, 7)):
                for target in range(-2, 8):
                    c.binary_search(xs, target)
            for v in range(-3, 4):
                for lo in range(-3, 4):
                    for hi in range(lo, 4):
                        c.clamp(v, lo, hi)
            with self.assertRaisesRegex(GuardError, r"^Requires 'a non-empty interval' of clamp does not hold before clamp"):
                c.clamp(0, 2, 1)
            with self.assertRaisesRegex(GuardError, r"^Where 'non-negative' of integer_sqrt's parameter n does not hold"):
                c.integer_sqrt(-1)

    def test_the_examples_own_tests_pass_under_the_guard(self) -> None:
        bank = load("bank_account")
        with guard(bank):
            account = bank.BankAccount("alice", credit_limit=2)
            account.deposit(3)
            self.assertEqual(account.withdraw(5), 5)
            with self.assertRaisesRegex(GuardError, "^Requires .* of withdraw does not hold before withdraw"):
                account.withdraw(1)


def _actions(cls: type) -> list[Any]:
    from temporal_typing._clauses import Spec

    return list(Spec(cls).actions.values())


class Actions(unittest.TestCase):
    def test_calls_that_keep_the_clauses_pass(self) -> None:
        c = Counter()
        with guard(Counter):
            self.assertEqual(c.bump(3), 3)
            self.assertEqual(c.bump(4), 7)
            c.reset()
        self.assertEqual(c.x, 0)

    def test_a_false_guard_refuses_the_call_before_it_is_made(self) -> None:
        c = Counter(x=38)
        message = caught(self, "Requires of bump does not hold before bump(n=2)", Counter, lambda: c.bump(2))
        self.assertIn("state: x=38, y=0", message)
        self.assertEqual(c.x, 38)

    def test_an_argument_out_of_its_type(self) -> None:
        caught(self, "Where 'positive' of bump's parameter n does not hold before bump(n=0)", Counter, lambda: Counter().bump(0))

    def test_a_body_that_does_not_do_what_its_action_says(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n + 1
                return self.x

        message = caught(self, "Action of bump does not hold after bump(n=1)", Bug, lambda: Bug().bump(1))
        self.assertIn("before: x=0, y=0\n  after:  x=2, y=0", message)

    def test_a_wrong_result(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n
                return n

        caught(self, "Ensures 'the new count' of bump does not hold after bump(n=2)", Bug, lambda: Bug(x=1).bump(2))

    def test_a_result_out_of_its_type(self) -> None:
        @spec()
        @dataclass
        class Bug:
            x: State[int] = 0

            def take(self) -> Annotated[Positive, Action()]:
                return self.x

        caught(self, "Where 'positive' of the result of take does not hold after take()", Bug, lambda: Bug().take())

    def test_a_change_outside_the_frame(self) -> None:
        class Bug(Counter):
            def reset(self) -> Any:
                self.x = 0
                self.y = 1

        caught(self, "Modifies of reset does not hold: it changes y", Bug, lambda: Bug().reset())

    def test_a_variable_out_of_its_type(self) -> None:
        class Bug(Counter):
            def spill(self) -> Annotated[None, Action()]:
                self.y = 6

        caught(self, "Where 'at most five' of variable y does not hold after spill()", Bug, lambda: Bug().spill())

    def test_a_broken_invariant(self) -> None:
        class Bug(Counter):
            def leap(self) -> Annotated[None, Action()]:
                self.x = 60

        caught(self, "Invariant 'below' does not hold after leap()", Bug, lambda: Bug().leap())

    def test_a_broken_action_invariant(self) -> None:
        class Bug(Counter):
            def back(self) -> Annotated[None, Action()]:
                self.x -= 1

        caught(self, "ActionInvariant 'grows' does not hold after back()", Bug, lambda: Bug(x=3).back())

    def test_a_body_that_fails(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                return [self.x][n]

        message = caught(self, "bump's body raised IndexError: list index out of range at line", Bug, lambda: Bug().bump(2))
        self.assertIn("in bump(n=2)\n  before: x=0, y=0", message)

    def test_a_raise_refuses_the_call(self) -> None:
        class Picky(Counter):
            def bump(self, n: Any) -> Any:
                if n == 2:
                    raise ValueError("no twos")
                return super().bump(n)

        c = Picky()
        with guard(Picky), self.assertRaisesRegex(ValueError, "^no twos$"):
            c.bump(2)
        self.assertEqual(c.x, 0)

    def test_a_refused_call_that_changed_the_state(self) -> None:
        class Bug(Counter):
            def bump(self, n: Any) -> Any:
                self.x += n
                if n == 2:
                    raise ValueError("no twos")
                return self.x

        c = Bug()
        message = caught(self, "a refused call changed x: bump raised ValueError: no twos at line", Bug, lambda: c.bump(2))
        self.assertIn("in bump(n=2)\n  before: x=0, y=0", message)
        self.assertEqual(c.x, 2)  # Python keeps it: what the guard reports

    def test_an_action_a_body_calls_is_part_of_its_step(self) -> None:
        @spec(even=Invariant(lambda s: s.x % 2 == 0))
        @dataclass
        class Pairs:
            x: State[int] = 0

            def one(self) -> Annotated[None, Requires(lambda s: s.x < 10), Action()]:
                self.x += 1

            def two(self) -> Annotated[None, Action()]:
                self.one()  # the invariant is false between the two
                self.one()

        p = Pairs()
        with guard(Pairs):
            p.two()
        self.assertEqual(p.x, 2)
        p.x = 10
        caught(self, "Requires of one does not hold before one()", Pairs, p.two)

    def test_an_invariant_that_asks_whether_an_action_is_enabled(self) -> None:
        @spec(can_reset=Invariant(lambda s: enabled(s.reset())))
        @dataclass
        class Resettable:
            x: State[int] = 0

            def bump(self) -> Annotated[None, Action()]:
                self.x += 1

            def reset(self) -> Annotated[None, Requires(lambda s: s.x < 2), Action()]:
                self.x = 0

        r = Resettable()
        with guard(Resettable):
            r.bump()
            r.reset()
        caught(self, "Invariant 'can_reset' does not hold after bump()", Resettable, lambda: (r.bump(), r.bump()))

    def test_a_ghost_takes_the_value_the_predicate_gives_it(self) -> None:
        @spec(counted=Invariant(lambda s: s.calls == s.x))
        @dataclass
        class Tally:
            x: State[int] = 0
            calls: Ghost[int] = 0

            def bump(self) -> Annotated[None, Action(lambda s: prime(s.calls) == s.calls + 1)]:
                self.x += 1

        t = Tally()
        with guard(Tally):
            t.bump()
            t.bump()
        self.assertEqual((t.x, t.calls), (2, 2))


class Contracts(unittest.TestCase):
    def test_a_call_that_keeps_the_contract_passes(self) -> None:
        with guard(halve):
            self.assertEqual(halve(8), 4)

    def test_a_false_precondition(self) -> None:
        caught(self, "Requires 'even' of halve does not hold before halve(n=3)", halve, lambda: halve(3))

    def test_a_postcondition_the_body_breaks(self) -> None:
        def bad(n: int) -> Annotated[int, Ensures(lambda n, result: result >= n)]:
            return n - 1

        message = caught(self, "Ensures of bad does not hold after bad(n=5)", bad, lambda: bad(5))
        self.assertIn("result: 4", message)

    def test_a_result_out_of_its_type(self) -> None:
        def bad(n: int) -> Annotated[Positive, Ensures(lambda n, result: True)]:
            return n

        caught(self, "Where 'positive' of the result of bad does not hold after bad(n=0)", bad, lambda: bad(0))

    def test_a_contract_an_action_calls_is_checked_where_it_is_called(self) -> None:
        @spec()
        @dataclass
        class Halver:
            x: State[int] = 0

            def half(self) -> Annotated[None, Action()]:
                self.x = halve(self.x)

        with self.assertRaisesRegex(GuardError, r"^Requires 'even' of halve does not hold before halve\(n=3\)$"):
            with guard(Halver, halve):
                Halver(x=3).half()

    def test_every_name_the_function_is_called_by_is_checked(self) -> None:
        alias = halve
        functions = [halve]
        caught(self, "Requires 'even' of halve", halve, lambda: alias(3))
        caught(self, "Requires 'even' of halve", halve, lambda: functions[0](3))

    def test_keywords_and_defaults_bind_as_python_binds_them(self) -> None:
        def step(n: int, by: int = 2) -> Annotated[int, Ensures(lambda n, by, result: result == n + by)]:
            return n + by

        with guard(step):
            self.assertEqual(step(1), 3)
            self.assertEqual(step(n=1, by=3), 4)


class StoodFor(unittest.TestCase):
    """A function marked Opaque(f) checks the calls made through f's module's name for it against its contract."""

    def test_a_call_that_keeps_the_contract_passes(self) -> None:
        with guard(isqrt):
            self.assertEqual(math.isqrt(10), 3)

    def test_a_false_precondition(self) -> None:
        caught(self, "Requires of isqrt does not hold before isqrt(n=-1)", isqrt, lambda: math.isqrt(-1))

    def test_a_postcondition_the_function_breaks(self) -> None:
        message = caught(
            self, "Ensures 'itself' of isqrt_wrong does not hold after isqrt_wrong(n=10)", isqrt_wrong, lambda: math.isqrt(10)
        )
        self.assertIn("result: 3", message)

    def test_after_the_block_the_function_is_itself_again(self) -> None:
        real = math.isqrt
        with guard(isqrt):
            self.assertIsNot(math.isqrt, real)
        self.assertIs(math.isqrt, real)


class Off(unittest.TestCase):
    def test_outside_the_block_nothing_is_checked_or_changed(self) -> None:
        bump, code = vars(Counter)["bump"], halve.__code__
        with guard(Counter, halve):
            self.assertIsNot(vars(Counter)["bump"], bump)
        self.assertIs(vars(Counter)["bump"], bump)
        self.assertIs(halve.__code__, code)
        self.assertEqual(halve(3), 1)  # its precondition is false, and nothing says so
        self.assertEqual(Counter(x=60).bump(0), 60)

    def test_an_inherited_action_is_put_back_where_it_was(self) -> None:
        class Sub(Counter):
            pass

        with guard(Sub):
            self.assertIn("bump", vars(Sub))
        self.assertNotIn("bump", vars(Sub))
        self.assertIs(Sub.bump, Counter.bump)

    def test_an_error_inside_the_block_puts_everything_back(self) -> None:
        bump = vars(Counter)["bump"]
        with self.assertRaises(ZeroDivisionError), guard(Counter):
            1 / 0  # noqa: B018
        self.assertIs(vars(Counter)["bump"], bump)

    def test_a_decorated_function_runs_guarded(self) -> None:
        @guard(halve)
        def odd() -> int:
            return halve(3)

        with self.assertRaisesRegex(GuardError, "^Requires 'even' of halve"):
            odd()
        self.assertEqual(halve(3), 1)

    def test_importing_the_package_does_not_import_the_guard(self) -> None:
        code = "import sys, temporal_typing, temporal_typing.testing; print('temporal_typing.guard' in sys.modules)"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=Path(__file__).parent)
        self.assertEqual(out.stdout.strip(), "False")


class Targets(unittest.TestCase):
    def test_a_module_guards_its_classes_and_contracts(self) -> None:
        c = load("contracts")
        sqrt = c.integer_sqrt.__code__
        with guard(c):
            self.assertIsNot(c.integer_sqrt.__code__, sqrt)

    def test_what_is_not_a_target(self) -> None:
        for target, message in (
            (Model(Counter), "a specification class, a contract function or a module"),
            (int, "int has no action with a body"),
            (len, "a specification class, a contract function or a module"),
            (lambda n: n, "is no contract"),
        ):
            with self.subTest(message), self.assertRaisesRegex(TypeError, message), guard(target):
                pass

    def test_a_specification_with_no_code(self) -> None:
        @spec(init=Init(lambda s: s.x == 0))
        class Abstract:
            x: State[int]

            def tick(self) -> Annotated[None, Action(lambda s: prime(s.x) == s.x + 1)]: ...

        with self.assertRaisesRegex(TypeError, "Abstract has no action with a body"), guard(Abstract):
            pass


if __name__ == "__main__":
    unittest.main()
