"""Refinement across files, abstract fairness included.

Expected:
    fair_votes: PASS
    lazy_votes: FAIL refinement fair
"""

from dataclasses import dataclass
from typing import Annotated

from abstract_counter import Tally

from temporal_typing import Action, Constant, Fairness, Model, Refines, State, spec, weak_fairness


@spec(fair=Fairness(lambda s: weak_fairness(s.vote())))
@dataclass
class FairVotes:
    cap: Constant[int] = 2
    votes: State[int] = 0

    def vote(self) -> Annotated[None, Action()]:
        if self.votes >= self.cap:
            raise ValueError("closed")
        self.votes += 1

    def refines_tally(self) -> Refines[Tally]:
        return Refines(total=self.votes)


@spec()
@dataclass
class LazyVotes:  # no fairness: it may stutter forever where Tally may not
    cap: Constant[int] = 2
    votes: State[int] = 0

    def vote(self) -> Annotated[None, Action()]:
        if self.votes >= self.cap:
            raise ValueError("closed")
        self.votes += 1

    def refines_tally(self) -> Refines[Tally]:
        return Refines(total=self.votes)


fair_votes = Model(FairVotes, check_deadlock=False)
lazy_votes = Model(LazyVotes, check_deadlock=False)
