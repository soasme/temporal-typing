"""Outer specification wrapping AssumeInner (manyan tests/spec/modules/assume_instance)."""

from dataclasses import dataclass
from typing import Annotated

from assume_inner import AssumeInner

from temporal_typing import Action, Assume, Constant, Refines, State, spec


@spec(non_empty=Assume(lambda s: len(s.nodes) > 0))
@dataclass
class AssumeOuter(AssumeInner):
    pass


@spec(non_empty=Assume(lambda s: len(s.nodes) > 0))
@dataclass
class AssumeOuterRefines:
    nodes: Constant[frozenset[int]]
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x < 2:
            self.x += 1

    def refines_inner(self) -> Refines[AssumeInner]:
        return Refines(nodes=self.nodes, x=self.x)
