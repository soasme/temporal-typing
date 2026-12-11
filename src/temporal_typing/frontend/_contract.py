"""Building a contract: a module-level function's Requires and Ensures, and its body, checked unless it is Opaque."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from . import ir
from ._load import Def, External, Unresolved
from ._syntax import param_names
from ._vocab import CLAUSES, FUNCTION_CLAUSES, Level

if TYPE_CHECKING:
    from ._scan import Scanner


def build_contract(scanner: Scanner, d: Def, unread: str | None = None) -> ir.Contract | None:
    """The contract of the function ``d``, or None if it has no ``Requires``, ``Ensures`` or ``Opaque``.

    With ``unread``, why a checker does not read its body, the body is not
    read and the contract is trusted, as an opaque one's is.
    """
    fn = d.node
    assert isinstance(fn, ast.FunctionDef)
    module = d.module
    if fn.returns is None:
        return None
    a = scanner.types.annotation(module, fn.returns)
    clauses = [(name, call) for name, call in a.meta]
    if not any(name in FUNCTION_CLAUSES for name, _ in clauses):
        for name, call in clauses:
            where = "in the class's @spec" if name in CLAUSES else "on an action method"
            scanner.error(module, call, "misplaced-clause", f"{name} goes {where}, not on a function")
        return None
    for name, call in clauses:
        if name not in FUNCTION_CLAUSES:
            scanner.error(module, call, "misplaced-clause", f"a function takes Requires, Ensures and Opaque, not {name}")
    opaques = [call for name, call in clauses if name == "Opaque"]
    for call in opaques[1:]:
        scanner.error(module, call, "duplicate-clause", f"{fn.name} has Opaque twice")
    stands_for: str | None = None
    for call in opaques:
        if call.keywords or len(call.args) > 1:
            scanner.error(
                module, call, "bad-clause", "Opaque takes the function it stands for, or nothing: Opaque(json.loads), Opaque()"
            )
        elif call.args:
            target = scanner.loader.resolve(module, call.args[0])
            if isinstance(target, (External, Unresolved)):
                stands_for = target.qualname
            else:
                scanner.error(
                    module,
                    call,
                    "bad-clause",
                    f"Opaque({ast.unparse(call.args[0])}) stands for a function of a module a checker does not read, "
                    "as the standard library's or a package's; this one it reads, or is not a function",
                )
    params = scanner.types.params(module, fn, skip_receiver=False)
    names = set(param_names(fn))
    requires: list[ir.Predicate] = []
    ensures: list[ir.Predicate] = []
    for name, call in clauses:
        if name not in ("Requires", "Ensures"):
            continue
        pred = scanner.types.predicate(module, call, name)
        if pred is None:
            continue
        allowed = names | ({"result"} if name == "Ensures" else set())
        label = f"the {name} of {fn.name}"
        if scanner.checker.bind(pred, state=False, allowed=allowed, label=label):
            scanner.checker.predicate(pred, label, Level.CONSTANT, names=dict.fromkeys(pred.params, Level.CONSTANT))
        (requires if name == "Requires" else ensures).append(pred)
    for p in params:
        scanner.checker.wheres(p.type, f"{fn.name}'s parameter {p.name}")
    returns = a.type or ir.TypeRef("none")
    scanner.checker.wheres(returns, f"{fn.name}'s result")
    if not opaques and unread is None:  # an opaque function's body is not read
        scanner.checker.function(d)
    contract = ir.Contract(
        fn.name,
        d.qualname,
        module.name,
        tuple(params),
        returns,
        tuple(requires),
        tuple(ensures),
        fn,
        module.at(fn),
        bool(opaques) or unread is not None,
        stands_for,
        unread,
    )
    return contract
