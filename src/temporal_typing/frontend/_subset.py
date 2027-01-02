"""The Python a checker must give its meaning to (checker.md §4), and its levels.

``Checker.expression`` checks a predicate: every name is known, every
construct is in the subset, and nothing is above the clause's level.
``Checker.body`` checks a method or function body, and finds the state it
writes and the methods it calls.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from types import MappingProxyType
from typing import Literal

from ._load import Builtin, Def, External, Lib, Loader, Module, ModuleRef, Unresolved
from ._report import Report
from ._syntax import arity, drop_docstring, param_names, unstar
from ._types import class_kind, enum_members
from ._vocab import FAIRNESS_PRIMITIVES, TEMPORAL_PRIMITIVES, Level
from .ir import Code, FieldRole, Predicate, TypeRef

BUILTIN_ARITY: Mapping[str, tuple[int, int | None]] = MappingProxyType(
    {
        "len": (1, 1),
        "abs": (1, 1),
        "min": (1, None),
        "max": (1, None),
        "sum": (1, 1),
        "all": (1, 1),
        "any": (1, 1),
        "range": (1, 3),
        "enumerate": (1, 1),
        "sorted": (1, 1),
        "reversed": (1, 1),
        "zip": (1, None),
        "tuple": (0, 1),
        "list": (0, 1),
        "set": (0, 1),
        "frozenset": (0, 1),
        "dict": (0, 1),
    }
)
VALUE_METHODS = frozenset(
    {
        "union",
        "intersection",
        "difference",
        "symmetric_difference",
        "issubset",
        "issuperset",
        "isdisjoint",
        "keys",
        "values",
        "items",
        "get",
        "index",
        "count",
        "copy",
    }
)
MUTATORS = frozenset(
    {
        "append",
        "extend",
        "insert",
        "pop",
        "remove",
        "clear",
        "sort",
        "reverse",
        "add",
        "discard",
        "update",
        "difference_update",
        "intersection_update",
        "symmetric_difference_update",
        "popitem",
        "setdefault",
    }
)
FRESH_CALLS = frozenset({"list", "tuple", "set", "frozenset", "dict", "sorted"})
COPY_CALLS = FRESH_CALLS | {"reversed", "enumerate", "zip", "min", "max"}
"""The calls that make a value of the parts of their arguments."""
SET_OPERATIONS = frozenset({"union", "intersection", "difference", "symmetric_difference"})
ELEMENT_GETS = frozenset({"get", "pop", "setdefault", "popitem"})
VIEWS = frozenset({"keys", "values", "items"})
STORES: Mapping[str, int] = MappingProxyType({"append": 0, "appendleft": 0, "add": 0, "insert": 1, "setdefault": 1})
"""The methods that hold their arguments from this one on."""
MERGES: Mapping[str, Use] = MappingProxyType({"extend": "iter", "update": "parts"})
"""The methods that hold the parts of their argument, and their keyword arguments."""
TWICE = "a value held twice"
"""What a value owner is, where it is not a field: one value twice in one container."""
PARTS = "^"
"""Ends what a copy holds the parts of, as in ``rows^`` for ``list(self.rows)``: the copy is a value of its own, and shares only what is inside."""
PART = "*"
"""Ends a local that a value is a part of, as in ``mine*`` for ``mine[0]``: it is held as the local is, and not as a copy."""
NOWHERE = 1 << 20
"""A depth no value has: nothing below a value is shared."""
SCALAR = TypeRef("int")
VALUE_CALLS = frozenset({"len", "sum", "abs", "int", "str", "bool", "any", "all", "round", "isinstance", "repr"})
IMMUTABLE = frozenset({"int", "bool", "str", "none", "literal", "enum", "sort"})


Flow = tuple[dict[str, str], dict[str, set[str]], dict[str, int], dict[str, TypeRef | None]]
"""What a body's locals hold at a point: how each came to be, what it holds, how far down, and its type."""
Use = Literal["value", "parts", "iter"]
"""How a value is used: as it is, as the value a copy of it holds the parts of, or iterated (a dict as its keys)."""
MemberKind = Literal[FieldRole, "operator", "property", "action", "method", "refinement"]
"""What a member of a specification is, as a predicate or body may use it."""


@dataclass
class Members:
    """What the state ``s`` or ``self`` has: each member's kind, and the arity of each one called."""

    kinds: dict[str, MemberKind] = field(default_factory=dict)
    arities: dict[str, tuple[int, int]] = field(default_factory=dict)
    types: dict[str, TypeRef] = field(default_factory=dict)
    bodies: list[tuple[list[ast.stmt], str]] = field(default_factory=list)
    """The body of each method, and the name it gives the state."""
    writers: set[str] = field(default_factory=set)
    """The methods whose body may change the state."""

    @cached_property
    def changes(self) -> set[tuple[str, int]]:
        """The fields whose value, of a type that may change in place, some body changes in place, and how many elements down."""
        found = (c for stmts, state in self.bodies for c in changes_in_place(stmts, state))
        return {(f, d) for f, d in found if f in self.types and may_change(self.types[f])}

    @cached_property
    def changed(self) -> set[str]:
        return {f for f, _ in self.changes}

    @cached_property
    def changed_inside(self) -> set[str]:
        """The fields some body changes an element of in place, as in ``self.rows[0].append(1)``."""
        return {f for f, d in self.changes if d}

    def kind(self, name: str) -> MemberKind | None:
        return self.kinds.get(name)

    def arity(self, name: str) -> tuple[int, int]:
        return self.arities.get(name, (0, 0))


@dataclass
class Scope:
    """Where an expression or body is checked: built by ``Checker`` alone."""

    module: Module
    label: str
    limit: Level
    members: Members | None = None
    receiver: str | None = None
    names: dict[str, Level] = field(default_factory=dict)
    fairness: bool = False
    in_body: bool = False
    writes: bool = False
    locals: dict[str, str] = field(default_factory=dict)
    """In a body, how each local came to be: "param", "alias" (it may share a value) or "fresh"."""
    holders: dict[str, set[str]] = field(default_factory=dict)
    """The fields that may hold each local's value."""
    types: dict[str, TypeRef | None] = field(default_factory=dict)
    """The type of each local's value, where it is known."""
    depths: dict[str, int] = field(default_factory=dict)
    """How far down each local's parts are its own: the parts at this depth of it, and below, may be held by a field or a caller too."""
    repeating: bool = False


@dataclass
class BodyFacts:
    """What a body does: the state it writes, the methods it calls, and the opaque functions, by qualified name."""

    writes: set[str] = field(default_factory=set)
    calls: set[str] = field(default_factory=set)
    opaque: dict[str, Def] = field(default_factory=dict)


