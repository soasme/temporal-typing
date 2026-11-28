"""Names a module reads but never binds, as Python's own scope analysis sees them."""

from __future__ import annotations

import ast
import builtins
import symtable
import warnings
from collections.abc import Iterator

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
    missing = {
        name for name in _globals_read(table) if name not in bound and not hasattr(builtins, name) and name not in MODULE_NAMES
    }
    out: list[tuple[ast.Name, str]] = []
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
    """Names read anywhere that resolve to the module's scope."""
    for s in table.get_symbols():
        if s.is_referenced() and (table.get_type() == "module" or s.is_global()):
            yield s.get_name()
    for child in table.get_children():
        yield from _globals_read(child)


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
