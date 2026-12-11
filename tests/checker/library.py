"""Functions the actions of imported_contracts.py call: their contracts, and bodies a checker reads or does not.

``loads`` gives ``json.loads``, which no checker reads, a contract.
"""

import json
import re
from typing import Annotated

from temporal_typing import Ensures, Opaque, Requires


def parse_count(text: str) -> Annotated[int, Requires(lambda text: text != ""), Ensures(lambda result: 0 <= result <= 2)]:
    match = re.fullmatch(r"\d+", text)  # outside what a checker reads
    return min(int(match.group()), 2) if match else 0


def next_up(n: int) -> Annotated[int, Requires(lambda n: n >= 0), Ensures(lambda n, result: result == n + 1)]:
    return n + 1


def loads(text: str) -> Annotated[int, Opaque(json.loads), Requires(lambda text: text != ""), Ensures(lambda result: 0 <= result <= 2)]:
    """The contract of json.loads, where its text is a small count."""
    raise NotImplementedError
