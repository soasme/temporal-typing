"""Action bodies: what they may write, call and do."""

import math
from dataclasses import dataclass, field
from typing import Annotated

from temporal_typing import Action, Constant, Ensures, Modifies, Pure, Requires, State, prime, spec


def double(n: int) -> int:
    return n * 2


def leaky(xs: list[int]) -> int:
    xs.append(1)  # E: unsupported
    return len(xs)


@spec()
@dataclass
class Store:
    cap: Constant[int] = 2
    items: State[list[int]] = field(default_factory=list)
    seen: State[set[int]] = field(default_factory=set)
    table: State[dict[int, int]] = field(default_factory=dict)
    count: State[int] = 0

    def put(self, v: int) -> Annotated[None, Action(), Requires(lambda s, v: len(s.items) < s.cap)]:
        self.items.append(v)
        self.seen.add(v)
        self.table[v] = double(v)
        self.count += 1

    def drop(self) -> Annotated[int, Action(), Ensures(lambda s, result: result == s.items[0])]:
        if not self.items:
            raise IndexError("empty")
        v = self.items.pop(0)
        del self.table[v]
        return v

    def late_raise(self) -> Annotated[None, Action()]:
        self.count += 1
        if self.count > 3:
            raise ValueError("too many")  # E: unsupported

    def loop_raise(self) -> Annotated[None, Action()]:
        for i in range(2):
            if i == 1:
                raise ValueError("second")  # E: unsupported
            self.count += 1

    def bad_writes(self) -> Annotated[None, Action()]:
        self.cap = 3  # E: bad-write
        self.missing = 1  # E: unknown-name
        self.count = math.floor(1)  # E: unsupported
        self.count = leaky([1])

    def aliasing(self, xs: list[int]) -> Annotated[None, Action()]:
        mine = self.items
        mine.append(1)  # E: unsupported
        xs.append(2)  # E: unsupported
        copy = list(self.items)
        copy.append(3)
        self.items = copy

    def constructs(self) -> Annotated[None, Action()]:
        try:  # E: unsupported
            pass
        except ValueError:
            pass
        with open("x"):  # E: unsupported
            pass
        global G  # E: unsupported
        lambda: 0  # E: unsupported
        self.count = 1 / 2  # E: unsupported
        print("hi")  # E: unsupported
        while self.count < 3:  # E: unsupported
            self.count += 1
        else:
            pass

    def calls_action(self) -> Annotated[None, Action()]:
        self.put(1)
        self._helper()

    def _helper(self) -> None:
        self.count = 0

    def framed(self) -> Annotated[None, Action(), Modifies("count", "cap", "nope", "count")]:  # E: bad-write unknown-name duplicate-clause
        self.count = 0

    def size(self) -> Pure[int]:
        return len(self.items)

    def dirty(self) -> Pure[int]:
        self.count = 0  # E: bad-write
        return 0

    def dirtier(self) -> Pure[int]:  # E: bad-write
        self._helper()
        return 0

    def ping(self) -> Annotated[None, Action()]:  # E: unsupported
        self.pong()

    def pong(self) -> Annotated[None, Action()]:
        self.ping()

    def tidy(self) -> None:  # W: unannotated-mutator
        self.items.sort()

    def forget(self, v: int) -> None:  # W: unannotated-mutator
        del self.table[v]

    def _private(self) -> None:
        self.items.sort()

    def report(self) -> int:
        return len(self.items)


G = 0
