"""Facts about Python syntax the front-end reads in many places: one way each."""

from __future__ import annotations

import ast


def drop_docstring(stmts: list[ast.stmt]) -> list[ast.stmt]:
    """``stmts`` without a leading docstring."""
    if (
        stmts
        and isinstance(stmts[0], ast.Expr)
        and isinstance(stmts[0].value, ast.Constant)
        and isinstance(stmts[0].value.value, str)
    ):
        return stmts[1:]
    return stmts


def is_ellipsis_body(stmts: list[ast.stmt]) -> bool:
    """``...``, with or without a docstring: the function has no body."""
    rest = drop_docstring(stmts)
    if not rest:
        return True  # a docstring alone
    return (
        len(rest) == 1
        and isinstance(rest[0], ast.Expr)
        and isinstance(rest[0].value, ast.Constant)
        and rest[0].value.value is Ellipsis
    )


def unstar(e: ast.expr) -> ast.expr:
    """What ``*e`` unpacks, or ``e``."""
    return e.value if isinstance(e, ast.Starred) else e


def unquote(node: ast.Constant) -> ast.expr | None:
    """The expression a string annotation holds, placed where the string is; None if it is not one."""
    assert isinstance(node.value, str)
    try:
        parsed = ast.parse(node.value, mode="eval").body
    except SyntaxError:
        return None
    for child in ast.walk(parsed):
        ast.copy_location(child, node)
    return parsed


def positional(fn: ast.FunctionDef | ast.Lambda) -> list[ast.arg]:
    """The parameters a call may give by position."""
    return [*fn.args.posonlyargs, *fn.args.args]


def param_names(fn: ast.FunctionDef) -> list[str]:
    """Every parameter's name: the positional ones, then the keyword-only ones."""
    return [p.arg for p in [*positional(fn), *fn.args.kwonlyargs]]


def receiver(fn: ast.FunctionDef) -> str | None:
    """A method's first parameter, the state: ``self`` as a rule."""
    params = positional(fn)
    return params[0].arg if params else None


def arity(fn: ast.FunctionDef, *, method: bool) -> tuple[int, int]:
    """How many arguments a call gives by position, at least and at most; a method's receiver is not one."""
    most = max(len(positional(fn)) - (1 if method else 0), 0)
    return max(most - len(fn.args.defaults), 0), most


def definitions(tree: ast.Module) -> list[ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every class and function in ``tree``, however nested: a definition is a statement, so only statements are walked."""
    out: list[ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef] = []
    todo: list[ast.AST] = list(tree.body)
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(node)
        todo.extend(c for c in ast.iter_child_nodes(node) if isinstance(c, (ast.stmt, ast.excepthandler, ast.match_case)))
    return out
