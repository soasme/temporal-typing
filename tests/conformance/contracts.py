"""Function contracts: Requires and Ensures on a module-level function."""

from typing import Annotated

from temporal_typing import Action, Ensures, Invariant, Model, Requires, Where, prime

Nat = Annotated[int, Where(lambda n: n >= 0)]


def halve(n: Nat) -> Annotated[int, Requires(lambda n: n % 2 == 0), Ensures(lambda n, result: result * 2 == n)]:
    return n // 2


def unbound(n: int) -> Annotated[int, Requires(lambda m: m > 0)]:  # E: bad-binding
    return n


def no_result(n: int) -> Annotated[int, Requires(lambda n, result: result > 0)]:  # E: bad-binding
    return n


def stepping(n: int) -> Annotated[int, Ensures(lambda n, result: prime(n) == result)]:  # E: level-error
    return n


def acting(n: int) -> Annotated[int, Action(), Ensures(lambda n, result: True)]:  # E: misplaced-clause
    return n


def only_invariant(n: int) -> Annotated[int, Invariant(lambda n: True)]:  # E: misplaced-clause
    return n


def untyped(n) -> Annotated[int, Ensures(lambda n, result: True)]:  # E: missing-type
    return 0


def mutating(xs: list[int]) -> Annotated[int, Ensures(lambda xs, result: result >= 0)]:
    xs.append(0)  # E: unsupported
    return len(xs)


def scaled(n: int, *, by: int) -> Annotated[int, Ensures(lambda n, by, result: result == n * by)]:
    return n * by


def keyword_only(n: int, *, k: int = 1) -> int:  # E: unsupported
    return n + k


def calls_keyword_only(n: int) -> Annotated[int, Ensures(lambda n, result: result == keyword_only(n))]:
    return n + 1


halve_model = Model(halve, domains={Nat: range(10)})
scaled_model = Model(scaled, domains={int: range(3)})
halve_missing = Model(halve)  # E: missing-domain
halve_extras = Model(halve, domains={Nat: range(10)}, actions=["x"])  # E: bad-model
plain_model = Model(prime)  # E: bad-model
