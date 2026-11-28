"""A contract binds its function's parameters, and is checked over its domains only.

Expected:
    halve_model: PASS
    misbound_model: ERROR bad-binding
    no_domain_model: ERROR missing-domain
    empty_domain_model: ERROR vacuous
"""

from typing import Annotated

from temporal_typing import Ensures, Model, Requires, Where

Negative = Annotated[int, Where(lambda x: x < 0)]
Small = Annotated[int, Where(lambda x: 0 <= x < 100)]


def halve(n: Small) -> Annotated[int, Requires(lambda n: n % 2 == 0), Ensures(lambda n, result: result * 2 == n)]:
    if n > 1000:
        return 0  # a bug outside the domain: the checked model passes, for the domain it names
    return n // 2


def misbound(a: int) -> Annotated[int, Ensures(lambda x, result: result == x)]:
    return a


def negate(x: Negative) -> Annotated[int, Ensures(lambda x, result: result > 0)]:
    return -x


halve_model = Model(halve, domains={Small: range(0, 100)})
misbound_model = Model(misbound, domains={int: range(3)})
no_domain_model = Model(negate)
empty_domain_model = Model(negate, domains={Negative: []})
