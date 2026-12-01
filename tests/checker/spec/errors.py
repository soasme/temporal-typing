"""Equivalent Python tests for manyan/tests/spec/errors.

Covers assume_false, assert, choose_none, div_zero (in body and invariant),
out-of-bounds tuple/list indexing (apply_tuple / tuple_source), missing dict
key (record_field), invariant_error, constraint_error, action_constraint_error,
and invariant_action_except (level-error).

Expected:
    assume_false_fail: FAIL assumption always_false
    assert_body_fail: FAIL assertion step
    choose_none_fail: FAIL runtime step
    div_zero_body_fail: FAIL runtime step
    div_zero_inv_fail: FAIL runtime
    index_oob_fail: FAIL runtime step
    missing_key_fail: FAIL runtime step
    invariant_error_fail: FAIL runtime
    state_constraint_error_fail: FAIL runtime
    action_constraint_error_fail: FAIL runtime
    invariant_action_level_err: ERROR level-error
    no_init_err: ERROR no-init
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Assume, Constant, Init, Invariant, Model, State, choose, prime, spec


# -- assume_false -----------------------------------------------------------


@spec(always_false=Assume(lambda s: s.k > 10))
@dataclass
class AssumeFalse:
    k: Constant[int] = 1
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


assume_false_fail = Model(AssumeFalse)


# -- assert -----------------------------------------------------------------


@spec()
@dataclass
class AssertFail:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        assert self.x < 2
        self.x += 1


assert_body_fail = Model(AssertFail)


# -- choose_none ------------------------------------------------------------


@spec()
@dataclass
class ChooseNone:
    x: State[int] = 0

    def step(self) -> Annotated[None, Action(lambda s: prime(s.x) == choose((1, 2, 3), lambda v: v > 10))]:
        ...


choose_none_fail = Model(ChooseNone)


# -- div_zero (in body and invariant) ---------------------------------------


@spec()
@dataclass
class DivZeroBody:
    x: State[int] = 2

    def step(self) -> Annotated[None, Action()]:
        self.x = self.x - 1
        _ = 10 // self.x


@spec(safe=Invariant(lambda s: (10 // s.x) >= 0))
@dataclass
class DivZeroInv:
    x: State[int] = 1

    def step(self) -> Annotated[None, Action()]:
        if self.x > 0:
            self.x -= 1


div_zero_body_fail = Model(DivZeroBody)
div_zero_inv_fail = Model(DivZeroInv, check_deadlock=False)


# -- index_oob & missing_key ------------------------------------------------


@spec()
@dataclass
class IndexOob:
    xs: State[tuple[int, ...]] = (10, 20)
    i: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        _ = self.xs[self.i]
        self.i += 1


@spec(
    bad_inv=Invariant(lambda s: s.xs[s.i] > 0),
)
@dataclass
class InvErr:
    xs: State[tuple[int, ...]] = (1,)
    i: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        if self.i < 2:
            self.i += 1


@spec(init=Init(lambda s: s.d == {"a": 1}))
@dataclass
class MissingKeyInit:
    d: State[dict[str, int]]
    k: State[str] = "a"

    def step(self) -> Annotated[None, Action()]:
        _ = self.d[self.k]
        self.k = "missing"


index_oob_fail = Model(IndexOob)
missing_key_fail = Model(MissingKeyInit)
invariant_error_fail = Model(InvErr, check_deadlock=False)


# -- constraint_error & action_constraint_error -----------------------------


@spec()
@dataclass
class ConstraintErr:
    x: State[int] = 1

    def step(self) -> Annotated[None, Action()]:
        self.x = 1 - self.x


state_constraint_error_fail = Model(
    ConstraintErr,
    state_constraint=lambda s: (10 // s.x) > 0,
    check_deadlock=False,
)
action_constraint_error_fail = Model(
    ConstraintErr,
    action_constraint=lambda s: (10 // prime(s.x)) > 0,
    check_deadlock=False,
)


# -- level-error & no-init --------------------------------------------------


@spec(bad_level=Invariant(lambda s: prime(s.x) == s.x))
@dataclass
class InvActionLevel:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec()
@dataclass
class Uninitialized:
    x: State[int]

    def stay(self) -> Annotated[None, Action()]:
        pass


invariant_action_level_err = Model(InvActionLevel)
no_init_err = Model(Uninitialized)
