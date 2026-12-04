from typing import Annotated

from temporal_typing import Ensures, Model, Pure, Requires, Where, implies

NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]


def clamp(value: int, low: int, high: int) -> Annotated[
    Pure[int],
    Requires(lambda low, high: low <= high, "a non-empty interval"),
    Ensures(lambda value, low, high, result: low <= result <= high and implies(low <= value <= high, result == value)),
]:
    if value < low:
        return low
    if value > high:
        return high
    return value


def integer_sqrt(n: NonNegative) -> Annotated[
    Pure[NonNegative],
    Ensures(lambda n, result: result * result <= n < (result + 1) * (result + 1)),
]:
    lo, hi = 0, n
    while lo <= hi:
        mid = (lo + hi) // 2
        if mid * mid <= n:
            lo = mid + 1
        else:
            hi = mid - 1
    return hi


clamp_model = Model(clamp, domains={int: range(-3, 4)})
sqrt_model = Model(integer_sqrt, domains={NonNegative: range(0, 50)})