class Checker:
    def __init__(self, loader: Loader, report: Report) -> None:
        self.loader = loader
        self.report = report
        self.checked_functions: set[int] = set()
        self.unreadable_bodies: dict[int, str | None] = {}
        self.stubs: dict[int, dict[str, Def]] = {}

    def error(self, scope: Scope, node: ast.AST, code: Code, message: str) -> None:
        self.report.add(scope.module.at(node), code, message)

    # -- predicates -------------------------------------------------------

    def bind(self, p: Predicate, *, state: bool, allowed: set[str], label: str) -> bool:
        """Whether a predicate's parameters bind: the state first if ``state``, then names in ``allowed``."""
        params = list(p.params)
        ok = True
        if state:
            if not params:
                self.report.add(p.location, "bad-binding", f"{label} takes the state as its first parameter")
                return False
            params = params[1:]
        for name in params:
            if name not in allowed:
                want = ", ".join(sorted(allowed)) or "nothing else"
                self.report.add(p.location, "bad-binding", f"{label}: the parameter {name!r} binds nothing; it may take {want}")
                ok = False
        return ok

    def predicate_expr(self, p: Predicate) -> ast.expr | None:
        """A predicate's expression: the lambda's body, or the function's one ``return``."""
        if isinstance(p.node, ast.Lambda):
            return p.node.body
        body = drop_docstring(p.node.body)
        if len(body) == 1 and isinstance(body[0], ast.Return) and body[0].value is not None:
            return body[0].value
        self.report.add(p.location, "unsupported", f"the predicate function {p.node.name} is one return statement")
        return None

    def predicate(
        self,
        p: Predicate,
        label: str,
        limit: Level,
        members: Members | None = None,
        *,
        state: bool = False,
        names: dict[str, Level] | None = None,
        fairness: bool = False,
    ) -> None:
        """Check a predicate, its first parameter the state if ``state``, ``names`` its other parameters."""
        expr = self.predicate_expr(p)
        if expr is not None:
            receiver = p.params[0] if state else None
            scope = Scope(self.loader.module_at(p.location), label, limit, members, receiver, dict(names or {}), fairness)
            self._expr(scope, expr, facts=None)

    def wheres(self, t: TypeRef, label: str) -> None:
        """Check each ``Where`` on ``t`` and on the types inside it."""
        for w in t.wheres:
            if len(w.params) != 1:
                self.report.add(w.location, "bad-binding", f"a Where on {label} takes one parameter, the value")
                continue
            self.predicate(w, f"the Where on {label}", Level.CONSTANT, names={w.params[0]: Level.CONSTANT})
        for arg in t.args:
            self.wheres(arg, label)

    def expression(self, module: Module, node: ast.expr, label: str, limit: Level, members: Members, receiver: str) -> Level:
        """Check an expression over the state ``receiver``, and give its level."""
        return self._expr(Scope(module, label, limit, members, receiver), node, facts=None)

    # -- expressions ------------------------------------------------------

    def _raise_to(self, scope: Scope, node: ast.AST, level: Level) -> Level:
        if level > scope.limit:
            self.error(
                scope,
                node,
                "level-error",
                f"{scope.label} is about {scope.limit.about}, but {ast.unparse(node)} is about {level.about}",
            )
        return level

    def _exprs(self, scope: Scope, nodes: list[ast.expr], facts: BodyFacts | None) -> Level:
        return max((self._expr(scope, n, facts) for n in nodes), default=Level.CONSTANT)

    def _expr(self, scope: Scope, node: ast.expr, facts: BodyFacts | None) -> Level:
        """The level of ``node``. Operands are read by a loop, in source order, so a chain of any length reads."""
        level = Level.CONSTANT
        todo = [node]
        while todo:
            n = todo.pop()
            parts = self._operands(scope, n)
            if parts is None:
                level = max(level, self._term(scope, n, facts))
            else:
                todo.extend(reversed(parts))
        return level

    def _operands(self, scope: Scope, node: ast.expr) -> list[ast.expr] | None:
        """What an operator's level is the highest of, its own errors reported; None for any other expression."""
        if isinstance(node, ast.BoolOp):
            return node.values
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Invert):
                self.error(scope, node, "unsupported", "~ is not supported")
            return [node.operand]
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Div):
                self.error(scope, node, "unsupported", "/ gives a float; use //")
            elif isinstance(node.op, (ast.MatMult, ast.LShift, ast.RShift)):
                self.error(scope, node, "unsupported", f"{ast.unparse(node)!r}: this operator is not supported")
            return [node.left, node.right]
        if isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators, strict=True):
                if isinstance(op, (ast.Is, ast.IsNot)) and not any(
                    isinstance(x, ast.Constant) and (x.value is None or isinstance(x.value, bool)) for x in (node.left, right)
                ):
                    self.error(scope, node, "unsupported", "is compares with None, True or False only; use ==")
            return [node.left, *node.comparators]
        if isinstance(node, ast.IfExp):
            return [node.test, node.body, node.orelse]
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return [unstar(e) for e in node.elts]
        if isinstance(node, ast.Dict):
            return [*(k for k in node.keys if k is not None), *node.values]
        return None

    def _term(self, scope: Scope, node: ast.expr, facts: BodyFacts | None) -> Level:
        if isinstance(node, ast.Constant):
            if node.value is None or isinstance(node.value, (bool, int, str)):
                return Level.CONSTANT
            kind = "..." if node.value is Ellipsis else type(node.value).__name__
            self.error(scope, node, "unsupported", f"a {kind} has no meaning a checker can give it")
            return Level.CONSTANT
        if isinstance(node, ast.Name):
            return self._name(scope, node)
        if isinstance(node, ast.Attribute):
            return self._attribute(scope, node, facts)
        if isinstance(node, ast.Subscript):
            level = self._expr(scope, node.value, facts)
            s = node.slice
            if isinstance(s, ast.Slice):
                parts = [p for p in (s.lower, s.upper, s.step) if p is not None]
                return max(level, self._exprs(scope, parts, facts))
            return max(level, self._expr(scope, s, facts))
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return self._comprehension(scope, node, facts)
        if isinstance(node, ast.Call):
            return self._call(scope, node, facts)
        if isinstance(node, ast.Lambda):
            self.error(scope, node, "unsupported", "a lambda is not a value here")
            return Level.CONSTANT
        if isinstance(node, ast.NamedExpr):
            self.error(scope, node, "unsupported", ":= is not supported")
            return self._expr(scope, node.value, facts)
        if isinstance(node, ast.JoinedStr):
            self.error(scope, node, "unsupported", "f-strings are not supported")
            return Level.CONSTANT
        self.error(scope, node, "unsupported", f"{type(node).__name__.lower()} expressions are not supported")
        return Level.CONSTANT

    def _name(self, scope: Scope, node: ast.Name) -> Level:
        if node.id in scope.names:
            level = scope.names[node.id]
            if level >= Level.ACTION:
                return self._raise_to(scope, node, level)
            return level
        if node.id == scope.receiver:
            self.error(scope, node, "unsupported", f"{node.id} is the state; use its fields, as in {node.id}.x")
            return Level.STATE
        b = self.loader.resolve(scope.module, node)
        if isinstance(b, Def):
            if isinstance(b.node, ast.ClassDef):
                self.error(scope, node, "unsupported", f"the class {b.name} is not a value; a model value is {b.name}('name')")
            elif isinstance(b.node, ast.FunctionDef):
                self.error(scope, node, "unsupported", f"the function {b.name} is not a value; call it")
            return Level.CONSTANT
        if isinstance(b, Unresolved):
            self.error(scope, node, "unresolved-import", b.message())
            return Level.CONSTANT
        if b is None:
            self.error(scope, node, "unknown-name", f"{node.id!r} is not defined")
            return Level.CONSTANT
        if isinstance(b, Lib) or isinstance(b, Builtin):
            self.error(scope, node, "unsupported", f"{node.id} is not a value; call it")
            return Level.CONSTANT
        self.error(scope, node, "unsupported", f"{node.id} has no meaning a checker can give it")
        return Level.CONSTANT

    def _member(self, scope: Scope, node: ast.Attribute) -> str | None:
        """The kind of ``s.x``, reporting an unknown member."""
        assert scope.members is not None
        kind = scope.members.kind(node.attr)
        if kind is None:
            self.error(
                scope, node, "unknown-name", f"{node.attr!r} is not a constant, variable, operator or action of the specification"
            )
        return kind

    def _attribute(self, scope: Scope, node: ast.Attribute, facts: BodyFacts | None) -> Level:
        if isinstance(node.value, ast.Name) and node.value.id == scope.receiver and scope.members is not None:
            kind = self._member(scope, node)
            if kind == "constant":
                return Level.CONSTANT
            if kind in ("state", "ghost"):
                return self._raise_to(scope, node, Level.STATE)
            if kind == "property":
                return self._raise_to(scope, node, Level.STATE)
            if kind == "operator":
                self.error(scope, node, "unsupported", f"{node.attr} is an operator; call it, as in {ast.unparse(node)}()")
            elif kind == "action":
                self.error(scope, node, "unsupported", f"{node.attr} is an action, not a value")
            elif kind == "method":
                self.error(scope, node, "unsupported", f"{node.attr} is a method; call it")
            return Level.STATE
        owner = self.loader.resolve(scope.module, node.value)
        if isinstance(owner, Def) and isinstance(owner.node, ast.ClassDef) and class_kind(self.loader, owner) == "enum":
            if node.attr not in enum_members(owner):
                self.error(scope, node, "unknown-name", f"{owner.name} has no member {node.attr!r}")
            return Level.CONSTANT
        b = self.loader.resolve(scope.module, node)
        if isinstance(b, Def) and not isinstance(b.node, (ast.ClassDef, ast.FunctionDef)):
            return Level.CONSTANT
        if b is not None and not isinstance(b, Def):
            if isinstance(b, Unresolved):
                self.error(scope, node, "unresolved-import", b.message())
            else:
                self.error(scope, node, "unsupported", f"{ast.unparse(node)} is not a value; call it")
            return Level.CONSTANT
        self.error(scope, node, "unsupported", f"{ast.unparse(node)}: attributes of values are not supported")
        return self._expr(scope, node.value, facts)

    def _comprehension(self, scope: Scope, node: ast.expr, facts: BodyFacts | None) -> Level:
        assert isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
        saved = dict(scope.names)
        level = Level.CONSTANT
        try:
            for gen in node.generators:  # never async: an async def is not read
                it = self._expr(scope, gen.iter, facts)
                level = max(level, it)
                for name in self._targets(scope, gen.target):
                    scope.names[name] = it
                level = max(level, self._exprs(scope, gen.ifs, facts))
            if isinstance(node, ast.DictComp):  # from Python 3.15, value is None for {**d for ...}
                level = max(level, self._exprs(scope, [e for e in (node.key, node.value) if e is not None], facts))
            else:  # and elt Starred for [*x for ...]
                level = max(level, self._expr(scope, unstar(node.elt), facts))
        finally:
            scope.names = saved
        return level

    def _targets(self, scope: Scope, target: ast.expr) -> list[str]:
        if isinstance(target, ast.Name):
            return [target.id]
        if isinstance(target, (ast.Tuple, ast.List)):
            return [n for t in target.elts for n in self._targets(scope, t)]
        self.error(scope, target, "unsupported", f"cannot bind {ast.unparse(target)}; bind names or tuples of names")
        return []

    def _arity(self, scope: Scope, node: ast.Call, name: str, low: int, high: int | None) -> None:
        n = len(node.args)
        if n < low or (high is not None and n > high):
            want = str(low) if low == high else f"{low} to {high}" if high is not None else f"at least {low}"
            self.error(scope, node, "bad-arity", f"{name}() takes {want} argument{'s' if want != '1' else ''}, not {n}")

    def _call(self, scope: Scope, node: ast.Call, facts: BodyFacts | None, action_ok: bool = False) -> Level:
        func = node.func
        if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
            self.error(scope, node, "unsupported", "* and ** in a call are not supported")
            return Level.CONSTANT
        # s.member(...)
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == scope.receiver
            and scope.members is not None
        ):
            kind = self._member(scope, func)
            level = self._exprs(scope, node.args, facts)
            if node.keywords:
                self.error(scope, node, "unsupported", f"call {func.attr} with positional arguments")
            if kind is None:
                return Level.STATE
            if kind in ("operator", "action", "method"):
                low, high = scope.members.arity(func.attr)
                self._arity(scope, node, func.attr, low, high)
            if kind == "action":
                if facts is not None:
                    facts.calls.add(func.attr)
                    return Level.STATE
                if not action_ok:
                    self.error(
                        scope,
                        node,
                        "misplaced-clause",
                        f"{ast.unparse(node)} is an action; a predicate uses it as enabled({ast.unparse(node)}) or in a fairness formula",
                    )
                return max(level, Level.STATE)
            if kind == "method":
                if facts is None:
                    self.error(scope, node, "unsupported", f"{func.attr} is not Pure; a predicate calls Pure operators only")
                else:
                    facts.calls.add(func.attr)
                return Level.STATE
            if kind == "operator":
                if facts is not None:
                    facts.calls.add(func.attr)
                return self._raise_to(scope, node, max(level, Level.STATE))
            self.error(scope, node, "unsupported", f"{func.attr} is not callable")
            return Level.STATE
        b = self.loader.resolve(scope.module, func)
        if isinstance(b, Lib):
            return self._primitive(scope, node, b.name, facts)
        if isinstance(b, Builtin) and b.name in BUILTIN_ARITY:
            if node.keywords:
                self.error(scope, node, "unsupported", f"{b.name}() here takes no keyword arguments")
            least, most = BUILTIN_ARITY[b.name]
            self._arity(scope, node, b.name, least, most)
            return self._args(scope, node, facts)
        if isinstance(b, Def) and isinstance(b.node, ast.ClassDef):
            if class_kind(self.loader, b) == "sort":
                if (
                    len(node.args) != 1
                    or node.keywords
                    or not (
                        isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                        and node.args[0].value.isidentifier()
                    )
                ):
                    self.error(scope, node, "unsupported", f"{b.name}() takes one name, an identifier string")
                return Level.CONSTANT
            self.error(scope, node, "unsupported", f"constructing a {b.name} is not supported")
            return Level.CONSTANT
        if isinstance(b, Def) and isinstance(b.node, ast.FunctionDef):
            if node.keywords:
                self.error(scope, node, "unsupported", f"call {b.name} with positional arguments")
            a = b.node.args
            if a.vararg or a.kwarg or a.kwonlyargs:
                self.report.add(b.module.at(b.node), "unsupported", f"{b.name} takes plain parameters only")
            self._arity(scope, node, b.name, *arity(b.node, method=False))
            unread = (
                self.unreadable(b)
                if facts is not None
                and scope.writes
                and b.module is not scope.module
                and self.has_contract(b)
                and not self.opaque(b)
                else None
            )
            if unread is not None:
                assert facts is not None
                facts.opaque[b.qualname] = b
                self.report.add(
                    scope.module.at(node),
                    "unread-body",
                    f"{b.name}'s body is not one a checker reads ({unread}): its calls are taken by its contract, trusted",
                )
            elif not self.opaque(b):
                self.function(b)
            elif facts is not None and scope.writes:
                facts.opaque[b.qualname] = b
            else:
                self.error(
                    scope, node, "unsupported", f"{b.name} is opaque: an opaque function is called only from an action's body"
                )
            return self._args(scope, node, facts)
        if isinstance(func, ast.Attribute) and b is None:
            if func.attr in MUTATORS:
                if facts is None:
                    self.error(scope, node, "unsupported", f".{func.attr}() changes a value; a predicate changes nothing")
                    return self._expr(scope, func.value, facts)
                return max(self._mutation(scope, func.value, node, facts), self._args(scope, node, facts))
            if func.attr in VALUE_METHODS:
                return max(self._expr(scope, func.value, facts), self._args(scope, node, facts))
            self.error(scope, node, "unsupported", f".{func.attr}() is not supported")
            return self._args(scope, node, facts)
        if isinstance(b, (External, Unresolved)) and (stub := self.stub(scope.module, b.qualname)) is not None:
            if node.keywords:
                self.error(scope, node, "unsupported", f"call {ast.unparse(func)} with positional arguments")
            assert isinstance(stub.node, ast.FunctionDef)
            self._arity(scope, node, ast.unparse(func), *arity(stub.node, method=False))
            if facts is not None and scope.writes:
                facts.opaque[stub.qualname] = stub
            else:
                self.error(
                    scope,
                    node,
                    "unsupported",
                    f"{ast.unparse(func)} is taken by {stub.name}'s contract, which only an action's body calls it by",
                )
            return self._args(scope, node, facts)
        if isinstance(b, Unresolved):
            self.error(scope, node, "unresolved-import", b.message())
            return Level.CONSTANT
        if b is None:
            self.error(scope, node, "unknown-name", f"{ast.unparse(func)!r} is not defined")
            return Level.CONSTANT
        self.error(scope, node, "unsupported", f"{ast.unparse(func)}() is not supported")
        return Level.CONSTANT

    def _args(self, scope: Scope, node: ast.Call, facts: BodyFacts | None) -> Level:
        level = Level.CONSTANT
        for a in node.args:
            if isinstance(a, ast.GeneratorExp):
                level = max(level, self._comprehension(scope, a, facts))
            else:
                level = max(level, self._expr(scope, a, facts))
        return level

    def _primitive(self, scope: Scope, node: ast.Call, name: str, facts: BodyFacts | None) -> Level:
        if scope.in_body:
            self.error(scope, node, "misplaced-clause", f"{name}() belongs in a predicate, not in a body")
            return Level.CONSTANT
        kw = {k.arg: k.value for k in node.keywords}
        if name in FAIRNESS_PRIMITIVES:
            if not scope.fairness:
                self.error(scope, node, "misplaced-clause", f"{name}() belongs in a Fairness clause")
                return scope.limit
            if set(kw) - {"on"}:
                self.error(scope, node, "unsupported", f"{name}() takes an action and on=")
            self._arity(scope, node, name, 1, 1)
            if node.args:
                self._action_call(scope, node.args[0], name)
            if "on" in kw:
                on = self._expr(scope, kw["on"], facts)
                if on > Level.STATE:
                    self.error(scope, kw["on"], "level-error", f"{name}'s on= is the variables of one state")
            return self._raise_to(scope, node, Level.TEMPORAL)
        if kw:
            self.error(scope, node, "unsupported", f"{name}() takes no keyword arguments")
        if name in TEMPORAL_PRIMITIVES:
            self._arity(scope, node, name, TEMPORAL_PRIMITIVES[name], TEMPORAL_PRIMITIVES[name])
            self._args(scope, node, facts)
            return self._raise_to(scope, node, Level.TEMPORAL)
        if name == "prime":
            self._arity(scope, node, name, 1, 1)
            inner = self._args(scope, node, facts)
            if inner >= Level.ACTION:
                self.error(scope, node, "level-error", f"{ast.unparse(node)} primes an expression already about a step")
            return self._raise_to(scope, node, Level.ACTION)
        if name == "unchanged":
            self._arity(scope, node, name, 1, None)
            inner = self._args(scope, node, facts)
            if inner >= Level.ACTION:
                self.error(scope, node, "level-error", "unchanged() takes expressions of one state")
            return self._raise_to(scope, node, Level.ACTION)
        if name == "enabled":
            self._arity(scope, node, name, 1, 1)
            if node.args:
                self._action_call(scope, node.args[0], name)
            return self._raise_to(scope, node, Level.STATE)
        if name == "implies":
            self._arity(scope, node, name, 2, 2)
            return self._args(scope, node, facts)
        if name == "choose":
            self._arity(scope, node, name, 1, 2)
            level = self._expr(scope, node.args[0], facts) if node.args else Level.CONSTANT
            if len(node.args) == 2:
                pred = node.args[1]
                if (
                    not isinstance(pred, ast.Lambda)
                    or len(pred.args.args) != 1
                    or pred.args.vararg
                    or pred.args.kwarg
                    or pred.args.kwonlyargs
                ):
                    self.error(scope, pred, "unsupported", "choose() takes a lambda of one parameter")
                else:
                    saved = dict(scope.names)
                    scope.names[pred.args.args[0].arg] = level
                    try:
                        level = max(level, self._expr(scope, pred.body, facts))
                    finally:
                        scope.names = saved
            return level
        self.error(scope, node, "unsupported", f"{name}() is not an expression")
        return Level.CONSTANT

    def _action_call(self, scope: Scope, node: ast.expr, primitive: str) -> None:
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == scope.receiver
            and scope.members is not None
            and scope.members.kind(node.func.attr) == "action"
        ):
            self._call(scope, node, None, action_ok=True)
            return
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and scope.members is not None
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == scope.receiver
        ):
            self._member(scope, node.func)
            if scope.members.kind(node.func.attr) is not None:
                self.error(scope, node, "unsupported", f"{primitive}() takes an action, and {node.func.attr} is not one")
            return
        self.error(
            scope, node, "unsupported", f"{primitive}() takes an action call, as in {primitive}({scope.receiver or 's'}.act(...))"
        )

    # -- bodies -----------------------------------------------------------

    def opaque(self, d: Def) -> bool:
        """Whether the function ``d`` is marked ``Opaque()``, so that its body is not read."""
        returns = d.node.returns if isinstance(d.node, ast.FunctionDef) else None
        return returns is not None and any(
            isinstance(n, ast.Call) and self.loader.resolve(d.module, n.func) == Lib("Opaque") for n in ast.walk(returns)
        )

    def has_contract(self, d: Def) -> bool:
        """Whether the function ``d`` has a ``Requires`` or an ``Ensures``."""
        returns = d.node.returns if isinstance(d.node, ast.FunctionDef) else None
        return returns is not None and any(
            isinstance(n, ast.Call) and self.loader.resolve(d.module, n.func) in (Lib("Requires"), Lib("Ensures"))
            for n in ast.walk(returns)
        )

    def unreadable(self, d: Def) -> str | None:
        """Why a checker cannot read the function ``d``'s body, the first error in it, or None if it can."""
        key = id(d.node)
        if key not in self.unreadable_bodies:
            saved = self.report, self.checked_functions
            self.report, self.checked_functions = Report(), set()
            try:
                self.function(d)
            finally:
                trial = self.report
                self.report, self.checked_functions = saved
            errors = [e for e in trial.sorted() if e.severity == "error"]
            self.unreadable_bodies[key] = f"{errors[0].location}: {errors[0].message}" if errors else None
        return self.unreadable_bodies[key]

    def stub(self, module: Module, qualname: str) -> Def | None:
        """The function marked ``Opaque(f)``, ``f`` the function named ``qualname``, in ``module`` or a module it imports from."""
        modules = {id(module): module}
        for b in module.bindings.values():
            if isinstance(b, Def):
                modules.setdefault(id(b.module), b.module)
            elif isinstance(b, ModuleRef):
                modules.setdefault(id(b.module), b.module)
        for m in modules.values():
            if id(m) not in self.stubs:
                self.stubs[id(m)] = self._stubs_of(m)
            if qualname in self.stubs[id(m)]:
                return self.stubs[id(m)][qualname]
        return None

    def _stubs_of(self, module: Module) -> dict[str, Def]:
        """The functions of ``module`` marked ``Opaque(f)``, by the qualified name of ``f``."""
        out: dict[str, Def] = {}
        for b in module.bindings.values():
            if not (isinstance(b, Def) and b.module is module and isinstance(b.node, ast.FunctionDef) and b.node.returns):
                continue
            for n in ast.walk(b.node.returns):
                if isinstance(n, ast.Call) and len(n.args) == 1 and self.loader.resolve(module, n.func) == Lib("Opaque"):
                    target = self.loader.resolve(module, n.args[0])
                    if isinstance(target, (External, Unresolved)):
                        out.setdefault(target.qualname, b)
        return out

    def function(self, d: Def) -> None:
        """Check a module-level function's body, once: a contract's, or one a predicate or body calls."""
        with self.report.unit(d.unit("def"), d.module.at(d.node)):
            fn = d.node
            assert isinstance(fn, ast.FunctionDef)
            if id(fn) not in self.checked_functions:
                self.checked_functions.add(id(fn))
                self.body(d.module, fn.body, f"the function {d.name}", params=param_names(fn), writes=False)

    def body(
        self,
        module: Module,
        stmts: list[ast.stmt],
        label: str,
        members: Members | None = None,
        receiver: str | None = None,
        params: list[str] | None = None,
        types: Mapping[str, TypeRef] | None = None,
        *,
        writes: bool,
    ) -> BodyFacts:
        """Check a body, with ``params`` its parameters, of ``types``; it may write the state ``receiver`` if ``writes``."""
        facts = BodyFacts()
        names = dict.fromkeys(params or [], Level.CONSTANT)
        # Levels are a predicate's notion; a body is checked for its constructs.
        scope = Scope(module, label, Level.TEMPORAL, members, receiver, names, in_body=True, writes=writes)
        scope.locals = dict.fromkeys(names, "param")
        scope.types.update(types or {})
        self._block(scope, drop_docstring(stmts), facts, wrote=False)
        return facts

    def _block(self, scope: Scope, stmts: list[ast.stmt], facts: BodyFacts, wrote: bool) -> bool:
        for stmt in stmts:
            wrote = self._stmt(scope, stmt, facts, wrote)
        return wrote

    def _stmt(self, scope: Scope, stmt: ast.stmt, facts: BodyFacts, wrote: bool) -> bool:
        before = len(facts.writes)
        if isinstance(stmt, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            value = stmt.value
            if value is not None:
                self._expr(scope, value, facts)
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            if isinstance(stmt, ast.AnnAssign) and value is None:
                self.error(scope, stmt, "unsupported", "a declaration without a value does nothing here")
            fresh = value is not None and _is_fresh(value) and len(targets) == 1
            grows = isinstance(stmt, ast.AugAssign) and self._grows(scope, stmt)
            for target in targets:
                self._assign(scope, target, facts, fresh, augmented=isinstance(stmt, ast.AugAssign), grows=grows)
            if value is not None:
                self._puts(scope, value)
                self._passes(scope, value)
                if isinstance(stmt, ast.AugAssign):
                    self._augment(scope, stmt)
                for target in targets if not isinstance(stmt, ast.AugAssign) else []:
                    self._hold(scope, stmt, target, value)
        elif isinstance(stmt, ast.Expr):
            if isinstance(stmt.value, ast.Call):
                before_errors = len(self.report.items)
                self._call(scope, stmt.value, facts)
                self._puts(scope, stmt.value)
                self._passes(scope, stmt.value)
                if len(self.report.items) == before_errors and not self._has_effect(scope, stmt.value):
                    self.error(
                        scope,
                        stmt,
                        "unsupported",
                        "a value computed and thrown away; a statement here changes state or calls an action",
                    )
            elif not (isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)):
                self.error(scope, stmt, "unsupported", "a value computed and thrown away")
        elif isinstance(stmt, ast.If):
            self._expr(scope, stmt.test, facts)
            start = self._snapshot(scope)
            a = self._block(scope, stmt.body, facts, wrote)
            after = self._snapshot(scope)
            self._restore(scope, start)
            b = self._block(scope, stmt.orelse, facts, wrote)
            self._join(scope, after)
            wrote = wrote or a or b
        elif isinstance(stmt, (ast.For, ast.While)):
            if stmt.orelse:
                self.error(scope, stmt, "unsupported", f"{'for' if isinstance(stmt, ast.For) else 'while'}-else is not supported")
            if isinstance(stmt, ast.For):
                self._expr(scope, stmt.iter, facts)
                for name in self._targets(scope, stmt.target):
                    scope.names[name] = Level.CONSTANT
                    scope.locals[name] = "alias"
                self._loop_vars(scope, stmt.target, stmt.iter)
                self._iterate(scope, stmt)
            else:
                self._expr(scope, stmt.test, facts)
            loop_writes = writes_state(stmt.body, scope.receiver) if scope.writes else False
            start = self._snapshot(scope)
            wrote = self._block(scope, stmt.body, facts, wrote or loop_writes) or wrote
            if not scope.repeating:  # what one turn shares, the next changes in place
                scope.repeating = True
                self._block(scope, stmt.body, facts, wrote)
                scope.repeating = False
            self._join(scope, start)  # a loop may not run
        elif isinstance(stmt, ast.Return):
            if stmt.value is not None:
                self._expr(scope, stmt.value, facts)
        elif isinstance(stmt, (ast.Pass, ast.Break, ast.Continue)):
            pass
        elif isinstance(stmt, ast.Assert):
            self._expr(scope, stmt.test, facts)
        elif isinstance(stmt, ast.Raise):
            if wrote and scope.writes:
                self.error(
                    scope, stmt, "unsupported", "raise after the state has changed: a failed call must leave the state as it was"
                )
        elif isinstance(stmt, ast.Delete):
            for target in stmt.targets:
                if isinstance(target, ast.Subscript):
                    self._mutation(scope, target.value, target, facts)
                    self._expr(scope, target.slice, facts)
                else:
                    self.error(scope, target, "unsupported", "del takes an element, as in del self.d[k]")
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self.error(
                scope,
                stmt,
                "unsupported",
                f"a nested {'class' if isinstance(stmt, ast.ClassDef) else 'function'} is not supported",
            )
        else:
            words = {
                ast.Try: "try",
                ast.With: "with",
                ast.Global: "global",
                ast.Nonlocal: "nonlocal",
                ast.Import: "import",
                ast.ImportFrom: "import",
                ast.AsyncWith: "async with",
                ast.AsyncFor: "async for",
                ast.Match: "match",
            }
            word = next((w for t, w in words.items() if isinstance(stmt, t)), type(stmt).__name__)
            self.error(scope, stmt, "unsupported", f"{word} is not supported in a body")
        return wrote or len(facts.writes) > before

    def _has_effect(self, scope: Scope, call: ast.Call) -> bool:
        func = call.func
        if isinstance(func, ast.Attribute):
            if isinstance(func.value, ast.Name) and func.value.id == scope.receiver and scope.members is not None:
                return scope.members.kind(func.attr) in ("action", "method")
            return func.attr in MUTATORS
        return False

    def _grows(self, scope: Scope, stmt: ast.AugAssign) -> bool:
        """Whether ``x += v`` changes the value of ``x`` in place, as it does not for a number's."""
        return self._type_may_hold(self._type_of(scope, stmt.target)) and (
            self._type_may_hold(self._type_of(scope, stmt.value)) or isinstance(stmt.op, ast.Mult)
        )

    def _assign(
        self, scope: Scope, target: ast.expr, facts: BodyFacts, fresh: bool, augmented: bool, grows: bool = False
    ) -> None:
        if isinstance(target, ast.Name):
            if target.id == scope.receiver:
                self.error(scope, target, "unsupported", f"assigning {target.id} itself is not supported")
                return
            if augmented and target.id not in scope.locals and target.id not in scope.names:
                self.error(scope, target, "unknown-name", f"{target.id!r} is not defined")
            if not augmented:
                scope.locals[target.id] = "fresh" if fresh else "alias"
            scope.names[target.id] = Level.CONSTANT
            return
        if isinstance(target, (ast.Tuple, ast.List)):
            for t in target.elts:
                self._assign(scope, t.value if isinstance(t, ast.Starred) else t, facts, False, augmented, grows)
            return
        if isinstance(target, ast.Attribute):
            if isinstance(target.value, ast.Name) and target.value.id == scope.receiver and scope.members is not None:
                self._write(scope, target, target.attr, facts)
                return
            self.error(scope, target, "unsupported", f"assigning {ast.unparse(target)}: only the state's own fields are assigned")
            return
        assert isinstance(target, ast.Subscript)  # what else Python assigns to
        if grows:  # x[i] += v changes x[i] in place
            self._mutation(scope, target, target, facts)
            return
        self._mutation(scope, target.value, target, facts)
        self._expr(scope, target.slice, facts)

    # -- a value held twice ---------------------------------------------------
    #
    # Python holds one list, set or dict under two names, or twice in one
    # container; a checker holds two copies. The two differ only where one of
    # them is changed in place, so a value held twice is refused where some
    # body changes a field that holds it.
    #
    # Every expression is read for what it may hold: the fields whose value it
    # is, or has a part of, and the locals. A copy (list(x), x[:], [*x], x + y,
    # a comprehension over x) is a new container that holds the parts of what
    # it was made from; a value it holds twice is TWICE.

    def _hold(self, scope: Scope, node: ast.stmt, target: ast.expr, value: ast.expr) -> None:
        """``target = value``: what the local holds, or the state's field holds now."""
        if isinstance(target, (ast.Tuple, ast.List)):
            if (
                isinstance(value, (ast.Tuple, ast.List))
                and len(value.elts) == len(target.elts)
                and not any(isinstance(e, ast.Starred) for e in (*value.elts, *target.elts))
            ):
                if sorted(map(ast.unparse, value.elts)) != sorted(map(ast.unparse, target.elts)):  # not a swap
                    for t, v in zip(target.elts, value.elts, strict=True):
                        self._hold(scope, node, t, v)
            else:
                for t in target.elts:  # each is a part of the value
                    self._hold_part(scope, node, t.value if isinstance(t, ast.Starred) else t, value)
            return
        self._bind(scope, node, target, value, "value")

    def _hold_part(self, scope: Scope, node: ast.AST, target: ast.expr, value: ast.expr) -> None:
        """``target`` is bound to a part of ``value``."""
        if isinstance(target, (ast.Tuple, ast.List)):
            for t in target.elts:
                self._hold_part(scope, node, t.value if isinstance(t, ast.Starred) else t, value)
        else:
            self._bind(scope, node, target, value, "iter")

    def _bind(self, scope: Scope, node: ast.AST, target: ast.expr, value: ast.expr, use: Use) -> None:
        """``target`` is bound to ``value``, or to what ``value`` is iterated as if ``use`` is "iter"."""
        if isinstance(target, ast.Name):
            self._store(scope, target.id, value, use, replace=True)
            scope.types[target.id] = self._part_type(scope, value) if use == "iter" else self._type_of(scope, value)
        elif (root := _root(target)) is not None and root in scope.locals and root != scope.receiver:
            self._store(scope, root, value, use, down=_subscripts(target))  # mine[0] = v: mine holds v
        elif (place := self._place(scope, target)) is not None and not _is_slice(target):  # a slice is refused already
            self._keep(scope, node, place[0], place[1], value, use, inplace=isinstance(target, ast.Subscript))

    def _puts(self, scope: Scope, expr: ast.expr) -> None:
        """``x.append(v)``, ``x.update(y)`` and their like, anywhere in ``expr``: ``v`` is held by ``x`` now, or the parts of ``y``."""
        for call in ast.walk(expr):
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)):
                continue
            func = call.func
            values: Sequence[tuple[ast.expr, Use]]
            if func.attr in STORES:
                values = [(a, "value") for a in call.args[STORES[func.attr] :]]
            elif func.attr in MERGES:
                values = [*((a, MERGES[func.attr]) for a in call.args[:1]), *((k.value, "value") for k in call.keywords)]
            else:
                continue
            if (place := self._place(scope, func.value)) is not None:
                for value, use in values:
                    self._keep(scope, call, place[0], element(place[1]), value, use, inplace=True)
            elif (root := _root(func.value)) is not None and root in scope.locals and root != scope.receiver:
                for value, use in values:
                    self._store(scope, root, value, use, down=_subscripts(func.value) + 1)

    def _passes(self, scope: Scope, expr: ast.expr) -> None:
        """A call of an action or method of the state holds its arguments until it returns, and may keep them."""
        for call in ast.walk(expr):
            func = call.func if isinstance(call, ast.Call) else None
            if not (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == scope.receiver
                and scope.members is not None
                and func.attr in scope.members.writers
            ):
                continue
            assert isinstance(call, ast.Call)
            for a in (*call.args, *(k.value for k in call.keywords)):
                if (held := self._owners(scope, a)) and self._type_may_hold(self._type_of(scope, a)):
                    self.error(
                        scope,
                        a,
                        "unsupported",
                        f"{func.attr} may keep {ast.unparse(a)}, which {_named(sorted(held)[0])} holds; pass a copy, as in list(...)",
                    )
                self._share_locals(scope, a, "value")

    def _may_be_shared(self, scope: Scope, node: ast.AST, name: str) -> None:
        self.error(
            scope,
            node,
            "unsupported",
            f"{name} may be shared with the state or a caller; change a copy, as in {name} = list({name})",
        )

    def _keep(
        self, scope: Scope, node: ast.AST, target: str, kind: TypeRef | None, value: ast.expr, use: Use, *, inplace: bool = False
    ) -> None:
        """The field ``target`` now holds ``value``, or its parts (``use``), as an element or (``inplace``) a part of it: refused if a field that holds it is changed in place."""
        assert scope.members is not None
        if kind is not None and not may_change(kind):
            return  # the value is a number, a string: holding it twice changes nothing
        owners = self._owners(scope, value, use)
        self._conflict(scope, node, target, owners if inplace else {o for o in owners if _field_of(o) != target})
        self._share_locals(scope, value, use, target)

    def _conflict(self, scope: Scope, node: ast.AST, target: str, others: set[str]) -> None:
        """``target`` holds what ``others`` are, or hold the parts of (``rows^``): refused if a body changes either in place, or an element of either, for the parts."""
        assert scope.members is not None
        for other in sorted(others):
            changed = scope.members.changed_inside if other.endswith(PARTS) else scope.members.changed
            if {_field_of(other), target} & changed:
                self.error(
                    scope,
                    node,
                    "unsupported",
                    f"{target} would hold {_named(other)}, and a change of one would change the other; hold a copy, as in list(...)",
                )
                return

    def _share_locals(self, scope: Scope, value: ast.expr, use: Use, target: str | None = None) -> None:
        """What ``value`` is made of is held under another name now: a local that was its own is shared, and one whose parts a copy holds is not."""
        for entry in self._locals_of(scope, value, use):
            name = _field_of(entry)
            if target is not None:
                scope.holders.setdefault(name, set()).add(target + (PARTS if entry.endswith(PARTS) else ""))
                scope.depths[name] = min(scope.depths.get(name, NOWHERE), 1)
            if scope.locals.get(name) == "fresh" and not entry.endswith(PARTS):
                scope.locals[name] = "alias"

    def _augment(self, scope: Scope, stmt: ast.AugAssign) -> None:
        """``x += v``: ``x`` holds the parts of ``v`` too; ``x *= n``, the parts of ``x`` n times."""
        repeats = isinstance(stmt.op, ast.Mult) and self._nests(scope, stmt.target)
        use: Use = "parts" if isinstance(stmt.op, ast.BitOr) else "iter"
        target = stmt.target
        if isinstance(target, ast.Name):
            if target.id in scope.locals:
                if scope.locals[target.id] in ("alias", "param") and self._grows(scope, stmt):
                    self._may_be_shared(scope, target, target.id)
                self._store(scope, target.id, stmt.value, use, down=1)
                if repeats:
                    scope.holders[target.id].add(TWICE)
                    scope.depths[target.id] = min(scope.depths[target.id], 1)
        elif (root := _root(target)) is not None and root in scope.locals and root != scope.receiver:
            self._store(scope, root, stmt.value, use, down=_subscripts(target) + 1)  # mine[0] += v
        elif (place := self._place(scope, target)) is not None:
            if repeats and self._type_may_hold(place[1]):
                self._conflict(scope, stmt, place[0], {TWICE})
            self._keep(scope, stmt, place[0], place[1], stmt.value, use, inplace=True)

    @staticmethod
    def _snapshot(scope: Scope) -> Flow:
        return dict(scope.locals), {k: set(v) for k, v in scope.holders.items()}, dict(scope.depths), dict(scope.types)

    @staticmethod
    def _restore(scope: Scope, saved: Flow) -> None:
        scope.locals, scope.holders, scope.depths, scope.types = (
            dict(saved[0]),
            {k: set(v) for k, v in saved[1].items()},
            dict(saved[2]),
            dict(saved[3]),
        )

    @staticmethod
    def _join(scope: Scope, other: Flow) -> None:
        """After an ``if``, a local holds what it held in either branch."""
        locals_, holders, depths, types = other
        for name, state in locals_.items():
            here = scope.locals.get(name)
            scope.locals[name] = (
                state
                if here is None
                else here
                if state == here
                else "alias"
                if "fresh" not in (state, here)
                else "param"
                if "param" in (state, here)
                else "alias"
            )
        for name, held in holders.items():
            scope.holders.setdefault(name, set()).update(held)
        for name, depth in depths.items():
            scope.depths[name] = min(scope.depths.get(name, NOWHERE), depth)
        for name, t in types.items():
            if name in scope.types and scope.types[name] != t:
                scope.types[name] = None
            else:
                scope.types.setdefault(name, t)

    def _iterate(self, scope: Scope, loop: ast.For) -> None:
        """A loop that changes in place what it iterates over sees it change, where a checker iterates a copy."""
        if scope.members is None or scope.receiver is None:
            return
        held = {o for o in self._owners(scope, loop.iter) if not o.endswith(PARTS)}  # a copy is not changed by the loop
        if held:
            held &= scope.members.changed
        if held:
            changed = {f for f, _ in changes_in_place(loop.body, scope.receiver, frozenset(self._targets(scope, loop.target)))}
            for name in sorted(held & changed):
                self.error(
                    scope,
                    loop,
                    "unsupported",
                    f"{name} is changed by the loop that iterates over it; iterate over a copy, as in list({name})",
                )

    def _loop_vars(self, scope: Scope, target: ast.expr, source: ast.expr) -> None:
        """A loop's or comprehension's variables are parts of what it iterates over."""
        part = self._part_type(scope, source)
        for name in self._targets(scope, target):
            scope.holders[name] = self._held(scope, source, "iter", name)
            scope.types[name] = part

    def _store(self, scope: Scope, name: str, value: ast.expr, use: Use, *, replace: bool = False, down: int = 0) -> None:
        """The local ``name`` now holds ``value``, or its parts (``use``), ``down`` levels below it: the fields it is, and the parts of a parameter, or of a local that may be shared, that it holds."""
        held = self._held(scope, value, use, name)
        depth = _down(self._shared_from(scope, value) if use == "value" else _up(self._shared_from(scope, value)), down)
        if TWICE in held:
            depth = min(depth, 1)
        if replace:
            scope.holders[name] = held
            scope.depths[name] = depth
        else:
            scope.holders.setdefault(name, set()).update(held)
            scope.depths[name] = min(scope.depths.get(name, NOWHERE), depth)
        self._share_locals(scope, value, use)

    def _shared_from(self, scope: Scope, node: ast.expr) -> int:
        """How far down ``node``'s value has parts that the state or a caller holds too: 0 if the value itself is, 1 if its elements are, NOWHERE if none is."""
        depth = self._shared_from_expr(scope, node)
        levels = _levels(self._type_of(scope, node))
        return NOWHERE if levels is not None and depth >= levels else depth  # below its type's containers are numbers

    def _shared_from_expr(self, scope: Scope, node: ast.expr) -> int:
        if isinstance(node, ast.Name):
            if scope.locals.get(node.id) != "fresh":
                return 0  # a parameter, an alias, a loop variable: the value itself
            return scope.depths.get(node.id, 1 if scope.holders.get(node.id) else NOWHERE)
        if isinstance(node, ast.Subscript):
            inner = self._shared_from(scope, node.value)
            return max(inner, 1) if _is_slice(node) else _up(inner)  # a slice is a copy, an element is one level up
        if isinstance(node, (ast.Constant, ast.Compare, ast.UnaryOp)):
            return NOWHERE
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return min((self._within(scope, e) for e in node.elts), default=NOWHERE)
        if isinstance(node, ast.Dict):
            return min(
                (
                    self._within(scope, v) if k is not None else self._copied(scope, v)
                    for k, v in zip(node.keys, node.values, strict=True)
                ),
                default=NOWHERE,
            )
        if isinstance(node, ast.BinOp):
            both = min(self._shared_from(scope, node.left), self._shared_from(scope, node.right))
            return min(both, 1) if isinstance(node.op, ast.Mult) else max(both, 1)  # x * 2 holds each of x's parts twice
        if isinstance(node, ast.IfExp):
            return min(self._shared_from(scope, node.body), self._shared_from(scope, node.orelse))
        if isinstance(node, ast.BoolOp):
            return min(self._shared_from(scope, e) for e in node.values)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            return self._shared_from_comprehension(scope, node)
        if isinstance(node, ast.Call):
            return self._shared_from_call(scope, node)
        return 0

    def _within(self, scope: Scope, element: ast.expr) -> int:
        """How far down a container of ``element``, or of the elements of ``*element``, has parts held elsewhere."""
        if isinstance(element, ast.Starred):
            return self._copied(scope, element.value)
        return _down(self._shared_from(scope, element), 1)

    def _copied(self, scope: Scope, node: ast.expr) -> int:
        """How far down a copy of ``node``'s value has them: its elements are the copy's."""
        return max(self._shared_from(scope, node), 1)

    def _shared_from_comprehension(self, scope: Scope, node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp) -> int:
        saved = dict(scope.locals)
        try:
            for gen in node.generators:
                for n in self._targets(scope, gen.target):
                    scope.locals[n] = "alias"
            if isinstance(node, ast.DictComp):
                return self._copied(scope, node.key) if node.value is None else _down(self._shared_from(scope, node.value), 1)
            return self._within(scope, node.elt)
        finally:
            scope.locals = saved

    def _shared_from_call(self, scope: Scope, node: ast.Call) -> int:
        func = node.func
        args = [a.value if isinstance(a, ast.Starred) else a for a in node.args]
        every = [*args, *(k.value for k in node.keywords)]
        if isinstance(func, ast.Name) and func.id in VALUE_CALLS:
            return NOWHERE
        if isinstance(func, ast.Name) and func.id in COPY_CALLS:
            if func.id in ("min", "max") and len(args) == 1:
                return _up(self._shared_from(scope, args[0]))  # an element of it
            return max(min((self._shared_from(scope, a) for a in args), default=NOWHERE), 1)
        if isinstance(func, ast.Attribute) and not (isinstance(func.value, ast.Name) and func.value.id == scope.receiver):
            inner = self._shared_from(scope, func.value)
            if func.attr == "copy" or func.attr in VIEWS:
                return max(inner, 1)
            if func.attr in SET_OPERATIONS:
                return max(min([inner, *(self._shared_from(scope, a) for a in args)]), 1)
            if func.attr in ELEMENT_GETS:
                return min([_up(inner), *(self._shared_from(scope, a) for a in args[1:])])
        # a method of the state may give a field; a function of the module, anything made of its arguments
        if isinstance(func, ast.Name) and all(self._shared_from(scope, a) >= NOWHERE for a in every):
            return NOWHERE
        return 0

    def _held(self, scope: Scope, value: ast.expr, use: Use, name: str) -> set[str]:
        """What a local ``name`` bound to ``value`` holds: the fields it is, or has the parts of, and the parts of the parameters and shared locals it is made of, which are the caller's or the state's own."""
        held = self._owners(scope, value, use)
        for n in self._locals_of(scope, value, use):
            if scope.locals.get(_field_of(n)) in ("param", "alias") and _field_of(n) != name:
                held.add(_deep(n))
        return held

    def _owners(self, scope: Scope, value: ast.expr, use: Use = "value") -> set[str]:
        """The fields whose value ``value`` may be, or hold: TWICE if it holds a value twice; ``rows^`` if it is a copy that holds the parts of ``rows``."""
        fields: set[str] = set()
        names: set[str] = set()
        self._refs(scope, value, use, fields, names)
        for name in names:
            held = scope.holders.get(_field_of(name), set())
            fields |= {_field_of(f) for f in held} if name.endswith(PART) else held
        return {_field_of(f) for f in fields} if use == "iter" else fields  # an element of a copy is a value of the original

    def _locals_of(self, scope: Scope, value: ast.expr, use: Use = "value") -> set[str]:
        """The locals whose value ``value`` may be, or hold."""
        names: set[str] = set()
        self._refs(scope, value, use, set(), names)
        return names

    def _place(self, scope: Scope, node: ast.expr) -> tuple[str, TypeRef | None] | None:
        """The field ``node`` is, or a part of, and the type of that part if it is known."""
        members = scope.members
        if members is None or scope.receiver is None:
            return None
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == scope.receiver:
                return (node.attr, members.types[node.attr]) if node.attr in members.types else None
            inner = self._place(scope, node.value)
            return None if inner is None else (inner[0], None)
        if isinstance(node, ast.Subscript):
            inner = self._place(scope, node.value)
            if inner is None:
                return None
            return inner[0], inner[1] if _is_slice(node) else element(inner[1])
        return None

    def _type_of(self, scope: Scope, node: ast.expr) -> TypeRef | None:
        """The type of ``node`` where it is known: a field, a part of one, a number, or a local bound to one."""
        if isinstance(node, (ast.Constant, ast.Compare, ast.UnaryOp)):
            return SCALAR
        if isinstance(node, ast.Name):
            return scope.types.get(node.id)
        if isinstance(node, (ast.Attribute, ast.Subscript)):
            if (place := self._place(scope, node)) is not None:
                return place[1]
            if isinstance(node, ast.Subscript):
                inner = self._type_of(scope, node.value)
                return inner if _is_slice(node) else element(inner)
            return None
        if isinstance(node, ast.BinOp):
            left, right = self._type_of(scope, node.left), self._type_of(scope, node.right)
            if left is not None and right is not None and not may_change(left) and not may_change(right):
                return SCALAR
            return next((t for t in (left, right) if t is not None and may_change(t)), None)
        if isinstance(node, (ast.IfExp, ast.BoolOp)):
            branches = [node.body, node.orelse] if isinstance(node, ast.IfExp) else node.values
            kinds = {self._type_of(scope, b) for b in branches}
            return kinds.pop() if len(kinds) == 1 else None
        if isinstance(node, (ast.List, ast.Set, ast.Tuple)):
            items = [self._type_of(scope, e) for e in node.elts]
            if items and all(t is not None and not may_change(t) for t in items):  # [] may come to hold lists
                return TypeRef("set" if isinstance(node, ast.Set) else "seq", (SCALAR,))
            return None
        if isinstance(node, (ast.ListComp, ast.SetComp)):
            item = self._type_of(scope, node.elt)
            if item is not None and not may_change(item):
                return TypeRef("set" if isinstance(node, ast.SetComp) else "seq", (SCALAR,))
            return None
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                if func.id in VALUE_CALLS:
                    return SCALAR
                if func.id == "range":
                    return TypeRef("seq", (SCALAR,))
                if func.id in COPY_CALLS and len(node.args) == 1:
                    return self._type_of(scope, node.args[0])
            elif isinstance(func, ast.Attribute):
                inner = self._type_of(scope, func.value)
                if func.attr == "copy":
                    return inner
                if inner is not None and inner.kind == "dict":
                    if func.attr in ("get", "pop", "setdefault"):
                        return inner.args[1]
                    if func.attr == "values":
                        return TypeRef("seq", (inner.args[1],))
                    if func.attr == "items":
                        return TypeRef("seq", (TypeRef("tuple", inner.args),))
                elif inner is not None and func.attr == "pop":
                    return element(inner)
        return None

    def _part_type(self, scope: Scope, node: ast.expr) -> TypeRef | None:
        """The type of what ``node`` is iterated as, or unpacked into, if it is known."""
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "enumerate" and node.args:
            part = self._part_type(scope, node.args[0])
            return None if part is None else TypeRef("tuple", (SCALAR, part))
        t = self._type_of(scope, node)
        return t.args[0] if t is not None and t.kind == "dict" else element(t)  # a dict is iterated as its keys

    @staticmethod
    def _type_may_hold(t: TypeRef | None, use: Use = "value") -> bool:
        """Whether a value of type ``t``, or its parts, or what it is iterated as, may be changed in place."""
        if t is None:
            return True
        if use == "value":
            return may_change(t)
        part = t.args[0] if use == "iter" and t.kind == "dict" else element(t)
        return may_change(t if part is None else part)

    def _nests(self, scope: Scope, node: ast.expr) -> bool:
        """Whether a part of the value of ``node`` may be changed in place."""
        return self._type_may_hold(self._type_of(scope, node), "parts")

    def _refs(self, scope: Scope, node: ast.expr, use: Use, fields: set[str], names: set[str]) -> None:
        """Add to ``fields`` the fields, and to ``names`` the locals, whose value ``node`` may be or hold; a copy of it ("parts"), or what it is iterated as ("iter"), holds their parts.

        A copy holds the parts of a field or local, and so ends it with ``^``. What else is made of one
        of them (an element, a call) may be a part itself, which is held as the field is.
        """
        if _keeps_copies(node):
            self._refs_of(scope, node, use, fields, names)
            return
        inner_fields: set[str] = set()
        inner_names: set[str] = set()
        self._refs_of(scope, node, use, inner_fields, inner_names)
        fields |= {_field_of(f) for f in inner_fields}
        names |= {_field_of(n) + PART for n in inner_names}

    def _refs_of(self, scope: Scope, node: ast.expr, use: Use, fields: set[str], names: set[str]) -> None:
        members = scope.members
        if isinstance(node, ast.Name):
            if node.id in scope.locals and self._type_may_hold(scope.types.get(node.id), use):
                names.add(node.id)
        elif isinstance(node, (ast.Attribute, ast.Subscript)):
            if _is_slice(node):
                assert isinstance(node, ast.Subscript)
                self._combine(scope, [(node.value, "parts")], fields, names)
            elif (place := self._place(scope, node)) is not None:
                if self._type_may_hold(place[1], use):
                    fields.add(place[0])
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == scope.receiver:
                # a property or operator may give any field's own value
                fields.update(() if members is None else (f for f, t in members.types.items() if may_change(t)))
            elif not _indexes_local(node) or self._type_may_hold(
                self._type_of(scope, node), use
            ):  # list(param[0]) of a list[int] holds nothing
                self._refs(scope, node.value, use, fields, names)
        elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            self._combine(
                scope, [(e.value, "iter") if isinstance(e, ast.Starred) else (e, "value") for e in node.elts], fields, names
            )
        elif isinstance(node, ast.Dict):
            self._combine(
                scope,
                [(v, "value" if k is not None else "parts") for k, v in zip(node.keys, node.values, strict=True)],
                fields,
                names,
            )
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            self._refs_comprehension(scope, node, fields, names)
        elif isinstance(node, ast.IfExp):
            for branch in (node.body, node.orelse):
                self._refs(scope, branch, use, fields, names)
        elif isinstance(node, ast.BoolOp):
            for e in node.values:
                self._refs(scope, e, use, fields, names)
        elif isinstance(node, ast.BinOp):
            self._combine(scope, [(node.left, "parts"), (node.right, "parts")], fields, names)
            if isinstance(node.op, ast.Mult) and any(self._nests(scope, e) for e in (node.left, node.right)):
                fields.add(TWICE)  # [x] * 2 holds x twice
        elif isinstance(node, ast.Starred):
            self._refs(scope, node.value, "iter", fields, names)
        elif isinstance(node, ast.Call):
            self._refs_call(scope, node, fields, names)

    def _refs_comprehension(
        self, scope: Scope, node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp, fields: set[str], names: set[str]
    ) -> None:
        """What a comprehension holds: a part of what it iterates over for each of its variables, and what it names besides, as many times as it runs."""
        variables = {n for gen in node.generators for n in self._targets(scope, gen.target)}
        tops = {n for gen in node.generators if self._is_top(scope, gen.iter) for n in self._targets(scope, gen.target)}
        saved = (dict(scope.locals), dict(scope.holders), dict(scope.types))
        try:
            for gen in node.generators:
                self._loop_vars(scope, gen.target, gen.iter)
                for n in self._targets(scope, gen.target):
                    scope.locals[n] = "alias"
            if isinstance(node, ast.DictComp):
                elt, spread = (node.key, True) if node.value is None else (node.value, False)  # from Python 3.15, {**d for ...}
            else:
                elt, spread = node.elt, isinstance(node.elt, ast.Starred)
            inner_fields: set[str] = set()
            inner_names: set[str] = set()
            self._refs(scope, unstar(elt), "iter" if spread else "value", inner_fields, inner_names)
            own = {n for n in map(_field_of, inner_names) if n in variables}
            for n in own:
                held = scope.holders.get(n, set())
                fields |= {_deep(h) for h in held} if n in tops else held
            inner_names = {n for n in inner_names if _field_of(n) not in own}
            if inner_fields or inner_names:
                fields.add(TWICE)  # what the element names besides its variables, each element holds
            fields |= inner_fields
            names |= inner_names
        finally:
            scope.locals, scope.holders, scope.types = saved

    def _refs_call(self, scope: Scope, node: ast.Call, fields: set[str], names: set[str]) -> None:
        func = node.func
        members = scope.members
        args = [(a.value if isinstance(a, ast.Starred) else a) for a in node.args]
        if isinstance(func, ast.Name):
            if func.id in VALUE_CALLS:
                return  # len(x) and its like give a value of their own
            # list(x), sorted(x), enumerate(x), min(x) and its like make a value of the parts of x; min(x, y) is x or y
            use: Use = "value"
            if func.id in COPY_CALLS and (len(args) == 1 or func.id not in ("min", "max")):
                use = "parts" if func.id == "dict" else "iter"
            parts: Sequence[tuple[ast.expr, Use]] = [*((a, use) for a in args), *((k.value, "value") for k in node.keywords)]
            self._combine(scope, parts, fields, names)
            return
        if not isinstance(func, ast.Attribute):
            return
        if isinstance(func.value, ast.Name) and func.value.id == scope.receiver:
            # a method of the state may give any field's own value
            fields.update(() if members is None else (f for f, t in members.types.items() if may_change(t)))
            self._combine(scope, [(a, "value") for a in (*args, *(k.value for k in node.keywords))], fields, names)
            return
        if func.attr == "copy":
            self._combine(scope, [(func.value, "parts")], fields, names)
        elif func.attr in VIEWS and func.attr != "keys":
            self._refs(scope, func.value, "parts", fields, names)
        elif func.attr in ELEMENT_GETS:  # an element of it, or the default
            self._refs(scope, func.value, "parts", fields, names)
            self._combine(scope, [(a, "value") for a in args[1:]], fields, names)
        elif func.attr in SET_OPERATIONS:
            self._combine(scope, [(func.value, "parts"), *((a, "parts") for a in args)], fields, names)

    def _combine(self, scope: Scope, parts: Sequence[tuple[ast.expr, Use]], fields: set[str], names: set[str]) -> None:
        """What a container made of ``parts`` (each an element, or a value whose parts are elements) holds: TWICE if two of them hold one value."""
        seen: set[str] = set()
        for part, use in parts:
            f: set[str] = set()
            n: set[str] = set()
            self._refs(scope, part, use, f, n)
            if use != "value" and self._is_top(scope, part):  # the container is new, and holds what the part holds
                f, n = {_deep(x) for x in f}, {_deep(x) for x in n}
            held = {_field_of(x) for x in f}
            held |= {_field_of(key) for name in n for key in scope.holders.get(_field_of(name), set())}
            held |= {f"<{_field_of(name)}>" for name in n}
            if seen & held:
                fields.add(TWICE)
            seen |= held
            fields |= f
            names |= n

    def _is_top(self, scope: Scope, node: ast.expr) -> bool:
        """Whether ``node`` is a local or a place: what it is, is the value itself, so a copy of it holds the parts."""
        if isinstance(node, ast.Name):
            return True
        return isinstance(node, (ast.Attribute, ast.Subscript)) and not _is_slice(node) and self._place(scope, node) is not None

    def _write(self, scope: Scope, node: ast.AST, name: str, facts: BodyFacts) -> None:
        assert scope.members is not None
        kind = scope.members.kind(name)
        if kind is None:
            self.error(scope, node, "unknown-name", f"{name!r} is not a variable of the specification; declare it State[...]")
        elif kind not in ("state", "ghost"):
            self.error(
                scope,
                node,
                "bad-write",
                f"{name} is {'a constant' if kind == 'constant' else 'not a variable'}; it cannot be assigned",
            )
        elif not scope.writes:
            self.error(scope, node, "bad-write", f"{scope.label} is Pure, but writes {name}")
        else:
            facts.writes.add(name)

    def _mutation(self, scope: Scope, value: ast.expr, node: ast.AST, facts: BodyFacts) -> Level:
        """``value`` is changed in place: it must be the state's field or a fresh local."""
        root = value
        depth = 0
        while isinstance(root, ast.Subscript):
            self._expr(scope, root.slice, facts)
            depth += not _is_slice(root)
            root = root.value
        if (
            isinstance(root, ast.Attribute)
            and isinstance(root.value, ast.Name)
            and root.value.id == scope.receiver
            and scope.members is not None
        ):
            self._write(scope, root, root.attr, facts)
            for name, held in scope.holders.items():
                if root.attr in held or depth and root.attr + PARTS in held:
                    self.error(
                        scope,
                        node,
                        "unsupported",
                        f"{name} holds {root.attr}'s value, which this would change; change a copy, or assign {root.attr} a new value",
                    )
                    break
            return Level.STATE
        if isinstance(root, ast.Name) and root.id != scope.receiver:
            state = scope.locals.get(root.id)
            if (
                state == "fresh"
                and isinstance(value, ast.Subscript)
                and (held := scope.holders.get(root.id))
                and (not depth or depth >= scope.depths.get(root.id, 1))  # the parts above it are the local's own
            ):
                self.error(
                    scope,
                    node,
                    "unsupported",
                    f"{root.id} holds {_named(sorted(held)[0])} in it; change a copy of what it holds, as in list(...)",
                )
                return Level.CONSTANT
            if state == "fresh":
                return Level.CONSTANT
            if state in ("alias", "param") or root.id in scope.names:  # a comprehension's variable is an alias too
                self._may_be_shared(scope, node, root.id)
                return Level.CONSTANT
            self.error(scope, root, "unknown-name", f"{root.id!r} is not defined")
            return Level.CONSTANT
        self.error(scope, node, "unsupported", f"changing {ast.unparse(value)} in place is not supported")
        return Level.CONSTANT


