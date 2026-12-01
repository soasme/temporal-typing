"""Names a module reads but never binds, as Python's scopes resolve them."""

from __future__ import annotations

import ast
import builtins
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

COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def undefined(tree: ast.Module, source: str, filename: str) -> list[tuple[ast.Name, str]]:
    """Each name ``tree`` reads that nothing binds, and each top-level name read before its first binding.

    A name a comprehension in a class body reads is reported at each read; any other, at its first.
    """
    if any(isinstance(s, ast.ImportFrom) and any(a.name == "*" for a in s.names) for s in _top(tree.body)):
        return []  # what a star import binds is not known here
    scopes = _scopes(tree, _lazy(tree))
    bound = scopes[0].binds | {n for s in scopes if s.kind == "function" for n in s.globals & s.binds}
    out: list[tuple[ast.Name, str]] = []
    first: dict[str, ast.Name] = {}
    for node, hidden in _module_reads(scopes):
        name = node.id
        if name in bound or hasattr(builtins, name) or name in MODULE_NAMES:
            continue
        if hidden is not None:
            why = ": a comprehension in a class body does not see the class's names" if name in hidden else ""
            out.append((node, f"{name!r} is not defined{why}"))
        elif name not in first or (node.lineno, node.col_offset) < (first[name].lineno, first[name].col_offset):
            first[name] = node
    handled = {node.id for node, _ in out}
    out += [(node, f"{name!r} is not defined") for name, node in first.items() if name not in handled]
    return out + _before_binding(tree, bound)


class Scope:
    def __init__(self, kind: str, parent: int) -> None:
        self.kind = kind  # module, class, function (a lambda too) or comprehension
        self.parent = parent
        self.binds: set[str] = set()
        self.globals: set[str] = set()
        self.reads: list[ast.Name] = []


def _scopes(tree: ast.Module, lazy: bool) -> list[Scope]:
    """Each scope, the module's first, with what it binds and reads, in one walk without recursion.

    ``lazy``: ``from __future__ import annotations``, and no annotation is run.
    """
    scopes = [Scope("module", -1)]
    todo: list[tuple[ast.AST, int]] = [(s, 0) for s in reversed(tree.body)]

    def enter(kind: str, at: int, nodes: list[ast.AST]) -> int:
        scopes.append(Scope(kind, at))
        todo.extend((n, len(scopes) - 1) for n in reversed(nodes))
        return len(scopes) - 1

    while todo:
        node, at = todo.pop()
        here = scopes[at]
        t = type(node)
        if t is ast.Name:
            assert isinstance(node, ast.Name)
            if type(node.ctx) is ast.Load:
                here.reads.append(node)
            else:
                here.binds.add(node.id)
        elif t in DEFS or t is ast.Lambda:
            assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            args = node.args
            outside: list[ast.AST | None] = [*args.defaults, *args.kw_defaults]
            if not isinstance(node, ast.Lambda):
                here.binds.add(node.name)
                outside += node.decorator_list
                if not lazy:
                    outside += [a.annotation for a in _params(args)] + [node.returns]
            body: list[ast.AST] = [node.body] if isinstance(node, ast.Lambda) else list(node.body)
            inner = enter("function", at, body)
            scopes[inner].binds |= {a.arg for a in _params(args)}
            todo.extend((n, at) for n in outside if n is not None)
        elif t is ast.ClassDef:
            assert isinstance(node, ast.ClassDef)
            here.binds.add(node.name)
            enter("class", at, list(node.body))
            todo.extend((n, at) for n in [*node.decorator_list, *node.bases, *(k.value for k in node.keywords)])
        elif t in COMPREHENSIONS:
            assert isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
            g = node.generators[0]
            rest: list[ast.AST | None] = [g.target, *g.ifs, *node.generators[1:]]
            rest += [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
            enter("comprehension", at, [n for n in rest if n is not None])  # {**m for m in ms} has no value
            todo.append((g.iter, at))  # run where the comprehension is written
        elif t is ast.NamedExpr:
            assert isinstance(node, ast.NamedExpr)
            owner = at  # a walrus binds where the comprehensions around it are written
            while scopes[owner].kind == "comprehension":
                owner = scopes[owner].parent
            if isinstance(node.target, ast.Name):
                scopes[owner].binds.add(node.target.id)
            todo.append((node.value, at))
        elif t is ast.AnnAssign:
            assert isinstance(node, ast.AnnAssign)
            todo.extend((n, at) for n in (node.target, node.value) if n is not None)
            if not lazy and here.kind != "function":  # a function's own annotations are never run
                todo.append((node.annotation, at))
        elif t is ast.Global or t is ast.Nonlocal:
            assert isinstance(node, (ast.Global, ast.Nonlocal))
            (here.globals if t is ast.Global else here.binds).update(node.names)
        else:
            if t is ast.Import or t is ast.ImportFrom:
                assert isinstance(node, (ast.Import, ast.ImportFrom))
                here.binds |= {(a.asname or a.name).partition(".")[0] for a in node.names}
            elif t is ast.ExceptHandler or t is ast.MatchAs or t is ast.MatchStar:
                name = getattr(node, "name", None)
                if name:
                    here.binds.add(name)
            elif t is ast.MatchMapping:
                assert isinstance(node, ast.MatchMapping)
                if node.rest:
                    here.binds.add(node.rest)
            todo.extend((c, at) for c in ast.iter_child_nodes(node) if not isinstance(c, ast.expr_context))
    return scopes


def _module_reads(scopes: list[Scope]) -> Iterator[tuple[ast.Name, frozenset[str] | None]]:
    """Each read no scope around it binds; a class's names are seen only in its own body. With each, if it is in
    a comprehension in a class body, the names of that class."""
    for scope in scopes:
        hidden: frozenset[str] | None = None
        s = scope
        while s.kind == "comprehension":
            s = scopes[s.parent]
            if s.kind == "class":
                hidden = frozenset(s.binds)
        for node in scope.reads:
            if _global(scopes, scope, node.id):
                yield node, hidden


def _global(scopes: list[Scope], s: Scope, name: str) -> bool:
    """Whether ``name`` read in ``s`` is the module's."""
    direct = True
    while s.kind != "module":
        if name in s.globals:
            return True
        if name in s.binds and (s.kind != "class" or direct):
            return False
        s, direct = scopes[s.parent], False
    return True


def _params(args: ast.arguments) -> list[ast.arg]:
    return [a for a in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg] if a]


def _lazy(tree: ast.Module) -> bool:
    return any(
        isinstance(s, ast.ImportFrom) and s.module == "__future__" and any(a.name == "annotations" for a in s.names)
        for s in tree.body
    )


def _top(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """Top-level statements, with those under a top-level ``if`` or ``try``: where a star import can be."""
    for stmt in body:
        yield stmt
        if isinstance(stmt, ast.If):
            yield from _top(stmt.body + stmt.orelse)
        elif isinstance(stmt, ast.Try):
            yield from _top(stmt.body + [s for h in stmt.handlers for s in h.body] + stmt.orelse + stmt.finalbody)


def _before_binding(tree: ast.Module, bound: set[str]) -> list[tuple[ast.Name, str]]:
    """Top-level statements that read a module name only a later statement binds."""
    first: dict[str, int] = {}
    for i, stmt in enumerate(_flat(tree.body)):
        for name in _binds(stmt):
            first.setdefault(name, i)
    lazy = _lazy(tree)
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
