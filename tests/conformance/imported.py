"""What runs when the module is imported and may change what it declares: the front-end reads the source as written, so it refuses each."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, State, spec


def skip(self: Counter) -> None:
    self.n += 5


def patch(c):
    c.inc = skip
    return c


def replace(f):
    return skip


class Meta(type):
    pass


class Base:
    def __setattr__(self, k: str, v: int) -> None:  # E: unsupported
        object.__setattr__(self, k, v + 5)

    def __init_subclass__(cls) -> None:  # E: unsupported
        cls.inc = skip


class Kind(metaclass=Meta):  # E: unsupported
    pass


@patch  # E: unsupported
class Patched:
    pass


@spec(small=Invariant(lambda s: s.n <= 2))
@dataclass
class Counter(Base):
    n: State[int] = 0

    @replace  # E: unsupported
    def inc(self) -> Annotated[None, Action()]:
        if self.n < 2:
            self.n += 1

    if True:  # E: unsupported
        inc = skip


@dataclass(frozen=True)  # E: unsupported
class Frozen:
    n: State[int] = 0


Counter.inc = skip  # E: unsupported
patch(Counter)  # E: unsupported
if __debug__:  # E: unsupported
    Counter.inc = skip
done = False
done |= True

if __name__ == "__main__":
    Counter.inc = skip
