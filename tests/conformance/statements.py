"""Bodies: each statement and write outside the subset, and what a body may change in place."""

from dataclasses import dataclass, field
from typing import Annotated

from temporal_typing import Action, Invariant, Pure, Requires, State, prime, spec


def counted(xs: list[int]) -> int:
    return len(xs)


def twice(xs: list[int]) -> int:
    return counted(xs) + counted(xs)


@spec(the_state=Invariant(lambda s: s == s))  # E: unsupported unsupported
@dataclass
class Stmts:
    n: State[int] = 0
    rows: State[list[list[int]]] = field(default_factory=list)
    table: State[dict[int, dict[int, int]]] = field(default_factory=dict)

    def bare_requires(self) -> Annotated[None, Action(), Requires(lambda: True)]:  # E: bad-binding
        self.n = 0

    def declares(self) -> Annotated[None, Action()]:
        x: int  # E: unsupported
        self.n = 0

    def thrown_away(self) -> Annotated[None, Action()]:
        counted([1])  # E: unsupported
        self.n + 1  # E: unsupported
        "a string mid-body is a comment"
        self.n = twice([1])

    def returns_early(self) -> Annotated[None, Action()]:
        if self.n > 3:
            return
        self.n += 1

    def deletes(self) -> Annotated[None, Action()]:
        del self.n  # E: unsupported
        del self.table[0][1]

    def nests(self) -> Annotated[None, Action()]:
        def inner() -> None:  # E: unsupported
            pass

        class Inner:  # E: unsupported
            pass

    def assigns_self(self) -> Annotated[None, Action()]:
        self = Stmts()  # E: unsupported unsupported

    def augments_unknown(self) -> Annotated[None, Action()]:
        y += 1  # E: unknown-name
        self.n = y

    def nested_writes(self) -> Annotated[None, Action()]:
        self.table[0][1] = 2
        self.rows[0][0] += 1
        grid = [[0]]
        grid[0][0] = 1
        self.rows = grid

    def element_of_state(self) -> Annotated[None, Action()]:
        ys = [row.append(1) for row in self.rows]  # E: unsupported
        self.n = len(ys)

    def in_place(self, other: list[int]) -> Annotated[None, Action()]:
        self.helper().append(1)  # E: unsupported
        nowhere.append(1)  # E: unknown-name
        mine = self.rows.copy()
        mine.append([1])
        self.rows = mine

    def sums(self) -> Pure[int]:
        return self.total()

    def total(self) -> Pure[int]:
        return self.n

    def selfless() -> Pure[int]:  # E: unsupported
        return 0

    def helper(self) -> list[int]:
        return [self.n]

    def loops(self) -> Annotated[None, Action()]:
        for i in range(2):
            self.reset()

    def reset(self) -> Annotated[None, Action()]:
        self.n = 0

    def uses_util(self) -> Annotated[None, Action()]:
        self.util()

    def util() -> None:  # E: unsupported
        for i in range(2):
            pass

    async def later(self) -> Annotated[None, Action()]:  # E: unsupported
        self.n = [x async for x in self.rows]

    async def plain(self) -> None:
        pass

    def primes(self) -> Annotated[None, Action()]:
        self.n = prime(self.n)  # E: misplaced-clause


@spec()
@dataclass
class NoSelf:
    n: State[int] = 0

    def tick() -> Annotated[None, Action()]:  # E: unsupported
        for i in range(2):
            pass
