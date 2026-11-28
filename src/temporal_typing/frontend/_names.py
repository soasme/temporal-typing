"""Names a module reads but never binds, as Python's own scope analysis sees them."""

from __future__ import annotations

import ast
import builtins
import symtable
import warnings
from collections.abc import Iterator

COMPREHENSIONS = frozenset({"listcomp", "setcomp", "dictcomp", "genexpr"})
MODULE_NAMES = frozenset(
    {
        "__name__",
        "__file__",
        "__doc__",
        "__spec__",
        "__loader__",
        "__package__",
        "__builtins__",
        "__annotations__",
        "__path__",
        "__dict__",
    }
)


def undefined(tree: ast.Module, source: str, filename: str) -> list[tuple[ast.Name, str]]:
    """Each name ``tree`` reads that nothing binds, and each top-level name read before its first binding."""
    if any(isinstance(s, ast.ImportFrom) and any(a.name == "*" for a in s.names) for s in _top(tree.body)):
        return []  # what a star import binds is not known here
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # it parses again, and warns again
        table = symtable.symtable(source, filename, "exec")
    bound = {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported()} | set(_assigned_global(table))
    out = list(_class_comprehensions(tree, bound))
    handled = {node.id for node, _ in out}
    missing = {
        name
        for name in _globals_read(table)
        if name not in bound and name not in handled and not hasattr(builtins, name) and name not in MODULE_NAMES
    }
    if missing:  # rare: only now is the tree walked
        reads = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in missing]
        seen: set[str] = set()
        for node in sorted(reads, key=lambda n: (n.lineno, n.col_offset)):
            if node.id not in seen:
                seen.add(node.id)
                out.append((node, f"{node.id!r} is not defined"))
    return out + _before_binding(tree, bound)


def _assigned_global(table: symtable.SymbolTable) -> Iterator[str]:
    """Names a nested scope declares global and assigns."""
    for child in table.get_children():
        for s in child.get_symbols():
            if s.is_declared_global() and s.is_assigned():
                yield s.get_name()
        yield from _assigned_global(child)


