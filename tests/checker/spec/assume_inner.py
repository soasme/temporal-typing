"""Inner specification for two-level Assume inheritance and refinement (manyan tests/spec/modules/assume_instance)."""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Assume, Constant, ModelValue, Pure, State, spec


def leader(r: int) -> Pure[int]:
    return 2


@spec(leader_in=Assume(lambda s: leader(1) in s.nodes))
@dataclass
class AssumeInner:
    nodes: Constant[frozenset[int]]
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.x < 2:
            self.x += 1


class NodeId(ModelValue):
    pass