def _subscripts(node: ast.expr) -> int:
    """How many elements down ``node`` is of the name it starts at, as in 2 for ``mine[0][1]``."""
    count = 0
    while isinstance(node, ast.Subscript):
        count += not _is_slice(node)
        node = node.value
    return count


def _root(node: ast.expr) -> str | None:
    """The name a subscript chain starts at, as in ``mine`` for ``mine[0][1]``."""
    while isinstance(node, ast.Subscript):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def _indexes_local(node: ast.expr) -> bool:
    """Whether ``node`` is a local indexed, ``param[0][1]``, whose type is its declared type's element."""
    while isinstance(node, ast.Subscript) and not _is_slice(node):
        node = node.value
    return isinstance(node, ast.Name)


def _is_slice(node: ast.expr) -> bool:
    return isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice)


def _named(owner: str) -> str:
    if owner == TWICE:
        return owner
    return f"{owner.removesuffix(PARTS)}'s parts" if owner.endswith(PARTS) else f"{owner}'s value"


def _field_of(owner: str) -> str:
    """The field or local an owner is of: ``rows`` for ``rows^``."""
    return owner.rstrip(PARTS + PART)


def _down(depth: int, by: int = 1) -> int:
    """The depth of the same parts of a container ``by`` levels further out."""
    return NOWHERE if depth >= NOWHERE else depth + by


