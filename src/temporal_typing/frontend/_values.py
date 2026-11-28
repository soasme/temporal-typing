"""Static values (a model's constants and domains) and declared types.

A value is computed from source, never by running it: the evaluator knows
literals, the collections, arithmetic, comprehensions and the few builtins a
model needs, and nothing else.
"""

from __future__ import annotations

import ast

from ._load import Builtin, Def, Lib, Loader, Module, Unresolved
from ._report import Unsupported
from ._types import class_kind, enum_members
from .ir import FunctionValue, ModelValueRef, SymmetrySet, Value

MAX_VALUES = 1_000_000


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
