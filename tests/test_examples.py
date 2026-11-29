"""The examples run as ordinary Python, and say which verdict a checker owes them."""

from __future__ import annotations

import collections
import importlib.util
import math
import random
import re
import sys
import unittest
from pathlib import Path
from types import ModuleType

from temporal_typing import Model, Refines

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
VERDICT = re.compile(r"^    (\w+): (PASS|FAIL [\w-]+ \w+|ERROR [\w-]+)$")


def load(name: str) -> ModuleType:
    path = EXAMPLES / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"examples.{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def expected(module: ModuleType) -> dict[str, str]:
    doc = module.__doc__ or ""
    block = doc.split("Expected:\n", 1)[1]
    found = {}
    for line in block.splitlines():
        if not line.strip():
            continue
        match = VERDICT.match(line)
        assert match, f"not a verdict line: {line!r}"
        found[match.group(1)] = match.group(2)
    return found


class TestEveryExample(unittest.TestCase):
    def test_each_example_states_a_verdict_for_each_model(self) -> None:
        names = sorted(p.stem for p in EXAMPLES.glob("*.py"))
        self.assertEqual(
            names,
            ["bank_account", "bounded_queue", "contracts", "die_hard", "hour_clock", "mutex", "semaphore", "two_phase_commit"],
        )
        for name in names:
            module = load(name)
            models = {k for k, v in vars(module).items() if isinstance(v, Model)}
            self.assertEqual(set(expected(module)), models, name)


class TestDieHard(unittest.TestCase):
    def test_the_counterexample_is_a_solution(self) -> None:
        jugs = load("die_hard").DieHard()
        for step in ("fill_big", "pour_big_to_small", "empty_small", "pour_big_to_small", "fill_big", "pour_big_to_small"):
            getattr(jugs, step)()
            self.assertTrue(0 <= jugs.small <= 3 and 0 <= jugs.big <= 5)
        self.assertEqual(jugs.big, 4)

    def test_pouring_into_a_full_jug_changes_nothing(self) -> None:
        jugs = load("die_hard").DieHard(small=3, big=5)
        jugs.pour_small_to_big()
        self.assertEqual((jugs.small, jugs.big), (3, 5))


class TestBankAccount(unittest.TestCase):
    def test_withdraw_within_the_credit_limit(self) -> None:
        account = load("bank_account").BankAccount("alice", credit_limit=2)
        account.deposit(3)
        self.assertEqual(account.withdraw(5), 5)
        self.assertEqual((account.balance, account.available), (-2, 0))


class TestSemaphore(unittest.TestCase):
    def test_acquire_and_release(self) -> None:
        s = load("semaphore").Semaphore(2)
        self.assertTrue(s.acquire())
        s.release()
        self.assertEqual(s.available, 2)


class TestRingBuffer(unittest.TestCase):
    def test_behaves_as_the_queue_it_refines(self) -> None:
        RingBuffer = load("bounded_queue").RingBuffer
        rng = random.Random(0)
        for capacity in range(1, 6):
            ring = RingBuffer(capacity)
            queue: collections.deque[int] = collections.deque()
            for n in range(2000):
                if len(queue) < capacity and (not queue or rng.random() < 0.5):
                    ring.push(n)
                    queue.append(n)
                else:
                    self.assertEqual(ring.pop(), queue.popleft())
                self.assertEqual(ring.refines_queue(), Refines(capacity=capacity, items=tuple(queue)))


class TestContracts(unittest.TestCase):
    def test_bodies_meet_their_contracts_beyond_the_model(self) -> None:
        c = load("contracts")
        for n in range(5000):
            self.assertEqual(c.integer_sqrt(n), math.isqrt(n))
        rng = random.Random(1)
        for _ in range(3000):
            xs = tuple(sorted(rng.randrange(-5, 6) for _ in range(rng.randrange(0, 8))))
            target = rng.randrange(-6, 7)
            i = c.binary_search(xs, target)
            self.assertEqual(i is None, target not in xs)
            if i is not None:
                self.assertEqual(xs[i], target)
        for v in range(-5, 6):
            for lo in range(-5, 6):
                for hi in range(lo, 6):
                    self.assertEqual(c.clamp(v, lo, hi), max(lo, min(v, hi)))


if __name__ == "__main__":
    unittest.main()
