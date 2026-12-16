"""Specification classes: roles, initial values, methods and inheritance."""

from dataclasses import dataclass, field
from typing import Annotated, ClassVar, Protocol, TypeVar

from temporal_typing import (
    Action,
    Constant,
    Ensures,
    Ghost,
    Init,
    Invariant,
    Model,
    Pure,
    Requires,
    State,
    Where,
    prime,
    spec,
)


@spec(init=Init(lambda s: s.n == 0))
class Base(Protocol):
    n: State[int]

    def step(self, k: int) -> Annotated[None, Action(lambda s, k: prime(s.n) == s.n + k)]: ...

    def total(self) -> Pure[int]: ...


@spec(positive=Invariant(lambda s: s.n >= 0), init=Invariant(lambda s: True))  # E: duplicate-clause
@dataclass
class Child(Base):
    n: State[int] = 0
    log: Ghost[tuple[int, ...]] = ()

    def step(self, k: int) -> Annotated[None, Requires(lambda s, k: k > 0)]:
        self.n += k

    def total(self) -> Pure[int]:
        return self.n


@spec()
@dataclass
class Roles:
    a: State[Constant[int]] = 0  # E: role-conflict
    b: ClassVar[State[int]] = 0  # E: role-conflict
    c: State[Pure[int]] = 0  # E: role-conflict
    d: State[int]  # E: no-init
    e: State[list] = field(default_factory=list)  # E: unsupported
    f: State[object] = None  # E: unsupported
    g: State[int] = field(default=3)
    h: State[set[int]] = field(default_factory=set)
    i: State[Annotated[int, Where(lambda v: v > 0)]] = 1
    j: State["int"] = 0

    def nothing(self) -> Annotated[None, Action()]: ...  # E: no-transition

    def untyped(self, x) -> Annotated[None, Action()]:  # E: missing-type
        self.g = 1

    def two_actions(self) -> Annotated[None, Action(), Action()]:  # E: duplicate-clause
        self.g = 1

    def pure_action(self) -> Annotated[Pure[int], Action()]:  # E: role-conflict
        return 0

    def stray(self) -> Annotated[None, Requires(lambda s: True)]:  # E: misplaced-clause
        pass

    def pure_with_clause(self) -> Annotated[Pure[int], Ensures(lambda s, result: True)]:  # E: misplaced-clause
        return 0

    def clause_on_method(self) -> Annotated[None, Action(), Invariant(lambda s: True)]:  # E: misplaced-clause
        self.g = 2

    def wrong_arity(self) -> Annotated[None, Action(lambda s: s.pick(1, 2) > 0)]:  # E: bad-arity
        self.g = 3

    def pick(self, k: int) -> Pure[int]:
        return k

    def keyword_arity(self) -> Annotated[None, Action(lambda s: s.scaled(1, 2) > 0)]:  # E: bad-arity
        self.g = 4

    def scaled(self, k: int, *, by: int = 2) -> Pure[int]:
        return k * by

    def keywords_only(*, k: int) -> Pure[int]:  # E: unsupported
        return k * 2

    @staticmethod  # E: unsupported
    def helper() -> Pure[int]:  # E: unsupported
        return 0


@dataclass
class OldStyle:
    x: State[int] = 0
    init: Annotated[object, Init(lambda s: s.x == 0)] = None  # E: misplaced-clause
    limit: Constant[int] = 1

    def reset(self) -> Annotated[None, Action()]:
        self.limit = 0  # E: bad-write


@spec  # E: bad-clause
class NoCall:
    pass


@spec(init=Init(lambda s: True))  # E: duplicate-clause
@spec(init2=Init(lambda s: True))
class Twice:
    x: State[int] = 0


@spec(3, x=Model)  # E: bad-clause bad-clause
class Args:
    pass


child = Model(Child)  # E: missing-domain


from somewhere_else import Base as Foreign  # noqa: E402

Count = State[int]


class Plain(Foreign):
    blob: Foreign = None

    def run(self) -> Foreign:
        return self.blob


@spec()
@dataclass
class OnForeign(Foreign):  # E: unresolved-import
    n: Count = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1


@spec(init=Init(lambda s: s.n == 0))
@dataclass
class Aliased:
    m: Count  # E: no-init
    n: Count = 0

    def bump(self) -> Annotated[None, Action()]:
        self.n += 1
        self.m = self.n


aliased = Model(Aliased)


@dataclass(slots=True)  # E: misplaced-clause
@spec(init=Init(lambda s: s.n == 0))
class SlotsOver:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1


@spec(init=Init(lambda s: s.n == 0))
@dataclass(slots=True)
class SlotsUnder:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1


@dataclass(slots=False)
@spec(init=Init(lambda s: s.n == 0))
class NoSlotsOver:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1


@spec()
@State  # E: misplaced-clause
class RoleAsDecorator:
    n: State[int] = 0

    @Init  # E: misplaced-clause
    def inc(self) -> Annotated[None, Action()]:
        self.n += 1


@spec()  # E: misplaced-clause
def spec_on_a_function() -> None:
    pass


class Interface(Protocol):
    n: State[int]  # no default: what implements it gives one

    def inc(self) -> Annotated[None, Action(lambda s: prime(s.n) == s.n + 1)]: ...


@spec()
@dataclass
class Implemented(Interface):
    n: State[int] = 0


T = TypeVar("T")


class Holding(Protocol[T]):
    items: State[tuple[T, ...]]  # a generic Protocol's too

    def put(self) -> Annotated[None, Action(lambda s: prime(s.items) == s.items)]: ...


@spec()
@dataclass
class Held(Holding[int]):
    items: State[tuple[int, ...]] = ()
