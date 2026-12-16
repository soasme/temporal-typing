"""python -m temporal_typing replay: counterexamples replayed on the examples, with bugs planted in them.

Each report is what ``tanny check --json`` gives the planted example: its
kind, name and trace are Tanny 0.6.0's, and its steps the trace as IR values.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from temporal_typing.__main__ import main
from temporal_typing.replay import from_itf, replay

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
# traces tanny 0.12.0's `check --itf` wrote: die_hard's, and bounded_queue's with its `shape` planted to fail at head 1
ITF = ROOT / "tests" / "itf"

DIE_HARD = [
    (None, {"small": 0, "big": 0}),
    ("fill_big", {"small": 0, "big": 5}),
    ("pour_big_to_small", {"small": 3, "big": 2}),
    ("empty_small", {"small": 0, "big": 2}),
    ("pour_big_to_small", {"small": 2, "big": 0}),
    ("fill_big", {"small": 2, "big": 5}),
    ("pour_big_to_small", {"small": 3, "big": 4}),
]

# the semaphore of capacity 3, acquired until none is left
EMPTIED = [(None, {"available": 3}), ("acquire", {"available": 2}), ("acquire", {"available": 1}), ("acquire", {"available": 0})]

# Python 3.14 says "division by zero" where 3.10 to 3.13 say "integer division or modulo by zero"
try:
    0 // int("0")
except ZeroDivisionError as e:
    ZERO_DIVISION = str(e)


def steps(*taken: tuple[Any, ...]) -> list[dict[str, Any]]:
    """Steps as tanny writes them: ``(action, state)`` or ``(action, args, state)``."""
    return [{"action": t[0], "args": t[1] if len(t) == 3 else {}, "state": t[-1]} for t in taken]


def fail(
    file: Path | str, model: str, kind: str, name: str, taken: list[tuple[Any, ...]], trace: tuple[str, ...] = ()
) -> dict[str, Any]:
    return {
        "file": str(file),
        "model": model,
        "verdict": "FAIL",
        "kind": kind,
        "name": name,
        "trace": list(trace),
        "steps": steps(*taken),
    }


class Planted(unittest.TestCase):
    """Each example, copied with a bug planted, in a folder of its own."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def plant(self, example: str, *edits: tuple[str, str]) -> Path:
        text = (EXAMPLES / example).read_text(encoding="utf-8")
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new)
        path = self.dir / example
        path.write_text(text, encoding="utf-8")
        return path

    def assertOutcome(self, verdict: dict[str, Any], status: str, detail: str) -> None:
        outcome = replay(verdict)
        self.assertEqual((outcome.status, outcome.detail), (status, detail), outcome)


class Versions(Planted):
    def test_a_trace_of_version_0_is_read_and_one_that_names_none_is_of_version_0(self) -> None:
        for version in ({"temporal_trace": 0}, {}):
            self.assertOutcome(
                {**fail(EXAMPLES / "die_hard.py", "impl_model", "invariant", "not_solved", DIE_HARD), **version},
                "REPRODUCED",
                "invariant not_solved is false after step 7",
            )

    def test_a_trace_of_another_version_is_not_confirmed(self) -> None:
        self.assertOutcome(
            {**fail(EXAMPLES / "die_hard.py", "impl_model", "invariant", "not_solved", DIE_HARD), "temporal_trace": 1},
            "NOT CONFIRMED",
            "its trace is of version 1, and replay reads version 0",
        )


