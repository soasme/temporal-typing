"""Static values (a model's constants and domains) and declared types.

A value is computed from source, never by running it: the evaluator knows
literals, the collections, arithmetic, comprehensions and the few builtins a
model needs, and nothing else. It computes with Python's own values, a list
a list and a set a set, so what Python rejects (a list in a set, a list
added to a tuple) it refuses; ``evaluate`` then gives the value a checker
reads: a tuple, frozenset or FunctionValue.
"""

from __future__ import annotations

import ast
from typing import Any, TypeGuard, cast

from ._load import Builtin, Def, Lib, Loader, Module, Unresolved
from ._report import Unsupported
from ._types import class_kind, enum_members
from .ir import FunctionValue, ModelValueRef, SymmetrySet, Value

MAX_VALUES = 1_000_000
MAX_INT = 10**4300 - 1  # the largest int Python prints
COLLECTIONS = (tuple, list, range, set, frozenset, dict)


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------


class Values:
    def __init__(self, loader: Loader) -> None:
        self.loader = loader
        self.cache: dict[int, Value] = {}
        self.active: set[int] = set()
        self.sizes: dict[int, tuple[Value, int]] = {}

    def evaluate(self, module: Module, node: ast.expr) -> Value:
        return _freeze(self._eval(module, node, {}))

    def _name(self, module: Module, node: ast.expr, env: dict[str, Value]) -> Value:
        assert isinstance(node, (ast.Name, ast.Attribute))
        if isinstance(node, ast.Name) and node.id in env:
            return env[node.id]
        binding = self.loader.resolve(module, node)
        if isinstance(binding, Def) and isinstance(binding.node, ast.expr):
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
            raise Unsupported(node, binding.message(), "unresolved-import")
        label = ast.unparse(node)
        if binding is None:
            raise Unsupported(node, f"{label!r} is not defined", "unknown-name")
        raise Unsupported(node, f"{label} is not a value a model can hold")

    def _eval(self, module: Module, node: ast.expr, env: dict[str, Value]) -> Value:
        value = self._compute(module, node, env)
        if isinstance(value, COLLECTIONS) and self.size(value) > MAX_VALUES:
            raise Unsupported(node, f"this value holds more than {MAX_VALUES:,} values, more than a model can check")
        if _is_int(value) and abs(value) > MAX_INT:
            raise Unsupported(node, "this int has more digits than Python prints")
        return value

    def size(self, value: Value) -> int:
        """How many values ``value`` holds, counting shared parts each time they occur, as a checker would."""
        if isinstance(value, range):
            try:
                return 1 + len(value)
            except OverflowError:  # more than a C ssize_t holds
                return MAX_VALUES + 1
        if not isinstance(value, COLLECTIONS):
            return 1
        known = self.sizes.get(id(value))
        if known is not None and known[0] is value:
            return known[1]
        parts = [v for pair in value.items() for v in pair] if isinstance(value, dict) else value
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
            return self._name(module, node, env)
        if isinstance(node, ast.Tuple):
            return tuple(self._items(module, node.elts, env))
        if isinstance(node, ast.List):
            return self._items(module, node.elts, env)
        if isinstance(node, ast.Set):
            return _set(node, set, self._items(module, node.elts, env, ordered=False))
        if isinstance(node, ast.Dict):
            items: dict[Value, Value] = {}
            for k, v in zip(node.keys, node.values, strict=True):
                self._entry(module, k, v, env, items)
            return items
        if isinstance(node, ast.UnaryOp):
            operand = self._eval(module, node.operand, env)
            if isinstance(node.op, ast.USub) and _is_int(operand):
                return -operand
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
        self, module: Module, k: ast.expr | None, v: ast.expr | None, env: dict[str, Value], into: dict[Value, Value]
    ) -> None:
        """Add ``k: v`` to ``into``, or, with ``k`` or ``v`` None, the dict the other one gives, as ``**`` does."""
        if k is None or v is None:
            unpacked = v if k is None else k
            assert unpacked is not None
            inner = self._eval(module, unpacked, env)
            if not isinstance(inner, dict):
                raise Unsupported(unpacked, "** takes a dict")
            into.update(inner)
        else:
            into[_hashable(k, self._eval(module, k, env))] = self._eval(module, v, env)

    def _items(self, module: Module, elts: list[ast.expr], env: dict[str, Value], ordered: bool = True) -> list[Value]:
        out: list[Value] = []
        for e in elts:
            if isinstance(e, ast.Starred):
                out.extend(_iterate(e, self._eval(module, e.value, env), ordered))
            else:
                out.append(self._eval(module, e, env))
        return out

    def _binop(self, module: Module, node: ast.BinOp, env: dict[str, Value]) -> Value:
        a = self._eval(module, node.left, env)
        b = self._eval(module, node.right, env)
        op = node.op
        if _is_int(a) and _is_int(b):
            x, y = int(a), int(b)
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
        if _is_set(a) and _is_set(b):
            if isinstance(op, ast.BitOr):
                return a | b
            if isinstance(op, ast.BitAnd):
                return a & b
            if isinstance(op, ast.Sub):
                return a - b
            if isinstance(op, ast.BitXor):
                return a ^ b
        if isinstance(op, ast.Add):
            if isinstance(a, tuple) and isinstance(b, tuple):
                return a + b
            if isinstance(a, list) and isinstance(b, list):
                return a + b
            if isinstance(a, str) and isinstance(b, str):
                return a + b
        if isinstance(op, ast.Mult) and (
            (isinstance(a, (tuple, list)) and _is_int(b)) or (_is_int(a) and isinstance(b, (tuple, list)))
        ):
            seq, n = (a, b) if isinstance(a, (tuple, list)) else (b, a)
            assert isinstance(seq, (tuple, list)) and isinstance(n, int)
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
                return range(*(int(a) for a in args if isinstance(a, int)))
            if name in ("frozenset", "set", "tuple", "list", "sorted"):
                if len(args) > 1:
                    raise Unsupported(node, f"{name}() takes at most one argument")
                items = _iterate(node, args[0], name not in ("frozenset", "set", "sorted")) if args else []
                if name in ("frozenset", "set"):
                    return _set(node, frozenset if name == "frozenset" else set, items)
                if name == "sorted":
                    try:
                        return sorted(cast(list[Any], items))
                    except TypeError:
                        raise Unsupported(node, "sorted() here takes values of one ordered type") from None
                return tuple(items) if name == "tuple" else items
            if name == "dict" and not args:
                return {}
            if name in ("len", "abs") and len(args) != 1 or name == "sum" and len(args) > 1:
                raise Unsupported(node, f"{name}() here takes one argument")
            if name == "len":
                return len(_iterate(node, args[0], False))
            if name in ("min", "max", "sum", "abs") and args:
                numbers = [args[0]] if name == "abs" else _iterate(node, args[0], False) if len(args) == 1 else args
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
            items = _iterate(node, args[0], False) if args else []
            if len(args) > 1:
                raise Unsupported(node, "Symmetry holds model values", "bad-domain")
            refs: list[ModelValueRef] = []
            for v in items:
                if not isinstance(v, ModelValueRef):
                    raise Unsupported(node, "Symmetry holds model values", "bad-domain")
                refs.append(v)
            return SymmetrySet(refs)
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
        pairs: dict[Value, Value] = {}
        ordered = isinstance(node, (ast.ListComp, ast.GeneratorExp))
        over_set = False  # a dict's then has no order to keep the last of a key given twice

        def loop(i: int, scope: dict[str, Value]) -> None:
            nonlocal over_set
            if len(results) + len(pairs) > MAX_VALUES:
                raise Unsupported(node, "too many values")
            if i == len(node.generators):
                if isinstance(node, ast.DictComp):
                    entry: dict[Value, Value] = {}
                    self._entry(module, node.key, node.value, scope, entry)  # value is None for {**d for ...}
                    if over_set and any(k in pairs for k in entry):
                        raise Unsupported(node, "a set's order is its hashes': this dict gives a key twice")
                    pairs.update(entry)
                else:
                    results.extend(self._items(module, [node.elt], scope, ordered))  # elt is Starred for [*x for ...]
                return
            gen = node.generators[i]  # never async: Python allows that only in an async def
            items = self._eval(module, gen.iter, scope)
            over_set = over_set or _is_set(items)
            for item in _iterate(gen.iter, items, ordered):
                inner = dict(scope)
                _bind(gen.target, item, inner)
                if all(_truth(c, self._eval(module, c, inner)) for c in gen.ifs):
                    loop(i + 1, inner)

        loop(0, dict(env))
        if isinstance(node, ast.DictComp):
            return pairs
        if isinstance(node, ast.SetComp):
            return _set(node, set, results)
        return results if isinstance(node, ast.ListComp) else tuple(results)


