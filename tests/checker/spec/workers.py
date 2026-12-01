"""Equivalent Python tests for manyan/tests/spec/workers.

Wide 3D grids whose BFS levels spread across multiple worker threads/processes:
grid (invariant + fairness + liveness), grid_action (ActionInvariant violation),
grid_deadlock (interior deadlock), grid_error (runtime error in wide level),
grid_invariant (invariant violation in wide level), and grid_strings (dynamic
strings across states).

Expected:
    grid_pass: PASS
    grid_action_fail: FAIL action-invariant steady
    grid_deadlock_fail: FAIL deadlock
    grid_error_fail: FAIL runtime inc_x
    grid_invariant_fail: FAIL invariant low
    grid_strings_fail: FAIL invariant short
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    ActionInvariant,
    Fairness,
    Invariant,
    Model,
    Property,
    State,
    eventually,
    prime,
    spec,
    weak_fairness,
)


# -- grid (pass with invariant + fairness + liveness) -----------------------


@spec(
    bounded=Invariant(lambda s: s.x + s.y + s.z <= 24),
    fair=Fairness(
        lambda s: weak_fairness(s.inc_x())
        and weak_fairness(s.inc_y())
        and weak_fairness(s.inc_z())
    ),
    corner=Property(lambda s: eventually(s.x + s.y + s.z == 24)),
)
@dataclass
class GridPass:
    x: State[int] = 0
    y: State[int] = 0
    z: State[int] = 0

    def inc_x(self) -> Annotated[None, Action()]:
        if self.x >= 8:
            raise ValueError("max")
        self.x += 1

    def inc_y(self) -> Annotated[None, Action()]:
        if self.y >= 8:
            raise ValueError("max")
        self.y += 1

    def inc_z(self) -> Annotated[None, Action()]:
        if self.z >= 8:
            raise ValueError("max")
        self.z += 1

    def stay_corner(self) -> Annotated[None, Action()]:
        if self.x + self.y + self.z != 24:
            raise ValueError("not at corner")


grid_pass = Model(GridPass)


# -- grid_action ------------------------------------------------------------


@spec(steady=ActionInvariant(lambda s: not (prime(s.x) > s.x and s.y == 5 and s.z == 6)))
@dataclass
class GridAction:
    x: State[int] = 0
    y: State[int] = 0
    z: State[int] = 0

    def inc_x(self) -> Annotated[None, Action()]:
        if self.x >= 8:
            raise ValueError("max")
        self.x += 1

    def inc_y(self) -> Annotated[None, Action()]:
        if self.y >= 8:
            raise ValueError("max")
        self.y += 1

    def inc_z(self) -> Annotated[None, Action()]:
        if self.z >= 8:
            raise ValueError("max")
        self.z += 1


grid_action_fail = Model(GridAction, check_deadlock=False)


# -- grid_deadlock ----------------------------------------------------------


@spec()
@dataclass
class GridDeadlock:
    x: State[int] = 0
    y: State[int] = 0
    z: State[int] = 0

    def inc_x(self) -> Annotated[None, Action()]:
        if (self.x + self.y + self.z == 12 and self.y == 5) or self.x >= 8:
            raise ValueError("blocked")
        self.x += 1

    def inc_y(self) -> Annotated[None, Action()]:
        if (self.x + self.y + self.z == 12 and self.y == 5) or self.y >= 8:
            raise ValueError("blocked")
        self.y += 1

    def inc_z(self) -> Annotated[None, Action()]:
        if (self.x + self.y + self.z == 12 and self.y == 5) or self.z >= 8:
            raise ValueError("blocked")
        self.z += 1


grid_deadlock_fail = Model(GridDeadlock, check_deadlock=True)


# -- grid_error -------------------------------------------------------------


@spec()
@dataclass
class GridError:
    x: State[int] = 0
    y: State[int] = 0
    z: State[int] = 0

    def inc_x(self) -> Annotated[None, Action()]:
        if self.x >= 8:
            raise ValueError("max")
        d = 0 if (self.x + self.y + self.z == 13 and self.z == 4) else 1
        self.y = self.y // d
        self.x += 1

    def inc_y(self) -> Annotated[None, Action()]:
        if self.y >= 8:
            raise ValueError("max")
        self.y += 1

    def inc_z(self) -> Annotated[None, Action()]:
        if self.z >= 8:
            raise ValueError("max")
        self.z += 1


grid_error_fail = Model(GridError, check_deadlock=False)


# -- grid_invariant ---------------------------------------------------------


@spec(low=Invariant(lambda s: not (s.x + s.y + s.z == 14 and s.z == 4)))
@dataclass
class GridInvariant:
    x: State[int] = 0
    y: State[int] = 0
    z: State[int] = 0

    def inc_x(self) -> Annotated[None, Action()]:
        if self.x >= 8:
            raise ValueError("max")
        self.x += 1

    def inc_y(self) -> Annotated[None, Action()]:
        if self.y >= 8:
            raise ValueError("max")
        self.y += 1

    def inc_z(self) -> Annotated[None, Action()]:
        if self.z >= 8:
            raise ValueError("max")
        self.z += 1


grid_invariant_fail = Model(GridInvariant, check_deadlock=False)


# -- grid_strings -----------------------------------------------------------


@spec(short=Invariant(lambda s: len(s.s) < 6 or s.x + s.y < 9))
@dataclass
class GridStrings:
    x: State[int] = 0
    y: State[int] = 0
    z: State[int] = 0
    s: State[str] = "a"

    def inc_x(self) -> Annotated[None, Action()]:
        if self.x >= 8:
            raise ValueError("max")
        self.x += 1

    def inc_y(self) -> Annotated[None, Action()]:
        if self.y >= 8:
            raise ValueError("max")
        self.y += 1

    def inc_z(self) -> Annotated[None, Action()]:
        if self.z >= 8:
            raise ValueError("max")
        self.z += 1
        self.s = self.s + "b"


grid_strings_fail = Model(GridStrings, check_deadlock=False)