class Invariants(Planted):
    def test_the_invariant_is_false_in_the_last_state(self) -> None:
        self.assertOutcome(
            fail(EXAMPLES / "die_hard.py", "impl_model", "invariant", "not_solved", DIE_HARD),
            "REPRODUCED",
            "invariant not_solved is false after step 7",
        )

    def test_a_step_the_code_takes_otherwise_diverges(self) -> None:
        path = self.plant(
            "die_hard.py", ("        poured = min(self.big, 3 - self.small)", "        poured = min(self.big, 2 - self.small)")
        )
        self.assertOutcome(
            fail(path, "impl_model", "invariant", "not_solved", DIE_HARD),
            "DIVERGED",
            "at step 3, pour_big_to_small(): small is 2 where the checker has 3",
        )

    def test_an_action_with_no_body_is_not_replayed(self) -> None:
        self.assertOutcome(
            fail(EXAMPLES / "die_hard.py", "spec_model", "invariant", "not_solved", DIE_HARD),
            "NOT CONFIRMED",
            "fill_big is not an action with a body: its step is not replayed",
        )

    def test_a_where_of_a_variable_s_type(self) -> None:
        path = self.plant(
            "die_hard.py",
            ("    big: State[int] = 0", '    big: State[Annotated[int, Where(lambda x: x != 4, "not four")]] = 0'),
            ("from temporal_typing import Action", "from temporal_typing import Where, Action"),
        )
        self.assertOutcome(
            fail(path, "impl_model", "invariant", "big", DIE_HARD), "REPRODUCED", "invariant big is false after step 7"
        )

    def test_ghosts_are_the_checker_s_and_a_guard_the_code_s(self) -> None:
        overdrawn = [
            (None, {"balance": 0, "ledger": {"seq": []}}),
            ("withdraw", {"amount": 3}, {"balance": -3, "ledger": {"seq": [-3]}}),
        ]
        path = self.plant(
            "bank_account.py", ('        Requires(lambda s, amount: amount <= s.available, "sufficient funds"),\n', "")
        )
        self.assertOutcome(
            fail(path, "small_account_model", "invariant", "within_limit", overdrawn),
            "REPRODUCED",
            "invariant within_limit is false after step 2",
        )
        self.assertOutcome(
            fail(EXAMPLES / "bank_account.py", "small_account_model", "invariant", "within_limit", overdrawn),
            "DIVERGED",
            "at step 2, withdraw(amount=3): its guard is false, where the checker takes the step",
        )


class Failures(Planted):
    def test_an_assertion_raises_in_the_last_state(self) -> None:
        path = self.plant("bounded_queue.py", ("        Requires(lambda s: s.size > 0),\n", ""))
        empty = [(None, {"buf": {"seq": [None, None, None]}, "head": 0, "size": 0})]
        self.assertOutcome(
            fail(path, "ring_buffer_model", "assertion", "pop", empty), "REPRODUCED", "pop() raises AssertionError after step 1"
        )

    def test_a_runtime_failure_raises_and_a_raise_is_a_refusal(self) -> None:
        tick = (
            "Action(lambda s: prime(s.hr) == (s.hr + 1 if s.hr != 12 else 1))",
            "Action()",
        )
        divides = self.plant(
            "hour_clock.py",
            tick,
            ("self.hr = self.hr + 1 if self.hr != 12 else 1", "self.hr = self.hr % 12 + 1 + 0 // (12 - self.hr)"),
        )
        self.assertOutcome(
            fail(divides, "hour_clock_model", "runtime", "tick", [(None, {"hr": 12})]),
            "REPRODUCED",
            f"tick() raises ZeroDivisionError: {ZERO_DIVISION} after step 1",
        )
        self.assertOutcome(
            fail(divides, "hour_clock_model", "runtime", "tick", [(None, {"hr": 11})]),
            "DIVERGED",
            "no call of tick fails after step 1, where the checker says one does",
        )
        refuses = self.plant(
            "hour_clock.py",
            tick,
            (
                "        self.hr = self.hr + 1 if self.hr != 12 else 1",
                "        if self.hr == 12:\n            raise ValueError(self.hr)\n        self.hr += 1",
            ),
        )
        self.assertOutcome(
            fail(refuses, "hour_clock_model", "runtime", "tick", [(None, {"hr": 12})]),
            "DIVERGED",
            "no call of tick fails after step 1, where the checker says one does",
        )


class Deadlocks(Planted):
    def test_no_action_is_enabled(self) -> None:
        path = self.plant(
            "semaphore.py", ("Requires(lambda s: s.available < s.capacity)", "Requires(lambda s: 0 < s.available < s.capacity)")
        )
        self.assertOutcome(
            fail(path, "semaphore_model", "deadlock", "", EMPTIED), "REPRODUCED", "no action is enabled after step 4"
        )

    def test_an_enabled_action_diverges(self) -> None:
        self.assertOutcome(
            fail(EXAMPLES / "semaphore.py", "semaphore_model", "deadlock", "", EMPTIED),
            "DIVERGED",
            "release() takes a step after step 4, where the checker says none can",
        )


class Lassos(Planted):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.plant(
            "semaphore.py",
            ("leads_to(s.available == 0, s.available > 0)", "leads_to(s.available == 0, s.available == s.capacity)"),
        )
        self.lasso = [*EMPTIED, ("release", {"available": 1})]

    def test_the_loop_is_taken_once(self) -> None:
        self.assertOutcome(
            fail(self.path, "semaphore_model", "property", "progress", self.lasso, ("back to state 4",)),
            "REPRODUCED",
            "the loop from state 4 is taken once, acquire() closing it",
        )

    def test_a_loop_the_code_cannot_close_diverges(self) -> None:
        self.assertOutcome(
            fail(self.path, "semaphore_model", "property", "progress", self.lasso, ("back to state 1",)),
            "DIVERGED",
            "no action takes the state after step 5 back to state 1, where the checker loops",
        )

    def test_a_trace_with_no_loop_is_not_confirmed(self) -> None:
        self.assertOutcome(
            fail(self.path, "semaphore_model", "property", "progress", self.lasso),
            "NOT CONFIRMED",
            "the trace gives no loop: its 5 steps are replayed",
        )


