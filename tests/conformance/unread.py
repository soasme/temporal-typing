"""What is refused is still known: a field whose type has no meaning or does not read is still a variable a method writes and a
constant a model binds, and an action without a transition is still the action an override overrides."""

from dataclasses import dataclass
from typing import Annotated, Protocol

from temporal_typing import Action, Constant, Model, State, spec


class Plain:
    pass


@spec()
@dataclass
class Opaque:
    x: State[Plain] = 0  # E: unsupported
    k: Constant[Plain]  # E: unsupported
    d: State[dict] = None  # E: unsupported
    n: State[int] = 0

    def go(self) -> Annotated[None, Action()]:
        self.n = 0

    def touch(self) -> None:  # W: unannotated-mutator
        self.x = 1

    def clear(self) -> None:  # W: unannotated-mutator
        self.d = None


unbound = Model(Opaque)  # E: unbound-constant
bound = Model(Opaque, constants={"k": 1})


class Base(Protocol):
    n: State[int] = 0

    def go(self) -> Annotated[None, Action()]: ...  # E: no-transition


@spec()
@dataclass
class Child(Base):
    def go(self) -> Annotated[None, Action()]: ...  # E: no-transition  E: duplicate-clause


child = Model(Child)
