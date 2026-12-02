"""Declared types: annotations read into ``TypeRef``s, and what kind of class a definition is."""

from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from ._load import Builtin, Def, Lib, Loader, Module, Std, Unresolved
from ._report import Report, Unsupported
from ._vocab import ANY_CLAUSE, CLAUSES, METHOD_CLAUSES, ROLES, RoleName
from .ir import FieldRole, ModelValueRef, Param, Predicate, TypeKind, TypeRef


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


def class_kind(loader: Loader, d: Def, seen: set[int] | None = None) -> Literal["sort", "enum", "class"]:
    """``sort`` for a ModelValue subclass, ``enum`` for an Enum, else ``class``."""
    assert isinstance(d.node, ast.ClassDef)
    seen = seen if seen is not None else set()
    if id(d.node) in seen:
        return "class"
    seen.add(id(d.node))
    for base in d.node.bases:
        b = loader.resolve(d.module, base)
        if isinstance(b, Lib) and b.name == "ModelValue":
            return "sort"
        if isinstance(b, Std) and b.module == "enum" and b.name in ("Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"):
            return "enum"
        if isinstance(b, Def) and isinstance(b.node, ast.ClassDef):
            kind = class_kind(loader, b, seen)
            if kind != "class":
                return kind
    return "class"


def enum_members(d: Def) -> tuple[str, ...]:
    assert isinstance(d.node, ast.ClassDef)
    names = []
    for stmt in d.node.body:
        if isinstance(stmt, ast.Assign):
            names += [t.id for t in stmt.targets if isinstance(t, ast.Name) and not t.id.startswith("_")]
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            names.append(stmt.target.id)
    return tuple(names)


@dataclass
class Annotation:
    """A parsed annotation: its type, its roles and its other temporal-typing metadata."""

    type: TypeRef | None
    roles: list[RoleName] = field(default_factory=list)
    meta: list[tuple[str, ast.Call]] = field(default_factory=list)
    classvar: bool = False

    @property
    def field_role(self) -> FieldRole:
        """The role this annotation gives a field, which is read for having one: Constant, State or Ghost."""
        return next(r for r in self.roles if r != "pure")


SIMPLE: Mapping[str, Literal["int", "bool", "str"]] = MappingProxyType({"int": "int", "bool": "bool", "str": "str"})
SEQS = frozenset({"tuple", "list", "Sequence", "Tuple", "List", "MutableSequence"})
SETS = frozenset({"frozenset", "set", "FrozenSet", "Set", "AbstractSet", "MutableSet"})
DICTS = frozenset({"dict", "Dict", "Mapping", "MutableMapping"})