class Unconfirmed(Planted):
    def test_what_only_a_checker_evaluates(self) -> None:
        self.assertOutcome(
            fail(EXAMPLES / "die_hard.py", "impl_model", "action-invariant", "x", DIE_HARD),
            "NOT CONFIRMED",
            "the action-invariant failure is the checker's to confirm: its 7 steps are replayed",
        )
        self.assertOutcome(
            fail(EXAMPLES / "contracts.py", "sqrt_model", "contract", "integer_sqrt", [(None, {})]),
            "NOT CONFIRMED",
            "a contract's failure is not replayed",
        )
        self.assertOutcome(
            fail("typescript/examples/die_hard.ts", "implModel", "invariant", "notSolved", DIE_HARD),
            "NOT CONFIRMED",
            "typescript/examples/die_hard.ts is not a Python file",
        )
        self.assertOutcome(
            {**fail(EXAMPLES / "die_hard.py", "impl_model", "invariant", "not_solved", []), "steps": []},
            "NOT CONFIRMED",
            "no counterexample's steps",
        )


class Traces(Planted):
    """An ITF trace, its steps taken on the code and its states compared."""

    def trace(self, name: str, model: str) -> dict[str, Any]:
        return from_itf(json.loads((ITF / f"{name}.itf.json").read_text(encoding="utf-8")), model)

    def assertTaken(self, verdict: dict[str, Any], path: Path, status: str, detail: str) -> None:
        outcome = replay(verdict, path)
        self.assertEqual((outcome.status, outcome.detail), (status, detail), outcome)

    def test_a_trace_is_a_verdict_of_its_actions_picks_and_states_with_no_failure(self) -> None:
        verdict = self.trace("bounded_queue.ring_buffer_model", "ring_buffer_model")
        self.assertEqual(
            (verdict["file"], verdict["kind"], verdict["temporal_trace"], len(verdict["steps"])),
            ("examples/bounded_queue.py", None, 0, 3),
        )
        self.assertEqual(
            verdict["steps"][1],
            {"action": "push", "args": {"item": "e1"}, "state": {"buf": {"seq": ["e1", None, None]}, "head": 0, "size": 1}},
        )
        self.assertEqual(verdict["steps"][2]["args"], {})

    def test_each_itf_value_is_an_ir_value(self) -> None:
        values = {
            "n": {"#bigint": "-3"},
            "t": {"#tup": [1, "a"]},
            "s": {"#set": []},
            "m": {"#map": [[{"#bigint": "1"}, [True]]]},
            "o": {"tag": "None", "value": {}},
            "v": {"tag": "Busy", "value": {"#bigint": "2"}},
        }
        verdict = from_itf({"vars": [*values, "mbt::actionTaken"], "states": [{**values, "mbt::actionTaken": "init"}]}, "m")
        self.assertEqual(
            verdict["steps"][0]["state"],
            {
                "n": -3,
                "t": {"tuple": [1, "a"]},
                "s": {"set": []},
                "m": {"map": [[1, {"seq": [True]}]]},
                "o": None,
                "v": {"variant": ["Busy", [2]]},
            },
        )

    def test_each_step_is_taken_on_the_code(self) -> None:
        self.assertTaken(
            self.trace("die_hard.impl_model", "impl_model"), EXAMPLES / "die_hard.py", "REPRODUCED", "its 7 steps are taken"
        )
        self.assertTaken(
            self.trace("bounded_queue.ring_buffer_model", "ring_buffer_model"),
            EXAMPLES / "bounded_queue.py",
            "REPRODUCED",
            "its 3 steps are taken",
        )

    def test_the_first_step_the_code_takes_otherwise_diverges(self) -> None:
        die_hard = self.plant(
            "die_hard.py", ("        poured = min(self.big, 3 - self.small)", "        poured = min(self.big, 2 - self.small)")
        )
        self.assertTaken(
            self.trace("die_hard.impl_model", "impl_model"),
            die_hard,
            "DIVERGED",
            "at step 3, pour_big_to_small(): big is 3 where the checker has 2",
        )
        queue = self.plant(
            "bounded_queue.py",
            ("buf[(self.head + self.size) % self.capacity] = item", "buf[(self.head + self.size + 1) % self.capacity] = item"),
        )
        self.assertTaken(
            self.trace("bounded_queue.ring_buffer_model", "ring_buffer_model"),
            queue,
            "DIVERGED",
            "at step 2, push(item=Elem('e1')): buf is (None, Elem('e1'), None) where the checker has (Elem('e1'), None, None)",
        )


