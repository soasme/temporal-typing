"""Predicates: each construct outside the subset, each name that is not a value, each call that is not one."""

import enum
import math
from dataclasses import dataclass
from typing import Annotated

from nowhere import elsewhere

from temporal_typing import (
    Action,
    Fairness,
    Invariant,
    ModelValue,
    Pure,
    State,
    Where,
    always,
    choose,
    enabled,
    prime,
    spec,
    unchanged,
    weak_fairness,
)


class Color(enum.Enum):
    RED = 1


class Proc(ModelValue):
    pass


class Plain:
    pass


def positive(s: "Exprs") -> bool:
    return s.n > 0


def two_statements(s: "Exprs") -> bool:  # E: unsupported
    x = s.n
    return x > 0


def double(n: int) -> int:
    return n * 2


Pair = Annotated[int, Where(lambda x, y: True)]  # E: bad-binding


@spec(
    by_function=Invariant(positive),
    by_long_function=Invariant(two_statements),
    invert=Invariant(lambda s: ~s.n == 0),  # E: unsupported
    shift=Invariant(lambda s: s.n << 1 == 0),  # E: unsupported
    is_int=Invariant(lambda s: s.n is 3),  # E: unsupported
    is_none=Invariant(lambda s: s.n is not None),
    a_float=Invariant(lambda s: s.n == 1.5),  # E: unsupported
    an_ellipsis=Invariant(lambda s: s.n == ...),  # E: unsupported
    a_lambda=Invariant(lambda s: (lambda: 1) == 1),  # E: unsupported
    walrus=Invariant(lambda s: (m := s.n) > 0),  # E: unsupported
    an_fstring=Invariant(lambda s: f"{s.n}" == "1"),  # E: unsupported
    a_yield=Invariant(lambda s: (yield s.n)),  # E: unsupported
    a_class=Invariant(lambda s: Plain == 1),  # E: unsupported
    a_function=Invariant(lambda s: double == 1),  # E: unsupported
    unresolved=Invariant(lambda s: elsewhere == 1),  # E: unresolved-import
    unresolved_attribute=Invariant(lambda s: elsewhere.x == 1),  # E: unresolved-import
    not_an_expression=Invariant(lambda s: spec() == 1),  # E: unsupported
    a_module=Invariant(lambda s: math == 1),  # E: unsupported
    a_builtin=Invariant(lambda s: len == 1),  # E: unsupported
    operator_uncalled=Invariant(lambda s: s.total == 0),  # E: unsupported
    action_as_value=Invariant(lambda s: s.inc == 0),  # E: unsupported
    method_as_value=Invariant(lambda s: s.helper == 0),  # E: unsupported
    enum_member=Invariant(lambda s: Color.RED == Color.RED),
    enum_missing=Invariant(lambda s: Color.BLUE == Color.RED),  # E: unknown-name
    module_attribute=Invariant(lambda s: math.pi == 3),  # E: unsupported
    value_attribute=Invariant(lambda s: s.xs.real == 0),  # E: unsupported
    unpacking=Invariant(lambda s: all(a < b for a, b in s.pairs)),
    bad_target=Invariant(lambda s: all(True for s.n in s.xs)),  # E: unsupported
    star_call=Invariant(lambda s: max(*s.xs) > 0),  # E: unsupported
    keyword_operator=Invariant(lambda s: s.scaled(k=2) > 0),  # E: unsupported bad-arity
    unknown_call=Invariant(lambda s: s.nothing() > 0),  # E: unknown-name
    method_call=Invariant(lambda s: s.helper() == 0),  # E: unsupported
    field_call=Invariant(lambda s: s.n() == 0),  # E: unsupported
    keyword_builtin=Invariant(lambda s: len(s.xs, x=1) == 0),  # E: unsupported
    model_value=Invariant(lambda s: Proc("p") != Proc("q")),
    bad_model_value=Invariant(lambda s: Proc(1) != Proc("q")),  # E: unsupported
    a_constructor=Invariant(lambda s: Plain() == 1),  # E: unsupported
    keyword_function=Invariant(lambda s: double(n=1) == 2),  # E: unsupported bad-arity
    mutates=Invariant(lambda s: s.xs.append(1) is None),  # E: unsupported
    value_method=Invariant(lambda s: s.xs.count(1) >= 0),
    unknown_method=Invariant(lambda s: s.xs.upper() == 0),  # E: unsupported
    unresolved_call=Invariant(lambda s: elsewhere() == 0),  # E: unresolved-import
    unknown_function=Invariant(lambda s: missing() == 0),  # E: unknown-name
    a_print=Invariant(lambda s: print(s.n) is None),  # E: unsupported
    fair_keyword=Fairness(lambda s: weak_fairness(s.inc(), by=1)),  # E: unsupported
    fair_nothing=Fairness(lambda s: weak_fairness()),  # E: bad-arity
    fair_on=Fairness(lambda s: weak_fairness(s.inc(), on=s.n)),
    fair_on_step=Fairness(lambda s: weak_fairness(s.inc(), on=prime(s.n))),  # E: level-error
    fair_unknown=Fairness(lambda s: weak_fairness(s.nothing())),  # E: unknown-name
    fair_field=Fairness(lambda s: weak_fairness(s.total())),  # E: unsupported
    temporal_keyword=Invariant(lambda s: always(s.n > 0, x=1)),  # E: unsupported  E: level-error
    unchanged_step=Invariant(lambda s: unchanged(prime(s.n))),  # E: level-error level-error level-error
    enabled_nothing=Invariant(lambda s: enabled()),  # E: bad-arity
    choose_one=Invariant(lambda s: choose(s.xs) >= 0),
    choose_where=Invariant(lambda s: choose(s.xs, lambda x: x > s.n) >= 0),
    choose_not_lambda=Invariant(lambda s: choose(s.xs, 1) >= 0),  # E: unsupported
    choose_nothing=Invariant(lambda s: choose() >= 0),  # E: bad-arity
)
@dataclass
class Exprs:
    n: State[int] = 0
    xs: State[tuple[int, ...]] = ()
    pairs: State[tuple[tuple[int, int], ...]] = ()
    p: State[Pair] = 0

    def inc(self) -> Annotated[None, Action()]:
        self.n += 1

    def helper(self) -> int:
        return self.n

    def total(self) -> Pure[int]:
        return self.n

    def scaled(self, k: int) -> Pure[int]:
        return self.n * k