class Types:
    def __init__(self, loader: Loader, report: Report) -> None:
        self.loader = loader
        self.report = report
        self.aliases: dict[int, Annotation] = {}
        self.active: set[int] = set()

    def predicate(self, module: Module, call: ast.Call, label: str) -> Predicate | None:
        """The predicate of a clause call such as ``Where(lambda x: ...)``, or None if malformed."""
        args = list(call.args)
        description: str | None = None
        for kw in call.keywords:
            if kw.arg == "description" and len(args) <= 1:
                args.append(kw.value)
            elif kw.arg == "predicate" and not args:
                args.insert(0, kw.value)
            else:
                self.report.add(module.at(kw), "bad-clause", f"{label} takes no argument {kw.arg!r}")
                return None
        if not args or len(args) > 2:
            self.report.add(module.at(call), "bad-clause", f"{label} takes a predicate and an optional description")
            return None
        if len(args) == 2:
            d = args[1]
            if not (isinstance(d, ast.Constant) and isinstance(d.value, str)):
                self.report.add(module.at(d), "bad-clause", f"{label}'s description is a string literal")
                return None
            description = d.value
        return self.function(module, args[0], label, description)

    def function(self, module: Module, node: ast.expr, label: str, description: str | None = None) -> Predicate | None:
        if isinstance(node, ast.Lambda):
            a = node.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.kw_defaults or a.posonlyargs:
                self.report.add(module.at(node), "unsupported", f"{label}'s lambda takes plain parameters only")
                return None
            return Predicate(node, tuple(p.arg for p in a.args), description, module.at(node), module.name)
        binding = self.loader.resolve(module, node)
        if isinstance(binding, Def) and isinstance(binding.node, ast.FunctionDef):
            a = binding.node.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs:
                self.report.add(module.at(node), "unsupported", f"{label}'s function takes plain parameters only")
                return None
            return Predicate(
                binding.node, tuple(p.arg for p in a.args), description, binding.module.at(binding.node), binding.module.name
            )
        if isinstance(binding, Unresolved):
            self.report.add(module.at(node), "unresolved-import", binding.message())
            return None
        self.report.add(
            module.at(node), "bad-clause", f"{label} takes a lambda or a module-level function, not {ast.unparse(node)}"
        )
        return None

    def mentions_library(self, module: Module, node: ast.expr) -> bool:
        """Whether an annotation names anything of temporal_typing, directly or through module-level aliases."""
        seen: set[int] = set()
        stack: list[tuple[Module, ast.expr]] = [(module, node)]
        while stack:
            where, expr = stack.pop()
            if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
                parsed = unquote(expr)
                if parsed is None:
                    continue
                expr = parsed
            for n in ast.walk(expr):
                if isinstance(n, (ast.Name, ast.Attribute)):
                    b = self.loader.resolve(where, n)
                    if isinstance(b, Lib):
                        return True
                    if isinstance(b, Def) and isinstance(b.node, ast.expr) and id(b.node) not in seen:
                        seen.add(id(b.node))  # each alias once: aliases may name each other, and many times
                        stack.append((b.module, b.node))
        return False

    def refines_target(self, module: Module, fn: ast.FunctionDef) -> ast.expr | None:
        """``A`` for a method annotated ``-> Refines[A]``, else None."""
        r = fn.returns
        if isinstance(r, ast.Constant) and isinstance(r.value, str):
            r = unquote(r)
        if isinstance(r, ast.Subscript):
            b = self.loader.resolve(module, r.value)
            if isinstance(b, Lib) and b.name == "Refines":
                return r.slice
        return None

    def params(self, module: Module, fn: ast.FunctionDef, skip_receiver: bool) -> list[Param]:
        """The typed parameters of ``fn``; one without a type is reported and left out."""
        a = fn.args
        params = [*a.posonlyargs, *a.args]
        if skip_receiver:
            params = params[1:]
        if a.vararg or a.kwarg:
            self.report.add(module.at(fn), "unsupported", f"{fn.name} takes no *args or **kwargs")
        params += a.kwonlyargs
        out = []
        for p in params:
            if p.annotation is None:
                self.report.add(module.at(p), "missing-type", f"{fn.name}'s parameter {p.arg} has no type")
                continue
            t = self.type(module, p.annotation)
            if t is not None:
                if t.kind == "class":
                    self.report.add(
                        module.at(p.annotation),
                        "unsupported",
                        f"a {t} has no meaning a checker can give it; use values, tuples, sets and dicts",
                    )
                out.append(Param(p.arg, t, module.at(p)))
        return out

    # -- annotations ------------------------------------------------------

    def annotation(self, module: Module, node: ast.expr) -> Annotation:
        """Parse an annotation; a type it cannot read is reported and left None."""
        try:
            return self._annotation(module, node)
        except Unsupported as e:
            self.report.add(module.at(e.node), e.code, str(e))
            return Annotation(None)

    def type(self, module: Module, node: ast.expr) -> TypeRef | None:
        """A plain type (a domain key, a parameter): roles and method metadata are not allowed."""
        a = self.annotation(module, node)
        if a.roles:
            self.report.add(module.at(node), "role-conflict", f"{a.roles[0].capitalize()} marks a field or return type, not this")
        for name, call in a.meta:
            self.report.add(module.at(call), "misplaced-clause", f"{name} does not belong in this type")
        return a.type

    def _annotation(self, module: Module, node: ast.expr) -> Annotation:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            parsed = unquote(node)
            if parsed is None:
                raise Unsupported(node, f"the annotation {node.value!r} is not a type")
            return self._annotation(module, parsed)
        if isinstance(node, ast.Constant) and node.value is None:
            return Annotation(TypeRef("none"))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return self._union(module, node, [node.left, node.right])
        if isinstance(node, ast.Call):
            called = self.loader.resolve(module, node.func)
            if isinstance(called, Lib) and called.name in ANY_CLAUSE:
                raise Unsupported(
                    node, f"{called.name}(...) goes in Annotated: Annotated[T, {called.name}(...)]", "misplaced-clause"
                )
            raise Unsupported(node, f"{ast.unparse(node)} is a call, not a type")
        head = node.value if isinstance(node, ast.Subscript) else node
        binding = self.loader.resolve(module, head)
        args = _subscript_args(node) if isinstance(node, ast.Subscript) else None

        if isinstance(binding, Lib):
            if binding.name in ROLES:
                if args is None or len(args) != 1:
                    raise Unsupported(node, f"{binding.name} takes one type: {binding.name}[T]")
                inner = self.annotation(module, args[0])  # a type not read is reported; the role still holds
                inner.roles.insert(0, ROLES[binding.name])
                return inner
            if binding.name == "Refines":
                raise Unsupported(node, "Refines[A] is the return type of a refinement method only", "misplaced-clause")
            raise Unsupported(node, f"{binding.name} is not a type")
        if isinstance(binding, Std) and binding.module == "typing":
            return self._typing(module, node, binding.name, args)
        if isinstance(binding, Builtin):
            if binding.name in SIMPLE and args is None:
                return Annotation(TypeRef(SIMPLE[binding.name]))
            if binding.name in SEQS | SETS | DICTS:
                return Annotation(self._container(module, node, binding.name, args))
            raise Unsupported(node, f"{binding.name} has no meaning a checker can give it")
        if isinstance(binding, Def):
            if isinstance(binding.node, ast.ClassDef):
                if args is not None:
                    params = self._parts(module, args)
                    return Annotation(None if params is None else TypeRef("class", params, binding.qualname))
                kind = class_kind(self.loader, binding)
                if kind == "enum":
                    return Annotation(
                        TypeRef(
                            "enum",
                            name=binding.qualname,
                            values=tuple(ModelValueRef(binding.qualname, m) for m in enum_members(binding)),
                        )
                    )
                return Annotation(TypeRef(kind, name=binding.qualname))
            if isinstance(binding.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                raise Unsupported(node, f"{binding.name} is a function, not a type")
            if _is_typevar(self.loader, binding):
                return Annotation(TypeRef("typevar", name=binding.qualname))
            return self._alias(binding, node, args)
        if isinstance(binding, Unresolved):
            raise Unsupported(node, binding.message(), "unresolved-import")
        if binding is None:
            raise Unsupported(node, f"{ast.unparse(head)!r} is not defined", "unknown-name")
        raise Unsupported(node, f"{ast.unparse(node)} has no meaning a checker can give it")

    def _alias(self, binding: Def, node: ast.expr, args: list[ast.expr] | None) -> Annotation:
        if args is not None:
            raise Unsupported(node, f"{binding.name} is an alias and takes no parameters here")
        key = id(binding.node)
        if key in self.aliases:
            cached = self.aliases[key]
            return Annotation(cached.type, list(cached.roles), list(cached.meta), cached.classvar)
        if key in self.active:
            raise Unsupported(node, f"the type {binding.name} is defined in terms of itself")
        self.active.add(key)
        try:
            assert isinstance(binding.node, ast.expr)
            inner = self._annotation(binding.module, binding.node)
        finally:
            self.active.discard(key)
        if inner.type is not None:
            t = inner.type
            inner.type = TypeRef(t.kind, t.args, t.name, t.values, t.wheres, (binding.qualname, *t.aliases))
        self.aliases[key] = inner
        return Annotation(inner.type, list(inner.roles), list(inner.meta), inner.classvar)

    def _typing(self, module: Module, node: ast.expr, name: str, args: list[ast.expr] | None) -> Annotation:
        if name == "Annotated":
            if not args or len(args) < 2:
                raise Unsupported(node, "Annotated takes a type and metadata")
            base = self._annotation(module, args[0])
            wheres = list(base.type.wheres) if base.type else []
            for item in args[1:]:
                self._metadata(module, item, base, wheres)
            if base.type is not None:
                t = base.type
                base.type = TypeRef(t.kind, t.args, t.name, t.values, tuple(wheres), t.aliases)
            return base
        if name == "ClassVar":
            inner = self._annotation(module, args[0]) if args else Annotation(None)
            inner.classvar = True
            return inner
        if name == "Optional":
            if not args or len(args) != 1:
                raise Unsupported(node, "Optional takes one type")
            return self._union(module, node, [args[0], ast.Constant(None)])
        if name == "Union":
            return self._union(module, node, args or [])
        if name == "Literal":
            values = []
            for a in args or []:
                if isinstance(a, ast.Constant) and (a.value is None or isinstance(a.value, (bool, int, str))):
                    values.append(a.value)
                elif (
                    isinstance(a, ast.UnaryOp)
                    and isinstance(a.op, ast.USub)
                    and isinstance(a.operand, ast.Constant)
                    and type(a.operand.value) is int
                ):
                    values.append(-a.operand.value)
                else:
                    raise Unsupported(a, "Literal takes ints, strs, bools and None")
            if not values:
                raise Unsupported(node, "Literal takes at least one value")
            unique = {(type(v), v): v for v in values}  # Literal[1, True] is two values, as in typing
            return Annotation(TypeRef("literal", values=tuple(unique.values())))
        if name in SEQS | SETS | DICTS:
            return Annotation(self._container(module, node, name, args))
        if name in ("Protocol", "Generic"):
            raise Unsupported(node, f"{name} is a base class, not a type")
        raise Unsupported(node, f"typing.{name} has no meaning a checker can give it")

    def _metadata(self, module: Module, item: ast.expr, into: Annotation, wheres: list[Predicate]) -> None:
        if isinstance(item, ast.Call):
            b = self.loader.resolve(module, item.func)
            if isinstance(b, Lib):
                if b.name == "Where":
                    p = self.predicate(module, item, "Where")
                    if p is not None:
                        wheres.append(p)
                    return
                if b.name in METHOD_CLAUSES or b.name in CLAUSES:
                    into.meta.append((b.name, item))
                    return
                raise Unsupported(item, f"{b.name}(...) is not metadata a type takes", "misplaced-clause")
            return  # another library's metadata: PEP 593 says to leave it alone
        b = self.loader.resolve(module, item)
        if isinstance(b, Lib) and b.name in ANY_CLAUSE:
            raise Unsupported(item, f"{b.name} is a class; write {b.name}(...)", "bad-clause")

    def _union(self, module: Module, node: ast.expr, parts: list[ast.expr]) -> Annotation:
        members: list[TypeRef] = []
        for p in parts:
            a = self._annotation(module, p)
            if a.roles or a.meta:
                raise Unsupported(p, "a role or clause goes on the whole union, not a member of it", "role-conflict")
            if a.type is None:
                return Annotation(None)  # reported; a union with an unread member is unread
            for m in a.type.args if a.type.kind == "union" and not a.type.wheres else (a.type,):
                if m not in members:
                    members.append(m)
        if not members:
            raise Unsupported(node, "a union takes one type or more")
        if len(members) == 1:
            return Annotation(members[0])
        members.sort(key=lambda t: t.kind == "none")
        return Annotation(TypeRef("union", tuple(members)))

    def _parts(self, module: Module, args: list[ast.expr]) -> tuple[TypeRef, ...] | None:
        """The types ``args`` name; None if one cannot be read, which is reported: a type with an unread part is unread."""
        parts = [self.type(module, a) for a in args]
        return None if None in parts else tuple(p for p in parts if p is not None)

    def _container(self, module: Module, node: ast.expr, name: str, args: list[ast.expr] | None) -> TypeRef | None:
        if args is None:
            raise Unsupported(node, f"say what {name} holds, as in {name}[int]")
        kind: TypeKind
        if name in ("tuple", "Tuple") and not (
            len(args) == 2 and isinstance(args[1], ast.Constant) and args[1].value is Ellipsis
        ):
            kind, wanted = "tuple", len(args)
        elif name in SEQS:
            kind, wanted, args = "seq", 1, args[:1] if name in ("tuple", "Tuple") else args
        elif name in SETS:
            kind, wanted = "set", 1
        else:
            kind, wanted = "dict", 2
        if len(args) != wanted:
            raise Unsupported(node, f"{name} takes a key type and a value type" if kind == "dict" else f"{name} takes one type")
        parts = self._parts(module, args)
        return None if parts is None else TypeRef(kind, parts)


def _subscript_args(node: ast.Subscript) -> list[ast.expr]:
    s = node.slice
    return list(s.elts) if isinstance(s, ast.Tuple) else [s]


def _is_typevar(loader: Loader, d: Def) -> bool:
    node = d.node
    if isinstance(node, ast.Call):
        b = loader.resolve(d.module, node.func)
        return isinstance(b, Std) and b.module == "typing" and b.name in ("TypeVar", "ParamSpec")
    return False
