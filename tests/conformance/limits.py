"""Inputs built to be slow: each must load in time, with a diagnostic where one is due."""

from dataclasses import dataclass
from typing import Annotated, Union

from temporal_typing import Action, Model, State, Where, spec

v0 = 1
v1 = (v0, v0)
v2 = (v1, v1)
v3 = (v2, v2)
v4 = (v3, v3)
v5 = (v4, v4)
v6 = (v5, v5)
v7 = (v6, v6)
v8 = (v7, v7)
v9 = (v8, v8)
v10 = (v9, v9)
v11 = (v10, v10)
v12 = (v11, v11)
v13 = (v12, v12)
v14 = (v13, v13)
v15 = (v14, v14)
v16 = (v15, v15)
v17 = (v16, v16)
v18 = (v17, v17)
v19 = (v18, v18)  # E: unsupported
v20 = (v19, v19)
v21 = (v20, v20)
v22 = (v21, v21)
v23 = (v22, v22)
v24 = (v23, v23)
v25 = (v24, v24)
v26 = (v25, v25)
v27 = (v26, v26)
v28 = (v27, v27)
v29 = (v28, v28)

T0 = Annotated[int, Where(lambda x: x > 0)]
T1 = Union[T0, T0]
T2 = Union[T1, T1]
T3 = Union[T2, T2]
T4 = Union[T3, T3]
T5 = Union[T4, T4]
T6 = Union[T5, T5]
T7 = Union[T6, T6]
T8 = Union[T7, T7]
T9 = Union[T8, T8]
T10 = Union[T9, T9]
T11 = Union[T10, T10]
T12 = Union[T11, T11]
T13 = Union[T12, T12]
T14 = Union[T13, T13]
T15 = Union[T14, T14]
T16 = Union[T15, T15]
T17 = Union[T16, T16]
T18 = Union[T17, T17]
T19 = Union[T18, T18]
T20 = Union[T19, T19]
T21 = Union[T20, T20]
T22 = Union[T21, T21]
T23 = Union[T22, T22]
T24 = Union[T23, T23]
T25 = Union[T24, T24]
T26 = Union[T25, T25]
T27 = Union[T26, T26]
T28 = Union[T27, T27]
T29 = Union[T28, T28]
Loop = Annotated[Again, Where(lambda x: x > 0)]  # E: unknown-name
Again = Loop  # E: unsupported


@spec()
@dataclass
class C:
    n: State[int] = 0

    def go(self, k: T29) -> Annotated[None, Action()]:
        self.n = 1

    def spin(self, k: Loop) -> Annotated[None, Action()]:
        self.n = 2


huge = Model(C, domains={int: [v29]})  # E: missing-domain
fine = Model(C, domains={int: [1]}, actions=['go'])
