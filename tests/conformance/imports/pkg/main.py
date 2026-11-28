from absent_package import Thing
from temporal_typing import Model, Nope  # E: unknown-name
from typing import Annotated, Unheard  # E: unknown-name
from typing_extensions import TypeIs, Unheard_of  # E: unknown-name

from . import lib
from .lib import LIMIT, Counter, nothing  # E: unknown-name
from .... import far  # E: unresolved-import

counted = Model(Counter, state_constraint=lambda s: s.n < LIMIT)
via_module = Model(lib.Counter, state_constraint=lambda s: s.n < lib.LIMIT)
external = Model(Thing)  # E: unresolved-import
bad_constraint = Model(Counter, state_constraint=lambda s: s.m < 3)  # E: unknown-name
