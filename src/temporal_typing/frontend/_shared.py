"""What reading a class and its clauses shares: a class's own declarations, and the checks of parameters, predicates and Where."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import ir
from ._load import Def, Module
from ._subset import Scope, drop_docstring
from ._values import Annotation
from ._vocab import Level

if TYPE_CHECKING:
    from ._scan import Scanner


@dataclass
class RawMethod:
    name: str
    node: ast.FunctionDef
    annotation: Annotation
    is_property: bool
    decorated: bool


@dataclass
class RawClass:
    d: Def
    clauses: dict[str, tuple[str, ast.Call]] = field(default_factory=dict)
    fields: dict[str, tuple[ast.AnnAssign, Annotation]] = field(default_factory=dict)
    methods: dict[str, RawMethod] = field(default_factory=dict)
    bases: list[Def] = field(default_factory=list)
    unread: list[tuple[ast.expr, str]] = field(default_factory=list)
    """Bases imported from modules no search root holds."""
    is_protocol: bool = False
    declares: bool = False


@dataclass
class Members:
    """The merged members of a specification class, as the subset checker sees them."""

    kinds: dict[str, str] = field(default_factory=dict)
    arities: dict[str, tuple[int, int]] = field(default_factory=dict)

    def kind(self, name: str) -> str | None:
        return self.kinds.get(name)

    def arity(self, name: str) -> tuple[int, int]:
        return self.arities.get(name, (0, 0))


def params_of(scanner: Scanner, module: Module, fn: ast.FunctionDef, skip_receiver: bool) -> list[ir.Param]:
    a = fn.args
    params = [*a.posonlyargs, *a.args]
    if skip_receiver:
        params = params[1:]
    if a.vararg or a.kwarg:
        scanner.error(module, fn, "unsupported", f"{fn.name} takes no *args or **kwargs")
    params += a.kwonlyargs
    out = []
    for p in params:
        if p.annotation is None:
            scanner.error(module, p, "missing-type", f"{fn.name}'s parameter {p.arg} has no type")
            continue
        t = scanner.types.type(module, p.annotation)
        if t is not None:
            if t.kind == "class":
                scanner.error(
                    module,
                    p.annotation,
                    "unsupported",
                    f"a {t} has no meaning a checker can give it; use values, tuples, sets and dicts",
                )
            out.append(ir.Param(p.arg, t, module.at(p)))
    return out


def arg_names(fn: ast.FunctionDef) -> list[str]:
    a = fn.args
    return [p.arg for p in [*a.posonlyargs, *a.args, *a.kwonlyargs]]


def bind(scanner: Scanner, p: ir.Predicate, *, receiver: bool, allowed: set[str], label: str) -> bool:
    """Check a predicate's parameters bind: the state first if ``receiver``, then names in ``allowed``."""
    module = scanner.loader.by_name.get(p.module)
    assert module is not None
    params = list(p.params)
    ok = True
    if receiver:
        if not params:
            scanner.report.add(p.location, "bad-binding", f"{label} takes the state as its first parameter")
            return False
        params = params[1:]
    for name in params:
        if name not in allowed:
            want = ", ".join(sorted(allowed)) or "nothing else"
            scanner.report.add(p.location, "bad-binding", f"{label}: the parameter {name!r} binds nothing; it may take {want}")
            ok = False
    if len(set(p.params)) != len(p.params):
        scanner.report.add(p.location, "bad-binding", f"{label} names a parameter twice")
        ok = False
    return ok


def predicate_expr(scanner: Scanner, p: ir.Predicate) -> ast.expr | None:
    """A predicate's expression: the lambda's body, or the function's one ``return``."""
    if isinstance(p.node, ast.Lambda):
        return p.node.body
    body = drop_docstring(p.node.body)
    if len(body) == 1 and isinstance(body[0], ast.Return) and body[0].value is not None:
        return body[0].value
    scanner.report.add(p.location, "unsupported", f"the predicate function {p.node.name} is one return statement")
    return None


def check_predicate(scanner: Scanner, scope: Scope, p: ir.Predicate) -> None:
    expr = predicate_expr(scanner, p)
    if expr is not None:
        module = scanner.loader.by_name.get(p.module)
        if module is not None:
            scope.module = module
        scanner.checker.expression(scope, expr)


def check_wheres(scanner: Scanner, t: ir.TypeRef, label: str) -> None:
    for w in t.wheres:
        if len(w.params) != 1:
            scanner.report.add(w.location, "bad-binding", f"a Where on {label} takes one parameter, the value")
            continue
        module = scanner.loader.by_name[w.module]
        scope = Scope(module, f"the Where on {label}", Level.CONSTANT, names={w.params[0]: Level.CONSTANT})
        check_predicate(scanner, scope, w)
    for arg in t.args:
        check_wheres(scanner, arg, label)
