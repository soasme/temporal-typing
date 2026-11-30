from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Constant, Model, Refines, State, spec

from abstract import Tally


@spec()
@dataclass
class Votes:
    cap: Constant[int] = 3
    yes: State[int] = 0
    no: State[int] = 0

    def vote_yes(self) -> Annotated[None, Action()]:
        if self.yes + self.no < self.cap:
            self.yes += 1

    def refines_tally(self) -> Refines[Tally]:
        return Refines(total=self.yes + self.no)

    def quoted(self) -> "Refines[Tally]":
        return Refines(total=self.no + self.yes)

    def forgets_total(self) -> Refines[Tally]:  # E: missing-mapping
        return Refines()

    def maps_unknown(self) -> Refines[Tally]:
        return Refines(total=self.yes, votes=self.no)  # E: unknown-name

    def maps_badly(self) -> Refines[Tally]:
        return Refines(total=self.maybe)  # E: unknown-name

    def not_a_mapping(self) -> Refines[Tally]:  # E: unsupported
        total = self.yes
        return Refines(total=total)

    def refines_nothing(self) -> Refines[Model]:  # E: unknown-name
        return Refines()


@spec()
@dataclass
class NoCap:
    n: State[int] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1

    def refines_tally(self) -> Refines[Tally]:  # E: missing-mapping
        return Refines(total=self.n)


votes = Model(Votes)