def _is_int(v: object) -> TypeGuard[int]:
    return isinstance(v, int) and not isinstance(v, bool)


def _truth(node: ast.AST, v: object) -> bool:
    if isinstance(v, (bool, int, str, *COLLECTIONS)) or v is None:
        return bool(v)
    raise Unsupported(node, f"{v!r} has no truth value here")


def _hashable(node: ast.AST, v: Value) -> Value:
    try:
        hash(v)
    except TypeError:
        raise Unsupported(node, f"{v!r} cannot be a set element or dict key") from None
    return v


def _is_set(v: object) -> TypeGuard[set[Value] | frozenset[Value]]:
    return isinstance(v, (set, frozenset)) and not isinstance(v, SymmetrySet)


def _set(node: ast.AST, kind: type[set[Value]] | type[frozenset[Value]], items: list[Value]) -> Value:
    return kind(_hashable(node, v) for v in items)


def _iterate(node: ast.AST, v: Value, ordered: bool = True) -> list[Value]:
    """The items of ``v``. A set's are in the order of Python's hashes, which
    for a str changes from run to run: refused where that order is seen."""
    if isinstance(v, (tuple, list, str, range, dict)):
        return list(v)
    if isinstance(v, (set, frozenset)):
        if ordered:
            raise Unsupported(node, "a set's order is its hashes': sorted(...) gives one")
        return sorted(v, key=repr)
    raise Unsupported(node, f"{v!r} is not a collection")


def _bind(target: ast.expr, value: Value, env: dict[str, Value]) -> None:
    if isinstance(target, ast.Name):
        env[target.id] = value
        return
    if isinstance(target, (ast.Tuple, ast.List)):
        if not isinstance(value, (tuple, list)) or len(value) != len(target.elts):
            raise Unsupported(target, f"cannot unpack {value!r} into {ast.unparse(target)}")
        for t, v in zip(target.elts, value, strict=True):
            _bind(t, v, env)
        return
    raise Unsupported(target, f"cannot bind {ast.unparse(target)}")


def _freeze(v: Value) -> Value:
    """``v`` as a checker reads it: a list, tuple or range a tuple, a set a frozenset, a dict a FunctionValue."""
    if isinstance(v, (tuple, list, range)):
        return tuple(_freeze(x) for x in v)
    if _is_set(v):
        return frozenset(_freeze(x) for x in v)
    if isinstance(v, dict):
        return FunctionValue(tuple((_freeze(k), _freeze(x)) for k, x in v.items()))
    return v