def _up(depth: int) -> int:
    """The depth of the same parts of an element of the value: one level less."""
    return NOWHERE if depth >= NOWHERE else max(depth - 1, 0)


def _levels(t: TypeRef | None) -> int | None:
    """How many levels of containers a value of type ``t`` may have: 0 for a number, 1 for ``list[int]``; None if it is not known."""
    if t is None:
        return None
    if not may_change(t):
        return 0
    if t.kind in ("seq", "set", "dict", "tuple", "union"):
        parts = t.args[1:] if t.kind == "dict" else t.args
        inner = [_levels(a) for a in parts]
        return None if None in inner else (1 if t.kind != "union" else 0) + max((i for i in inner if i is not None), default=0)
    return None


def _deep(owner: str) -> str:
    return owner if owner == TWICE or owner.endswith(PARTS) else owner + PARTS


def _keeps_copies(node: ast.expr) -> bool:
    """Whether what ``node`` holds the parts of is still only its parts: a copy, a display, a choice; an element or the result of a call may be a part itself."""
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name):
            return func.id in COPY_CALLS and not (func.id in ("min", "max") and len(node.args) == 1)
        return isinstance(func, ast.Attribute) and (func.attr == "copy" or func.attr in SET_OPERATIONS)
    if isinstance(node, ast.Subscript):
        return _is_slice(node)
    return isinstance(
        node,
        (
            ast.Name,
            ast.List,
            ast.Tuple,
            ast.Set,
            ast.Dict,
            ast.ListComp,
            ast.SetComp,
            ast.GeneratorExp,
            ast.DictComp,
            ast.IfExp,
            ast.BoolOp,
            ast.BinOp,
            ast.Starred,
        ),
    )


