"""Functions main.py's actions call: a contract whose body is not read where they call it, and contracts of functions of other modules."""

import json
import re
from typing import Annotated

from temporal_typing import Ensures, Opaque, Requires


def parse(text: str) -> Annotated[int, Requires(lambda text: text != ""), Ensures(lambda result: result >= 0)]:
    return len(re.findall("x", text))  # E: unsupported


def loads(text: str) -> Annotated[int, Opaque(json.loads), Ensures(lambda result: result >= 0)]:
    raise NotImplementedError


def of_a_read_function(text: str) -> Annotated[int, Opaque(parse), Ensures(lambda result: result >= 0)]:  # E: bad-clause
    raise NotImplementedError


def of_two(text: str) -> Annotated[int, Opaque(json.loads, json.dumps)]:  # E: bad-clause
    raise NotImplementedError
