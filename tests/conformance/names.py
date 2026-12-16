"""Names: every name read is bound somewhere, and a top-level read comes after its binding."""

from __future__ import annotations

import enum

early = LATER + 1  # E: unknown-name
LATER = 2
module = (__name__, __file__)
squares = [i * i for i in range(3)]
undefined_here = nowhere  # E: unknown-name


def uses_later() -> int:
    return AFTER + LATER


def assigns_global() -> None:
    global COUNTER
    COUNTER = 1


def reads_global() -> int:
    return COUNTER


class Box:
    size = 3
    double = size * 2
    items = [size for _ in range(2)]  # E: unknown-name
    sized = [i for i in range(size)]
    nested = [[j for j in range(i)] for i in range(size)]
    global_seen = [LATER for _ in range(size)]
    unknown_in_class = [missing_name for _ in range(2)]  # E: unknown-name

    def area(self) -> int:
        return self.size * width  # E: unknown-name

    def kind(self) -> enum.Enum:  # a plain class: its annotations are not read
        return Kind.A


class Kind(enum.Enum):
    A = 1


def annotated(x: NotYet) -> NotYet:
    return x


class NotYet:
    pass


@decorate  # E: unknown-name unsupported
def decorated() -> None:
    pass


AFTER = 1