def element(t: TypeRef | None) -> TypeRef | None:
    """The type of an element of a ``t``, if it is known: one that may change in place, of a tuple's."""
    if t is None or not t.args:
        return None
    if t.kind == "dict":
        return t.args[1]
    if t.kind in ("seq", "set"):
        return t.args[0]
    if t.kind == "tuple":
        return next((a for a in t.args if may_change(a)), t.args[0])
    return None


def may_change(t: TypeRef) -> bool:
    """Whether a value of type ``t`` may be changed in place: a list, a set, a dict; a tuple or union of one."""
    if t.kind in IMMUTABLE:
        return False
    if t.kind in ("tuple", "union"):
        return any(may_change(a) for a in t.args)
    return True


def changes_in_place(stmts: list[ast.stmt], receiver: str, keys: frozenset[str] = frozenset()) -> Iterator[tuple[str, int]]:
    """Each field of ``receiver`` that ``stmts`` change in place, and how many elements down, but the element a name in ``keys`` is the key of."""
    for stmt in stmts:
        for node in ast.walk(stmt):
            stored = isinstance(node, (ast.Assign, ast.Delete))  # x[i] = v changes x, where x[i].append(v) changes x[i]
            if stored:
                targets = [t for t in node.targets if not isinstance(t, (ast.Attribute, ast.Name))]
            elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
                targets = [node.target]
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in MUTATORS:
                targets = [node.func.value]
            else:
                continue
            for t in targets:
                if (
                    isinstance(t, ast.Subscript)
                    and isinstance(t.slice, ast.Name)
                    and t.slice.id in keys
                    and not isinstance(node, ast.Delete)
                ):
                    continue
                for part in ast.walk(t) if isinstance(t, (ast.Tuple, ast.List)) else (t,):
                    field = _field(part, receiver)
                    if field is not None:
                        yield field, max(_depth(part) - (stored and isinstance(part, ast.Subscript)), 0)


