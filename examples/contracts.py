"""Function contracts: each body is checked against its Requires and Ensures.

A function contract is checked over the domains its model gives; the result
holds for those arguments only.

Expected:
    sqrt_model: PASS
    search_model: PASS
    clamp_model: PASS
"""

from __future__ import annotations

from typing import Annotated, Optional

from temporal_typing import Ensures, Model, Pure, Requires, Where, implies

NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]
SortedInts = Annotated[
    tuple[int, ...],
    Where(lambda xs: all(xs[i] <= xs[i + 1] for i in range(len(xs) - 1)), "sorted"),
]


def integer_sqrt(n: NonNegative) -> Annotated[
    Pure[NonNegative],
    Ensures(lambda n, result: result * result <= n < (result + 1) * (result + 1)),
]:
    """The largest r with r * r <= n."""
    lo, hi = 0, n
    while lo <= hi:
        mid = (lo + hi) // 2
        if mid * mid <= n:
            lo = mid + 1
        else:
            hi = mid - 1
    return hi


def binary_search(xs: SortedInts, target: int) -> Annotated[
    Pure[Optional[NonNegative]],
    Ensures(
        lambda xs, target, result: (result is None and target not in xs)
        or (result is not None and xs[result] == target)
    ),
]:
    """An index of target in xs, or None."""
    lo, hi = 0, len(xs) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if xs[mid] == target:
            return mid
        if xs[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return None


def clamp(value: int, low: int, high: int) -> Annotated[
    Pure[int],
    Requires(lambda low, high: low <= high, "a non-empty interval"),
    Ensures(
        lambda value, low, high, result: low <= result <= high
        and implies(low <= value <= high, result == value)
    ),
]:
    """value, moved into [low, high]."""
    if value < low:
        return low
    if value > high:
        return high
    return value


sqrt_model = Model(integer_sqrt, domains={NonNegative: range(0, 50)})
search_model = Model(
    binary_search,
    domains={
        SortedInts: [(), (1,), (1, 3), (1, 3, 5), (2, 2, 4), (-1, 0, 0, 7)],
        int: range(-2, 8),
    },
)
clamp_model = Model(clamp, domains={int: range(-3, 4)})
