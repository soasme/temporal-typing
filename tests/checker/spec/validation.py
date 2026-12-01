"""Equivalent Python tests for manyan/tests/spec/validation (ValidationTestSuite).

Covers boolean/logical operators (and_not, or_not, not_not, imply_not, eq_not,
ne_not, if_cond_not, if_then_not, if_else_not), assume_bool_false, boxed_not,
choose_not, domain_prime, enabled_extends, quantifiers (exists_not, forall_not),
in_set_empty, not_in_set_empty, num_ops with zero, seq ops (append, concat,
empty indexing/tail), set ops (diff, intersect, subset_eq, union), and symmetry
(symmetry_symm1_i_pos_p_neg, symmetry_symm2).

Expected:
    and_not_fail: FAIL invariant inv
    or_not_pass: PASS
    not_not_fail: FAIL invariant inv
    imply_not_fail: FAIL invariant inv
    eq_not_pass: PASS
    ne_not_fail: FAIL invariant inv
    if_cond_not_fail: FAIL invariant inv
    if_then_not_pass: PASS
    if_else_not_pass: PASS
    assume_bool_false_fail: FAIL assumption a
    boxed_not_fail: FAIL action-invariant prop
    choose_not_fail: FAIL runtime step
    domain_prime_pass: PASS
    quantifiers_val_pass: PASS
    in_set_empty_fail: FAIL invariant inv
    not_in_set_empty_pass: PASS
    num_ops_val_pass: PASS
    num_plus_zero_fail: FAIL invariant inv
    seq_val_pass: PASS
    seq_tail_empty_fail: FAIL runtime step
    set_val_pass: PASS
    symmetry_action_fail: FAIL action-invariant prop_neg
    symmetry_deadlock_fail: FAIL deadlock
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import (
    Action,
    ActionInvariant,
    Assume,
    Constant,
    Init,
    Invariant,
    Model,
    ModelValue,
    State,
    Symmetry,
    choose,
    implies,
    prime,
    spec,
)


# -- boolean / logic validation ---------------------------------------------


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class AndNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = (not self.x) and False


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class OrNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = (not self.x) or True


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class NotNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = not (not False)


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class ImplyNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action(lambda s: prime(s.x) == (not s.x) and prime(s.y) == implies(not False, False))]:
        ...


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class EqNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = (not False) == True


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class NeNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = (not False) != True


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class IfCondNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = False if (not False) else True


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class IfThenNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = (not False) if True else False


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class IfElseNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = False if False else (not False)


and_not_fail = Model(AndNot)
or_not_pass = Model(OrNot)
not_not_fail = Model(NotNot)
imply_not_fail = Model(ImplyNot)
eq_not_pass = Model(EqNot)
ne_not_fail = Model(NeNot)
if_cond_not_fail = Model(IfCondNot)
if_then_not_pass = Model(IfThenNot)
if_else_not_pass = Model(IfElseNot)


# -- assume_bool_false, boxed_not, choose_not, domain_prime -----------------


@spec(a=Assume(lambda s: False))
@dataclass
class AssumeBoolFalse:
    x: State[bool] = True

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(prop=ActionInvariant(lambda s: not s.x))
@dataclass
class BoxedNot:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        old_x = self.x
        self.x = not old_x
        self.y = old_x


@spec()
@dataclass
class ChooseNot:
    x: State[bool] = True

    def step(self) -> Annotated[None, Action(lambda s: prime(s.x) == choose((True,), lambda v: not v))]:
        ...


@spec(
    inv=Invariant(lambda s: implies(s.x, s.y)),
    prop=ActionInvariant(lambda s: implies(prime(s.x), prime(s.y))),
)
@dataclass
class DomainPrime:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[
        None,
        Action(
            lambda s: prime(s.x) == (not s.x)
            and prime(s.y) == (frozenset(prime({"S": "S"}).keys()) != frozenset({"Z"}))
        ),
    ]:
        ...


assume_bool_false_fail = Model(AssumeBoolFalse)
boxed_not_fail = Model(BoxedNot)
choose_not_fail = Model(ChooseNot)
domain_prime_pass = Model(DomainPrime)


# -- quantifiers, in_set_empty, num_ops, seq, set ---------------------------


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class QuantifiersVal:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = all(not False for _ in (1,)) and any(not False for _ in (1,))


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class InSetEmpty:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = 1 in frozenset()


@spec(inv=Invariant(lambda s: implies(s.x, s.y)))
@dataclass
class NotInSetEmpty:
    x: State[bool] = True
    y: State[bool] = True

    def step(self) -> Annotated[None, Action()]:
        self.x = not self.x
        self.y = 1 not in frozenset()


@spec(
    inv=Invariant(
        lambda s: (0 // 1 == 0)
        and (0 % 1 == 0)
        and (0 * 5 == 0)
        and (0 - 0 == 0)
        and (0**1 == 0)
        and (0 <= 0)
        and (0 < 1)
        and (-0 == 0)
        and s.ok
    )
)
@dataclass
class NumOpsVal:
    ok: State[bool] = True

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec(inv=Invariant(lambda s: s.n == 0))
@dataclass
class NumPlusZeroFail:
    n: State[int] = 0

    def step(self) -> Annotated[None, Action()]:
        self.n = self.n + 1


@spec(
    inv=Invariant(
        lambda s: (() + (1,) == (1,))
        and ((1,) + (2,) == (1, 2))
        and (len((1, 2)) == 2)
        and s.t == (1, 2)
    )
)
@dataclass
class SeqVal:
    t: State[tuple[int, ...]] = (1, 2)

    def stay(self) -> Annotated[None, Action()]:
        pass


@spec()
@dataclass
class SeqTailEmpty:
    t: State[tuple[int, ...]] = ()

    def step(self) -> Annotated[None, Action()]:
        _ = self.t[0]


@spec(
    inv=Invariant(
        lambda s: (frozenset({1, 2}) - frozenset({2}) == frozenset({1}))
        and (frozenset({1}) & frozenset() == frozenset())
        and (frozenset({1}) <= frozenset({1, 2}))
        and (frozenset({1}) | frozenset({2}) == frozenset({1, 2}))
    )
)
@dataclass
class SetVal:
    x: State[int] = 0

    def stay(self) -> Annotated[None, Action()]:
        pass


quantifiers_val_pass = Model(QuantifiersVal)
in_set_empty_fail = Model(InSetEmpty)
not_in_set_empty_pass = Model(NotInSetEmpty)
num_ops_val_pass = Model(NumOpsVal)
num_plus_zero_fail = Model(NumPlusZeroFail)
seq_val_pass = Model(SeqVal)
seq_tail_empty_fail = Model(SeqTailEmpty)
set_val_pass = Model(SetVal)


# -- symmetry validation (symmetry_symm1_i_pos_p_neg, symmetry_symm2) -------


class SymVal(ModelValue):
    pass


SV = frozenset({SymVal("a"), SymVal("b")})


@spec(
    inv_pos=Invariant(lambda s: s.cur is None or s.cur in s.vals),
    prop_neg=ActionInvariant(lambda s: prime(s.cur) == s.cur),
)
@dataclass
class SymActionFail:
    vals: Constant[frozenset[SymVal]]
    cur: State[SymVal | None] = None

    def pick(self, v: SymVal) -> Annotated[None, Action()]:
        self.cur = v


@spec(init=Init(lambda s: s.cur in s.vals))
@dataclass
class SymDeadlock:
    vals: Constant[frozenset[SymVal]]
    cur: State[SymVal]

    def stop(self) -> Annotated[None, Action()]:
        raise ValueError("deadlock")


symmetry_action_fail = Model(
    SymActionFail,
    constants={"vals": Symmetry(SV)},
    domains={SymVal: SV},
)
symmetry_deadlock_fail = Model(
    SymDeadlock,
    constants={"vals": Symmetry(SV)},
    check_deadlock=True,
)
