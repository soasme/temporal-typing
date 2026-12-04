from dataclasses import dataclass
from typing import Annotated, Literal

from temporal_typing import Action, Invariant, Model, Requires, State, Where, spec

Status = Literal["idle", "running"]
Priority = Annotated[int, Where(lambda x: 1 <= x <= 3, "1..3")]


@spec(
    valid=Invariant(lambda s: s.status == "idle" or s.priority is not None),
)
@dataclass
class Worker:
    status: State[Status] = "idle"
    priority: State[Priority | None] = None

    def start(self, p: Priority) -> Annotated[None, Requires(lambda s: s.status == "idle"), Action()]:
        self.status = "running"
        self.priority = p

    def finish(self) -> Annotated[None, Requires(lambda s: s.status == "running"), Action()]:
        self.status = "idle"
        self.priority = None


worker_model = Model(Worker, domains={Priority: range(1, 4)})