def run(*args: str) -> tuple[int, list[str]]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        status = main(list(args))
    return status, out.getvalue().splitlines()


class Command(Planted):
    def report(self, *verdicts: dict[str, Any]) -> str:
        path = self.dir / "report.json"
        path.write_text(
            json.dumps({"schema_version": 1, "verdicts": list(verdicts), "diagnostics": [], "unread": []}), encoding="utf-8"
        )
        return str(path)

    def test_exits_0_when_none_diverged(self) -> None:
        report = self.report(
            fail("examples/die_hard.py", "impl_model", "invariant", "not_solved", DIE_HARD),
            fail("examples/die_hard.py", "spec_model", "invariant", "not_solved", DIE_HARD),
            {"file": "examples/hour_clock.py", "model": "hour_clock_model", "verdict": "PASS"},
        )
        status, lines = run("replay", report, str(EXAMPLES))
        self.assertEqual(status, 0, lines)
        self.assertEqual(lines[0], "REPRODUCED examples/die_hard.py::impl_model  invariant not_solved is false after step 7")
        self.assertEqual(lines[-1], "2 failures: 1 reproduced, 0 diverged, 1 not confirmed")

    def test_exits_1_when_one_diverged(self) -> None:
        report = self.report(fail(EXAMPLES / "semaphore.py", "semaphore_model", "deadlock", "", EMPTIED))
        self.assertEqual(run("replay", report)[0], 1)

    def test_exits_2_on_what_is_not_a_report(self) -> None:
        bad = self.dir / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        self.assertEqual(run("replay", str(bad))[0], 2)
        self.assertEqual(run("replay", str(self.dir / "missing.json"))[0], 2)

    def test_pytest_writes_a_test_of_each_counterexample_replayed(self) -> None:
        overdrawn = [
            (None, {"balance": 0, "ledger": {"seq": []}}),
            ("withdraw", {"amount": 3}, {"balance": -3, "ledger": {"seq": [-3]}}),
        ]
        path = self.plant(
            "bank_account.py", ('        Requires(lambda s, amount: amount <= s.available, "sufficient funds"),\n', "")
        )
        report = self.report(
            fail("bank_account.py", "small_account_model", "invariant", "within_limit", overdrawn),
            fail(EXAMPLES / "die_hard.py", "spec_model", "invariant", "not_solved", DIE_HARD),
        )
        out = self.dir / "tests" / "test_counterexamples.py"
        out.parent.mkdir()
        self.assertEqual(run("replay", report, str(path), "--pytest", str(out))[0], 0)
        spec = importlib.util.spec_from_file_location("test_counterexamples", out)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        tests = [name for name in vars(module) if name.startswith("test_")]
        self.assertEqual(tests, ["test_bank_account_small_account_model_fails_invariant_within_limit"])
        getattr(module, tests[0])()  # the counterexample is in the code: the test passes
        path.write_text((EXAMPLES / "bank_account.py").read_text(encoding="utf-8"), encoding="utf-8")
        with self.assertRaises(AssertionError):  # the bug fixed, it fails
            getattr(module, tests[0])()


class WithTanny(Planted):
    """With TANNY, or tanny on PATH, a counterexample tanny finds is replayed: once tanny gives a Python model's steps."""

    def test_tanny_s_counterexample_is_reproduced(self) -> None:
        tanny = os.environ.get("TANNY") or shutil.which("tanny")
        if tanny is None:
            self.skipTest("no tanny: TANNY names none, and none is on PATH")
        path = self.plant(
            "semaphore.py", ("Requires(lambda s: s.available < s.capacity)", "Requires(lambda s: 0 < s.available < s.capacity)")
        )
        run = subprocess.run([tanny, "check", "--json", path.name], cwd=self.dir, capture_output=True, text=True, check=False)
        verdict = json.loads(run.stdout)["verdicts"][0]
        if not verdict.get("steps"):
            self.skipTest("this tanny gives no steps of a Python model")
        outcome = replay(verdict, path)
        self.assertEqual((outcome.status, outcome.detail), ("REPRODUCED", "no action is enabled after step 4"), outcome)


if __name__ == "__main__":
    unittest.main()
