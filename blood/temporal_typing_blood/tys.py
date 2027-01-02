"""Blood's types as the front-end knows them, and how the IR names them."""

from __future__ import annotations

from dataclasses import dataclass, field

INTS: dict[str, tuple[int, int]] = {
    "u8": (0, 2**8 - 1),
    "u16": (0, 2**16 - 1),
    "u32": (0, 2**32 - 1),
    "u64": (0, 2**64 - 1),
    "i8": (-(2**7), 2**7 - 1),
    "i16": (-(2**15), 2**15 - 1),
    "i32": (-(2**31), 2**31 - 1),
    "i64": (-(2**63), 2**63 - 1),
}
"""The integer types, with their bounds: each operator past them traps."""


@dataclass(frozen=True)
class Ty:
    """`kind` is int, bool, str, unit, vec, option, tuple, struct or enum.

    An int has its type's name, or none when it is a literal not yet given one. A struct or enum
    has its qualified name. `wheres` are the rules a refinement, `type P = u64 where ...`, adds,
    as (type name, rule expression) of the type as written.
    """

    kind: str
    name: str = ""
    args: tuple[Ty, ...] = ()
    alias: str = ""
    wheres: tuple[tuple[str, dict], ...] = field(default=(), compare=False)

    @property
    def is_int(self) -> bool:
        return self.kind == "int"

    def range(self) -> list[int] | None:
        """The bounds an operator of the type checks, as the IR's 64 bits hold them."""
        if self.kind != "int" or self.name not in INTS:
            return None
        lo, hi = INTS[self.name]
        return [max(lo, -(2**63)), min(hi, 2**63 - 1)]


INT = Ty("int")
BOOL = Ty("bool")
STR = Ty("str")
UNIT = Ty("unit")


def ir(ty: Ty, cases: dict[str, list[tuple[str, list[Ty]]]]) -> dict:
    """The IR type (docs/ir.md §2) of `ty`; `cases` are the enums' variants by name."""
    name = {"name": ty.alias or ty.name} if ty.alias or ty.kind in ("int", "vec") else {}
    match ty.kind:
        case "int":
            return {"t": "int", **name}
        case "bool":
            return {"t": "bool"}
        case "str":
            return {"t": "str"}
        case "unit":
            return {"t": "none", "name": "()"}
        case "vec":
            return {"t": "seq", "of": ir(ty.args[0], cases), **name}
        case "tuple":
            return {"t": "tuple", "of": [ir(t, cases) for t in ty.args]}
        case "option":
            some = [ir(ty.args[0], cases)]
            return {"t": "variants", "name": "Option", "cases": [{"tag": "None", "of": []}, {"tag": "Some", "of": some}]}
        case "enum":
            return {
                "t": "variants",
                "name": ty.name.rpartition(".")[2],
                "cases": [{"tag": tag, "of": [ir(t, cases) for t in of]} for tag, of in cases[ty.name]],
            }
    raise AssertionError(ty.kind)