def _depth(node: ast.AST) -> int:
    """How many elements down ``node`` is, as in 1 for ``self.rows[0]``; a slice is a copy, so it is not one."""
    depth = 0
    while isinstance(node, (ast.Subscript, ast.Attribute)):
        depth += isinstance(node, ast.Subscript) and not _is_slice(node)
        node = node.value
    return depth


def _is_fresh(value: ast.expr) -> bool:
    """Whether ``x = value`` makes a value no one else holds."""
    if isinstance(
        value,
        (
            ast.List,
            ast.Set,
            ast.Dict,
            ast.Tuple,
            ast.ListComp,
            ast.SetComp,
            ast.DictComp,
            ast.Constant,
            ast.BinOp,
            ast.UnaryOp,
            ast.Compare,
        ),
    ):
        return True
    if isinstance(value, ast.Subscript) and isinstance(value.slice, ast.Slice):
        return True
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in FRESH_CALLS:
        return True
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and value.func.attr == "copy":
        return True
    return False


def writes_state(stmts: list[ast.stmt], receiver: str | None) -> bool:
    """Whether ``stmts`` may change the state ``receiver``: by writing a field, or by calling a method of it."""
    assert receiver is not None  # a body that writes is a method's, which takes self
    if next(fields_written(stmts, receiver), None) is not None:
        return True
    return any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name)
        and n.func.value.id == receiver
        for stmt in stmts
        for n in ast.walk(stmt)
    )


def fields_written(stmts: list[ast.stmt], receiver: str) -> Iterator[str]:
    """Each field of ``receiver`` that ``stmts`` assign, delete from or change in place, as ``self.x[k].append(v)`` does."""
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, (ast.Assign, ast.Delete)):
                targets = node.targets
            elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
                targets = [node.target]
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in MUTATORS:
                targets = [node.func.value]
            else:
                continue
            for t in targets:
                for part in ast.walk(t) if isinstance(t, (ast.Tuple, ast.List)) else (t,):
                    field = _field(part, receiver)
                    if field is not None:
                        yield field


def _field(node: ast.AST, receiver: str) -> str | None:
    """``x`` for ``receiver.x``, ``receiver.x[k]`` or ``receiver.x.y``; else None."""
    while isinstance(node, (ast.Subscript, ast.Attribute)):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == receiver:
            return node.attr
        node = node.value
    return None
