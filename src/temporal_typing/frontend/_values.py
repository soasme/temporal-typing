"""Static values (a model's constants and domains) and declared types.

A value is computed from source, never by running it: the evaluator knows
literals, the collections, arithmetic, comprehensions and the few builtins a
model needs, and nothing else.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from ._load import Builtin, Def, Lib, Loader, Module, Report, Std, Unresolved
from .ir import FunctionValue, ModelValueRef, Predicate, SymmetrySet, TypeRef, Value

MAX_VALUES = 1_000_000


class Unsupported(Exception):
    """A construct the front-end will not give a meaning to; the message says which."""

    def __init__(self, node: ast.AST, message: str, code: str = "unsupported") -> None:
        super().__init__(message)
        self.node = node
        self.code = code


# ---------------------------------------------------------------------------
# Classes the front-end knows something about
# ---------------------------------------------------------------------------


def class_kind(loader: Loader, d: Def, seen: set[int] | None = None) -> str:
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


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------


class Values:
    def __init__(self, loader: Loader) -> None:
        self.loader = loader
        self.cache: dict[int, Value] = {}
        self.active: set[int] = set()
        self.sizes: dict[int, tuple[Value, int]] = {}

    def evaluate(self, module: Module, node: ast.expr, env: dict[str, Value] | None = None) -> Value:
        env = env or {}
        value = self._eval(module, node, env)
        return value

    def _name(self, module: Module, node: ast.expr, env: dict[str, Value]) -> Value:
        assert isinstance(node, (ast.Name, ast.Attribute))
        if isinstance(node, ast.Name) and node.id in env:
            return env[node.id]
        binding = self.loader.resolve(module, node)
        if isinstance(binding, Def) and not isinstance(binding.node, (ast.ClassDef, ast.FunctionDef)):
            key = id(binding.node)
            if key in self.cache:
                return self.cache[key]
            if key in self.active:
                raise Unsupported(node, f"{binding.name} is defined in terms of itself")
            self.active.add(key)
            try:
                value = self._eval(binding.module, binding.node, {})
            finally:
                self.active.discard(key)
            self.cache[key] = value
            return value
        if isinstance(node, ast.Attribute):
            owner = self.loader.resolve(module, node.value)
            if isinstance(owner, Def) and isinstance(owner.node, ast.ClassDef) and class_kind(self.loader, owner) == "enum":
                if node.attr in enum_members(owner):
                    return ModelValueRef(owner.qualname, node.attr)
                raise Unsupported(node, f"{owner.name} has no member {node.attr!r}", "unknown-name")
        if isinstance(binding, Unresolved):
            raise Unsupported(node, f"{binding.qualname} is imported from a module no search root holds", "unresolved-import")
        label = ast.unparse(node)
        if binding is None:
            raise Unsupported(node, f"{label!r} is not defined", "unknown-name")
        raise Unsupported(node, f"{label} is not a value a model can hold")

    def _eval(self, module: Module, node: ast.expr, env: dict[str, Value]) -> Value:
        value = self._compute(module, node, env)
        if isinstance(value, (tuple, frozenset, FunctionValue)) and self.size(value) > MAX_VALUES:
            raise Unsupported(node, f"this value holds more than {MAX_VALUES:,} values, more than a model can check")
        return value

    def size(self, value: Value) -> int:
        """How many values ``value`` holds, counting shared parts each time they occur, as a checker would."""
        if not isinstance(value, (tuple, frozenset, FunctionValue)):
            return 1
        known = self.sizes.get(id(value))
        if known is not None and known[0] is value:
            return known[1]
        parts = [v for pair in value.items for v in pair] if isinstance(value, FunctionValue) else value
        total = 1
        for part in parts:
            total += self.size(part)
            if total > MAX_VALUES:
                break
        self.sizes[id(value)] = (value, total)  # the value is kept, so its id is not reused
        return total

    def _compute(self, module: Module, node: ast.expr, env: dict[str, Value]) -> Value:
        if isinstance(node, ast.Constant):
            if node.value is None or isinstance(node.value, (bool, int, str)):
                return node.value
            raise Unsupported(node, f"a {type(node.value).__name__} is not a value a model can hold")
        if isinstance(node, (ast.Name, ast.Attribute)):
            if isinstance(node, ast.Name) and node.id in ("True", "False", "None"):
                return {"True": True, "False": False, "None": None}[node.id]
            return self._name(module, node, env)
        if isinstance(node, ast.Tuple) or isinstance(node, ast.List):
            return tuple(self._items(module, node.elts, env))
        if isinstance(node, ast.Set):
            return frozenset(self._items(module, node.elts, env))
        if isinstance(node, ast.Dict):
            items: dict[object, object] = {}
            for k, v in zip(node.keys, node.values, strict=True):
                self._entry(module, k, v, env, items)
            return FunctionValue(tuple(items.items()))
        if isinstance(node, ast.UnaryOp):
            operand = self._eval(module, node.operand, env)
            if isinstance(node.op, ast.USub) and _is_int(operand):
                return -operand  # type: ignore[operator]
            if isinstance(node.op, ast.UAdd) and _is_int(operand):
                return operand
            if isinstance(node.op, ast.Not):
                return not _truth(node, operand)
            raise Unsupported(node, f"{ast.unparse(node)!r} has no value a model can hold")
        if isinstance(node, ast.BinOp):
            return self._binop(module, node, env)
        if isinstance(node, ast.Call):
            return self._call(module, node, env)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            return self._comprehension(module, node, env)
        if isinstance(node, ast.JoinedStr):
            out: list[str] = []
            for part in node.values:
                if isinstance(part, ast.Constant):
                    out.append(str(part.value))
                elif isinstance(part, ast.FormattedValue) and part.format_spec is None and part.conversion == -1:
                    shown = self._eval(module, part.value, env)
                    if not isinstance(shown, (int, str)) or isinstance(shown, bool):
                        raise Unsupported(part, "an f-string here formats only ints and strs")
                    out.append(str(shown))
                else:
                    raise Unsupported(part, "an f-string here takes no conversion or format")
            return "".join(out)
        raise Unsupported(node, f"{ast.unparse(node)!r} is not a value a model can hold")

    def _entry(
        self, module: Module, k: ast.expr | None, v: ast.expr | None, env: dict[str, Value], into: dict[object, object]
    ) -> None:
        """Add ``k: v`` to ``into``, or, with ``k`` or ``v`` None, the dict the other one gives, as ``**`` does."""
        if k is None or v is None:
            unpacked = v if k is None else k
            assert unpacked is not None
            inner = self._eval(module, unpacked, env)
            if not isinstance(inner, FunctionValue):
                raise Unsupported(unpacked, "** takes a dict")
            into.update(inner.items)
        else:
            into[_hashable(k, self._eval(module, k, env))] = self._eval(module, v, env)

    def _items(self, module: Module, elts: list[ast.expr], env: dict[str, Value]) -> list[Value]:
        out: list[Value] = []
        for e in elts:
            if isinstance(e, ast.Starred):
                out.extend(_iterate(e, self._eval(module, e.value, env)))
            else:
                out.append(_hashable(e, self._eval(module, e, env)))
        return out

    def _binop(self, module: Module, node: ast.BinOp, env: dict[str, Value]) -> Value:
        a = self._eval(module, node.left, env)
        b = self._eval(module, node.right, env)
        op = node.op
        if _is_int(a) and _is_int(b):
            x, y = int(a), int(b)  # type: ignore[call-overload]
            if isinstance(op, ast.Add):
                return x + y
            if isinstance(op, ast.Sub):
                return x - y
            if isinstance(op, ast.Mult):
                return x * y
            if isinstance(op, (ast.FloorDiv, ast.Mod)):
                if y == 0:
                    raise Unsupported(node, "division by zero")
                return x // y if isinstance(op, ast.FloorDiv) else x % y
            if isinstance(op, ast.Pow):
                if y < 0 or y > 64:
                    raise Unsupported(node, "a power here takes an exponent from 0 to 64")
                return x**y
        if isinstance(a, frozenset) and isinstance(b, frozenset) and not isinstance(a, SymmetrySet):
            if isinstance(op, ast.BitOr):
                return a | b
            if isinstance(op, ast.BitAnd):
                return a & b
            if isinstance(op, ast.Sub):
                return a - b
            if isinstance(op, ast.BitXor):
                return a ^ b
        if isinstance(a, tuple) and isinstance(b, tuple) and isinstance(op, ast.Add):
            return a + b
        if isinstance(a, str) and isinstance(b, str) and isinstance(op, ast.Add):
            return a + b
        if isinstance(op, ast.Mult) and ((isinstance(a, tuple) and _is_int(b)) or (_is_int(a) and isinstance(b, tuple))):
            seq, n = (a, b) if isinstance(a, tuple) else (b, a)
            assert isinstance(seq, tuple) and isinstance(n, int)
            if n * len(seq) > MAX_VALUES:
                raise Unsupported(node, "too many values")
            return seq * n
        raise Unsupported(node, f"{ast.unparse(node)!r} has no value a model can hold")

    def _call(self, module: Module, node: ast.Call, env: dict[str, Value]) -> Value:
        binding = self.loader.resolve(module, node.func)
        if node.keywords:
            raise Unsupported(node, f"{ast.unparse(node.func)}() here takes no keyword arguments")
        args = [self._eval(module, a, env) for a in node.args if not isinstance(a, ast.Starred)]
        if any(isinstance(a, ast.Starred) for a in node.args):
            raise Unsupported(node, "a call here takes no *args")
        if isinstance(binding, Builtin):
            name = binding.name
            if name == "range":
                if not 1 <= len(args) <= 3 or not all(_is_int(a) for a in args):
                    raise Unsupported(node, "range() takes one to three ints")
                if len(args) == 3 and args[2] == 0:
                    raise Unsupported(node, "range() takes a non-zero step")
                r = range(*(int(a) for a in args if isinstance(a, int)))
                if len(r) > MAX_VALUES:
                    raise Unsupported(node, "too many values")
                return tuple(r)
            if name in ("frozenset", "set", "tuple", "list", "sorted"):
                if len(args) > 1:
                    raise Unsupported(node, f"{name}() takes at most one argument")
                items = _iterate(node, args[0]) if args else []
                if name in ("frozenset", "set"):
                    return frozenset(_hashable(node, v) for v in items)
                if name == "sorted":
                    try:
                        return tuple(sorted(items))  # type: ignore[type-var]
                    except TypeError:
                        raise Unsupported(node, "sorted() here takes values of one ordered type") from None
                return tuple(items)
            if name == "dict" and not args:
                return FunctionValue(())
            if name in ("len", "abs") and len(args) != 1 or name == "sum" and len(args) > 1:
                raise Unsupported(node, f"{name}() here takes one argument")
            if name == "len":
                return len(_iterate(node, args[0]))
            if name in ("min", "max", "sum", "abs") and args:
                numbers = [args[0]] if name == "abs" else _iterate(node, args[0]) if len(args) == 1 else args
                if not all(_is_int(v) for v in numbers):
                    raise Unsupported(node, f"{name}() here takes ints")
                ints = [v for v in numbers if isinstance(v, int)]
                if name == "abs":
                    return abs(ints[0])
                if name == "sum":
                    return sum(ints)
                if not ints:
                    raise Unsupported(node, f"{name}() of nothing has no value")
                return min(ints) if name == "min" else max(ints)
        if isinstance(binding, Lib) and binding.name == "Symmetry":
            items = _iterate(node, args[0]) if args else []
            if len(args) > 1 or not all(isinstance(v, ModelValueRef) for v in items):
                raise Unsupported(node, "Symmetry holds model values", "bad-domain")
            return SymmetrySet(items)  # type: ignore[arg-type]
        if isinstance(binding, Def) and isinstance(binding.node, ast.ClassDef):
            kind = class_kind(self.loader, binding)
            if kind == "sort":
                if len(args) != 1 or not isinstance(args[0], str) or not args[0].isidentifier():
                    raise Unsupported(node, f"{binding.name}() takes one name, an identifier string")
                return ModelValueRef(binding.qualname, args[0])
        raise Unsupported(node, f"{ast.unparse(node.func)}() is not a value a model can hold")

    def _comprehension(self, module: Module, node: ast.expr, env: dict[str, Value]) -> Value:
        assert isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp))
        results: list[Value] = []
        pairs: dict[object, object] = {}

        def loop(i: int, scope: dict[str, Value]) -> None:
            if len(results) + len(pairs) > MAX_VALUES:
                raise Unsupported(node, "too many values")
            if i == len(node.generators):
                if isinstance(node, ast.DictComp):
                    self._entry(module, node.key, node.value, scope, pairs)  # value is None for {**d for ...}
                else:
                    results.extend(self._items(module, [node.elt], scope))  # elt is Starred for [*x for ...]
                return
            gen = node.generators[i]
            if gen.is_async:
                raise Unsupported(gen, "async comprehensions are not supported")
            for item in _iterate(gen.iter, self._eval(module, gen.iter, scope)):
                inner = dict(scope)
                _bind(gen.target, item, inner)
                if all(_truth(c, self._eval(module, c, inner)) for c in gen.ifs):
                    loop(i + 1, inner)

        loop(0, dict(env))
        if isinstance(node, ast.DictComp):
            return FunctionValue(tuple(pairs.items()))
        if isinstance(node, ast.SetComp):
            return frozenset(results)
        return tuple(results)


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _truth(node: ast.AST, v: object) -> bool:
    if isinstance(v, (bool, int, str, tuple, frozenset)) or v is None:
        return bool(v)
    if isinstance(v, FunctionValue):
        return bool(v.items)
    raise Unsupported(node, f"{v!r} has no truth value here")


def _hashable(node: ast.AST, v: Value) -> Value:
    try:
        hash(v)
    except TypeError:
        raise Unsupported(node, f"{v!r} cannot be a set element or dict key") from None
    return v


def _iterate(node: ast.AST, v: Value) -> list[Value]:
    if isinstance(v, (tuple, str)):
        return list(v)
    if isinstance(v, frozenset):
        try:
            return sorted(v, key=repr)
        except TypeError:  # pragma: no cover - repr always sorts
            return list(v)
    if isinstance(v, FunctionValue):
        return [k for k, _ in v.items]
    raise Unsupported(node, f"{v!r} is not a collection")


def _bind(target: ast.expr, value: Value, env: dict[str, Value]) -> None:
    if isinstance(target, ast.Name):
        env[target.id] = value
        return
    if isinstance(target, (ast.Tuple, ast.List)):
        if not isinstance(value, tuple) or len(value) != len(target.elts):
            raise Unsupported(target, f"cannot unpack {value!r} into {ast.unparse(target)}")
        for t, v in zip(target.elts, value, strict=True):
            _bind(t, v, env)
        return
    raise Unsupported(target, f"cannot bind {ast.unparse(target)}")


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


@dataclass
class Annotation:
    """A parsed annotation: its type, its roles and its other temporal-typing metadata."""

    type: TypeRef | None
    roles: list[str] = field(default_factory=list)
    meta: list[tuple[str, ast.Call]] = field(default_factory=list)
    classvar: bool = False


ROLE_NAMES = {"Constant": "constant", "State": "state", "Ghost": "ghost", "Pure": "pure"}
CLAUSE_NAMES = frozenset({"Assume", "Init", "Invariant", "ActionInvariant", "Property", "Fairness"})
METHOD_META = frozenset({"Action", "Requires", "Ensures", "Modifies"})
SIMPLE = {"int": "int", "bool": "bool", "str": "str"}
SEQS = {"tuple", "list", "Sequence", "Tuple", "List", "MutableSequence"}
SETS = {"frozenset", "set", "FrozenSet", "Set", "AbstractSet", "MutableSet"}
DICTS = {"dict", "Dict", "Mapping", "MutableMapping"}


class Types:
    def __init__(self, loader: Loader, report: Report, values: Values) -> None:
        self.loader = loader
        self.report = report
        self.values = values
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
            self.report.add(
                module.at(node), "unresolved-import", f"{binding.qualname} is imported from a module no search root holds"
            )
            return None
        self.report.add(
            module.at(node), "bad-clause", f"{label} takes a lambda or a module-level function, not {ast.unparse(node)}"
        )
        return None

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
            try:
                parsed = ast.parse(node.value, mode="eval").body
            except SyntaxError:
                raise Unsupported(node, f"the annotation {node.value!r} is not a type") from None
            ast.copy_location(parsed, node)
            for child in ast.walk(parsed):
                ast.copy_location(child, node)
            return self._annotation(module, parsed)
        if isinstance(node, ast.Constant) and node.value is None:
            return Annotation(TypeRef("none"))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return self._union(module, node, [node.left, node.right])
        if isinstance(node, ast.Call):
            called = self.loader.resolve(module, node.func)
            if isinstance(called, Lib) and called.name in METHOD_META | CLAUSE_NAMES | {"Where"}:
                raise Unsupported(
                    node, f"{called.name}(...) goes in Annotated: Annotated[T, {called.name}(...)]", "misplaced-clause"
                )
            raise Unsupported(node, f"{ast.unparse(node)} is a call, not a type")
        head = node.value if isinstance(node, ast.Subscript) else node
        binding = self.loader.resolve(module, head)
        args = _subscript_args(node) if isinstance(node, ast.Subscript) else None

        if isinstance(binding, Lib):
            if binding.name in ROLE_NAMES:
                if args is None or len(args) != 1:
                    raise Unsupported(node, f"{binding.name} takes one type: {binding.name}[T]")
                inner = self._annotation(module, args[0])
                inner.roles.insert(0, ROLE_NAMES[binding.name])
                return inner
            if binding.name == "Refines":
                raise Unsupported(node, "Refines[A] is the return type of a refinement method only", "misplaced-clause")
            raise Unsupported(node, f"{binding.name} is not a type")
        if isinstance(binding, Std) and binding.module == "typing":
            return self._typing(module, node, binding.name, args)
        if isinstance(binding, Builtin):
            if binding.name in SIMPLE and args is None:
                return Annotation(TypeRef(SIMPLE[binding.name]))  # type: ignore[arg-type]
            if binding.name in SEQS | SETS | DICTS:
                return Annotation(self._container(module, node, binding.name, args))
            if binding.name == "None":
                return Annotation(TypeRef("none"))
            raise Unsupported(node, f"{binding.name} has no meaning a checker can give it")
        if isinstance(binding, Def):
            if isinstance(binding.node, ast.ClassDef):
                if args is not None:
                    params = [self.type(module, a) for a in args]
                    return Annotation(TypeRef("class", tuple(p for p in params if p), binding.qualname))
                kind = class_kind(self.loader, binding)
                if kind == "enum":
                    return Annotation(
                        TypeRef(
                            "enum",
                            name=binding.qualname,
                            values=tuple(ModelValueRef(binding.qualname, m) for m in enum_members(binding)),
                        )
                    )
                return Annotation(TypeRef(kind, name=binding.qualname))  # type: ignore[arg-type]
            if isinstance(binding.node, ast.FunctionDef):
                raise Unsupported(node, f"{binding.name} is a function, not a type")
            if _is_typevar(self.loader, binding):
                return Annotation(TypeRef("typevar", name=binding.qualname))
            return self._alias(binding, node, args)
        if isinstance(binding, Unresolved):
            raise Unsupported(node, f"{binding.qualname} is imported from a module no search root holds", "unresolved-import")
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
            return Annotation(TypeRef("literal", values=tuple(dict.fromkeys(values))))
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
                if b.name in METHOD_META or b.name in CLAUSE_NAMES:
                    into.meta.append((b.name, item))
                    return
                raise Unsupported(item, f"{b.name}(...) is not metadata a type takes", "misplaced-clause")
            return  # another library's metadata: PEP 593 says to leave it alone
        b = self.loader.resolve(module, item)
        if isinstance(b, Lib) and b.name in CLAUSE_NAMES | METHOD_META | {"Where"}:
            raise Unsupported(item, f"{b.name} is a class; write {b.name}(...)", "bad-clause")

    def _union(self, module: Module, node: ast.expr, parts: list[ast.expr]) -> Annotation:
        members: list[TypeRef] = []
        for p in parts:
            a = self._annotation(module, p)
            if a.roles or a.meta:
                raise Unsupported(p, "a role or clause goes on the whole union, not a member of it", "role-conflict")
            if a.type is None:
                continue
            for m in a.type.args if a.type.kind == "union" and not a.type.wheres else (a.type,):
                if m not in members:
                    members.append(m)
        if len(members) == 1:
            return Annotation(members[0])
        members.sort(key=lambda t: t.kind == "none")
        return Annotation(TypeRef("union", tuple(members)))

    def _container(self, module: Module, node: ast.expr, name: str, args: list[ast.expr] | None) -> TypeRef:
        if args is None:
            raise Unsupported(node, f"say what {name} holds, as in {name}[int]")
        if name in SEQS:
            if name in ("tuple", "Tuple") and not (
                len(args) == 2 and isinstance(args[1], ast.Constant) and args[1].value is Ellipsis
            ):
                items = tuple(t for t in (self.type(module, a) for a in args) if t)
                return TypeRef("tuple", items)
            if len(args) != (2 if name in ("tuple", "Tuple") else 1):
                raise Unsupported(node, f"{name} takes one type")
            item = self.type(module, args[0])
            return TypeRef("seq", (item,) if item else ())
        if name in SETS:
            if len(args) != 1:
                raise Unsupported(node, f"{name} takes one type")
            item = self.type(module, args[0])
            return TypeRef("set", (item,) if item else ())
        if len(args) != 2:
            raise Unsupported(node, f"{name} takes a key type and a value type")
        k, v = self.type(module, args[0]), self.type(module, args[1])
        return TypeRef("dict", tuple(t for t in (k, v) if t))


def _subscript_args(node: ast.Subscript) -> list[ast.expr]:
    s = node.slice
    return list(s.elts) if isinstance(s, ast.Tuple) else [s]


def _is_typevar(loader: Loader, d: Def) -> bool:
    node = d.node
    if isinstance(node, ast.Call):
        b = loader.resolve(d.module, node.func)
        return isinstance(b, Std) and b.module == "typing" and b.name in ("TypeVar", "ParamSpec")
    return False