def _top(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """Top-level statements, with those under a top-level ``if`` or ``try``: where a star import can be."""
    for stmt in body:
        yield stmt
        if isinstance(stmt, ast.If):
            yield from _top(stmt.body + stmt.orelse)
        elif isinstance(stmt, ast.Try):
            yield from _top(stmt.body + [s for h in stmt.handlers for s in h.body] + stmt.orelse + stmt.finalbody)


def _globals_read(table: symtable.SymbolTable) -> Iterator[str]:
    """Names read anywhere that resolve to the module's scope.

    A comprehension in a class body is left to ``_class_comprehensions``:
    symtable gives it a scope of its own before Python 3.12 and none after.
    """
    for s in table.get_symbols():
        if s.is_referenced() and (table.get_type() == "module" or s.is_global()):
            yield s.get_name()
    for child in table.get_children():
        if not (table.get_type() == "class" and child.get_name() in COMPREHENSIONS):
            yield from _globals_read(child)


def _classes(body: list[ast.stmt]) -> Iterator[ast.ClassDef]:
    """Every class statement, found through statements only."""
    for stmt in body:
        if isinstance(stmt, ast.ClassDef):
            yield stmt
        for name in ("body", "orelse", "finalbody"):
            inner = getattr(stmt, name, [])
            if isinstance(inner, list):
                yield from _classes(inner)
        for part in [*getattr(stmt, "handlers", []), *getattr(stmt, "cases", [])]:
            yield from _classes(part.body)


def _class_comprehensions(tree: ast.Module, bound: set[str]) -> Iterator[tuple[ast.Name, str]]:
    """A comprehension in a class body sees the module's names, not the class's, but in its first iterator."""
    for cls in _classes(tree.body):
        comps = list(_comprehensions_in(cls.body))
        if not comps:
            continue
        local = {n.id for stmt in cls.body for n in ast.walk(stmt) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        local |= {stmt.name for stmt in cls.body if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        for comp in comps:
            targets = {n.id for g in _generators(comp) for n in ast.walk(g.target) if isinstance(n, ast.Name)}
            for node in _reads_except(comp, comp.generators[0].iter):
                name = node.id
                if name in targets or name in bound or hasattr(builtins, name) or name in MODULE_NAMES:
                    continue
                why = ": a comprehension in a class body does not see the class's names" if name in local else ""
                yield node, f"{name!r} is not defined{why}"


Comprehension = ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp


def _comprehensions_in(body: list[ast.stmt]) -> Iterator[Comprehension]:
    """The outermost comprehensions a class body runs: not those in its methods, lambdas or nested classes."""
    stack: list[ast.AST] = list(body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            stack.extend(node.decorator_list)
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            yield node
        elif not isinstance(node, ast.Lambda):
            stack.extend(ast.iter_child_nodes(node))


def _generators(comp: ast.AST) -> Iterator[ast.comprehension]:
    for n in ast.walk(comp):
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            yield from n.generators


def _reads_except(comp: ast.AST, skip: ast.AST) -> Iterator[ast.Name]:
    """Names read in ``comp``: not in ``skip``, which runs in the class, nor in lambdas, which symtable sees."""
    stack: list[ast.AST] = [comp]
    while stack:
        node = stack.pop()
        if node is skip or isinstance(node, ast.Lambda):
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            yield node
        stack.extend(ast.iter_child_nodes(node))


def _before_binding(tree: ast.Module, bound: set[str]) -> list[tuple[ast.Name, str]]:
    """Top-level statements that read a module name only a later statement binds."""
    first: dict[str, int] = {}
    for i, stmt in enumerate(_flat(tree.body)):
        for name in _binds(stmt):
            first.setdefault(name, i)
    lazy = any(
        isinstance(s, ast.ImportFrom) and s.module == "__future__" and any(a.name == "annotations" for a in s.names)
        for s in tree.body
    )
    out: list[tuple[ast.Name, str]] = []
    reported: set[str] = set()
    for i, stmt in enumerate(_flat(tree.body)):
        for node in _eager_reads(stmt, lazy):
            if node.id in first and first[node.id] > i and node.id not in reported and node.id in bound:
                reported.add(node.id)
                out.append((node, f"{node.id!r} is used before it is defined"))
    return out


def _flat(body: list[ast.stmt]) -> list[ast.stmt]:
    out: list[ast.stmt] = []
    for stmt in body:
        if isinstance(stmt, (ast.If, ast.Try)):
            return out + [stmt]  # past a branch, which statements ran is not known: stop
        out.append(stmt)
    return out


def _binds(stmt: ast.stmt) -> Iterator[str]:
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        yield stmt.name
    elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
        for a in stmt.names:
            yield (a.asname or a.name).partition(".")[0]
    else:
        for n in ast.walk(stmt):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                yield n.id


def _eager_reads(stmt: ast.stmt, lazy_annotations: bool) -> Iterator[ast.Name]:
    """Names a top-level statement reads when it runs: not those in function bodies or lambdas."""
    roots: list[ast.AST] = []
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
        roots += stmt.decorator_list + [d for d in stmt.args.defaults + stmt.args.kw_defaults if d is not None]
        if not lazy_annotations:
            roots += [a.annotation for a in [*stmt.args.args, *stmt.args.kwonlyargs] if a.annotation is not None]
            roots += [stmt.returns] if stmt.returns is not None else []
    elif isinstance(stmt, ast.ClassDef):
        roots += stmt.decorator_list + stmt.bases + [k.value for k in stmt.keywords]
    elif isinstance(stmt, (ast.If, ast.Try)):
        roots += [stmt.test] if isinstance(stmt, ast.If) else []
    elif isinstance(stmt, ast.AnnAssign):
        roots += [stmt.value] if stmt.value is not None else []
        if not lazy_annotations:
            roots.append(stmt.annotation)
    elif not isinstance(stmt, (ast.Import, ast.ImportFrom)):
        roots.append(stmt)
    for root in roots:
        yield from _reads(root)


def _reads(node: ast.AST) -> Iterator[ast.Name]:
    if isinstance(node, (ast.Lambda, ast.FunctionDef, ast.AsyncFunctionDef)):
        return
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        yield node
    for child in ast.iter_child_nodes(node):
        yield from _reads(child)
