"""Finding the specifications, contracts and models of a module, and checking them."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from types import MappingProxyType

from . import ir
from ._load import Builtin, Def, Lib, Loader, Module, Report, Std, Unresolved
from ._subset import ACTION, CONSTANT, STATE, TEMPORAL, Checker, Scope, _drop_docstring, is_ellipsis_body
from ._values import CLAUSE_NAMES, Annotation, Types, Unsupported, Values

CLAUSE_LIMITS = {
    "Assume": CONSTANT,
    "Init": STATE,
    "Invariant": STATE,
    "ActionInvariant": ACTION,
    "Property": TEMPORAL,
    "Fairness": TEMPORAL,
}
MODEL_FIELDS = frozenset(
    {"constants", "domains", "actions", "invariants", "properties", "state_constraint", "action_constraint", "check_deadlock"}
)


# ---------------------------------------------------------------------------
# A class's own declarations, before merging
# ---------------------------------------------------------------------------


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


class Scanner:
    def __init__(self, loader: Loader, report: Report) -> None:
        self.loader = loader
        self.report = report
        self.values = Values(loader)
        self.types = Types(loader, report, self.values)
        self.checker = Checker(loader, report)
        self.raw: dict[int, RawClass | None] = {}
        self.specs: dict[int, ir.Spec | None] = {}
        self.building: set[int] = set()
        self.mros: dict[int, list[Def]] = {}
        self.contracts: dict[int, ir.Contract | None] = {}
        self.models: list[ir.Model] = []
        self.model_nodes: set[int] = set()

    def error(self, module: Module, node: ast.AST, code: str, message: str, severity: ir.Severity = "error") -> None:
        self.report.add(module.at(node), code, message, severity)

    # -- a module ---------------------------------------------------------

    def scan(self, module: Module) -> None:
        for binding in list(module.bindings.values()):
            if not isinstance(binding, Def) or binding.module is not module:
                continue
            if isinstance(binding.node, ast.ClassDef):
                raw = self.raw_class(binding)
                if raw is not None and raw.declares:
                    self.spec(binding)
            elif isinstance(binding.node, ast.FunctionDef):
                self.contract(binding)
        for binding in list(module.bindings.values()):
            if isinstance(binding, Def) and binding.module is module and isinstance(binding.node, ast.Call):
                if self.model_call(module, binding.node) is not None:
                    self.model(binding)

    def _old_style(self, module: Module, stmt: ast.AnnAssign) -> bool:
        """Whether ``stmt`` is a class clause written as an annotated attribute, as 0.2.0 had it; reports it."""
        for node in ast.walk(stmt.annotation):
            if isinstance(node, ast.Call):
                b = self.loader.resolve(module, node.func)
                if isinstance(b, Lib) and b.name in CLAUSE_NAMES:
                    name = stmt.target.id if isinstance(stmt.target, ast.Name) else "name"
                    self.error(
                        module, stmt, "misplaced-clause", f"a class clause goes in the class's @spec({name}={b.name}(...))"
                    )
                    return True
        return False

    # -- classes ----------------------------------------------------------

    def raw_class(self, d: Def) -> RawClass | None:
        with self.report.unit(f"class:{d.qualname}", d.module.at(d.node)):
            return self._raw_class(d)
        return self.raw.get(id(d.node)) or RawClass(d)  # what was read before reading it failed

    def _raw_class(self, d: Def) -> RawClass | None:
        key = id(d.node)
        if key in self.raw:
            return self.raw[key]
        node = d.node
        assert isinstance(node, ast.ClassDef)
        module = d.module
        raw = RawClass(d)
        self.raw[key] = raw
        spec_seen = False
        for dec in reversed(node.decorator_list):  # the order Python applies them
            call = dec if isinstance(dec, ast.Call) else None
            b = self.loader.resolve(module, call.func if call else dec)
            if isinstance(b, Lib) and b.name == "spec":
                raw.declares = True
                if call is None:
                    self.error(module, dec, "bad-clause", "@spec takes the clauses: @spec(name=Clause(...))")
                    continue
                if spec_seen:
                    self.error(module, dec, "duplicate-clause", f"@spec is applied to {node.name} twice")
                spec_seen = True
                if call.args:
                    self.error(module, call, "bad-clause", "@spec names each clause: @spec(name=Clause(...))")
                for kw in call.keywords:
                    if kw.arg is None:
                        self.error(module, kw.value, "unsupported", "@spec(**clauses) is not supported; name each clause")
                        continue
                    clause = kw.value
                    cb = self.loader.resolve(module, clause.func) if isinstance(clause, ast.Call) else None
                    if not (isinstance(clause, ast.Call) and isinstance(cb, Lib) and cb.name in CLAUSE_NAMES):
                        label = cb.name if isinstance(cb, Lib) else ast.unparse(clause)
                        self.error(
                            module,
                            clause,
                            "misplaced-clause" if isinstance(cb, Lib) else "bad-clause",
                            f"@spec takes Assume, Init, Invariant, ActionInvariant, Property or Fairness, not {label}",
                        )
                        continue
                    raw.clauses[kw.arg] = (cb.name, clause)
        for base in node.bases:
            head = base.value if isinstance(base, ast.Subscript) else base
            b = self.loader.resolve(module, head)
            if isinstance(b, Std) and b.module == "typing" and b.name == "Protocol":
                raw.is_protocol = True
            elif isinstance(b, Def) and isinstance(b.node, ast.ClassDef):
                raw.bases.append(b)
            elif isinstance(b, Unresolved):
                raw.unread.append((base, b.qualname))
        for stmt in node.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if not self.mentions_library(module, stmt.annotation):
                    continue
                if self._old_style(module, stmt):
                    continue
                a = self.types.annotation(module, stmt.annotation)
                roles = [r for r in a.roles if r != "pure"]
                if "pure" in a.roles:
                    self.error(module, stmt, "role-conflict", "Pure marks a return type, not a field")
                if a.meta:
                    continue  # an old-style clause; _old_style reports it
                if roles:
                    raw.declares = True
                    if a.classvar:
                        self.error(module, stmt, "role-conflict", f"a ClassVar cannot be {roles[0].capitalize()}")
                    elif len(set(roles)) > 1:
                        self.error(
                            module,
                            stmt,
                            "role-conflict",
                            f"{stmt.target.id} is both {roles[0].capitalize()} and {roles[1].capitalize()}",
                        )
                    raw.fields[stmt.target.id] = (stmt, a)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if isinstance(stmt, ast.AsyncFunctionDef):
                    continue
                refines = self._refines_target(module, stmt) is not None
                ours = stmt.returns is not None and not refines and self.mentions_library(module, stmt.returns)
                a = self.types.annotation(module, stmt.returns) if ours and stmt.returns is not None else Annotation(None)
                is_property = any(isinstance(dec, ast.Name) and dec.id == "property" for dec in stmt.decorator_list)
                decorated = any(
                    isinstance(self.loader.resolve(module, dec), Builtin)
                    and self.loader.resolve(module, dec) in (Builtin("staticmethod"), Builtin("classmethod"))
                    for dec in stmt.decorator_list
                )
                raw.methods[stmt.name] = RawMethod(stmt.name, stmt, a, is_property, decorated)
                if a.meta or "pure" in a.roles or refines:
                    raw.declares = True
        return raw

    def mentions_library(self, module: Module, node: ast.expr) -> bool:
        """Whether an annotation names anything of temporal_typing, directly or through module-level aliases."""
        seen: set[int] = set()
        stack: list[tuple[Module, ast.expr]] = [(module, node)]
        while stack:
            where, expr = stack.pop()
            if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
                try:
                    expr = ast.parse(expr.value, mode="eval").body
                except SyntaxError:
                    continue
            for n in ast.walk(expr):
                if isinstance(n, (ast.Name, ast.Attribute)):
                    b = self.loader.resolve(where, n)
                    if isinstance(b, Lib):
                        return True
                    if isinstance(b, Def) and isinstance(b.node, ast.expr) and id(b.node) not in seen:
                        seen.add(id(b.node))  # each alias once: aliases may name each other, and many times
                        stack.append((b.module, b.node))
        return False

    def _refines_target(self, module: Module, fn: ast.FunctionDef) -> ast.expr | None:
        r = fn.returns
        if isinstance(r, ast.Constant) and isinstance(r.value, str):
            try:
                r = ast.parse(r.value, mode="eval").body
                ast.copy_location(r, fn.returns)  # type: ignore[arg-type]
                for child in ast.walk(r):
                    ast.copy_location(child, fn.returns)  # type: ignore[arg-type]
            except SyntaxError:
                return None
        if isinstance(r, ast.Subscript):
            b = self.loader.resolve(module, r.value)
            if isinstance(b, Lib) and b.name == "Refines":
                return r.slice
        return None

    def mro(self, d: Def) -> list[Def]:
        """The class's local MRO by C3 linearisation; classes the front-end cannot read are left out."""
        key = id(d.node)
        if key in self.mros:
            return self.mros[key]
        if key in self.building:
            self.error(d.module, d.node, "unsupported", f"{d.name} inherits from itself")
            return [d]
        self.building.add(key)
        try:
            raw = self.raw_class(d)
            assert raw is not None
            seqs = [self.mro(b) for b in raw.bases] + [list(raw.bases)]
            out = [d]
            while any(seqs):
                for seq in seqs:
                    if not seq:
                        continue
                    head = seq[0]
                    if not any(head.node is s.node for other in seqs for s in other[1:]):
                        break
                else:
                    self.error(d.module, d.node, "unsupported", f"{d.name}'s bases have no consistent order")
                    return out
                out.append(head)
                seqs = [[s for s in seq if s.node is not head.node] for seq in seqs]
            self.mros[key] = out
            return out
        finally:
            self.building.discard(key)

    def spec(self, d: Def) -> ir.Spec | None:
        with self.report.unit(f"class:{d.qualname}", d.module.at(d.node)):
            return self._spec(d)
        return None

    def _spec(self, d: Def) -> ir.Spec | None:
        key = id(d.node)
        if key in self.specs:
            return self.specs[key]
        self.specs[key] = None  # a refinement cycle reaches it again: no spec yet
        built = SpecBuild(self, d).build()
        self.specs[key] = built
        return built

    # -- contracts --------------------------------------------------------

    def contract(self, d: Def) -> ir.Contract | None:
        with self.report.unit(f"def:{d.qualname}", d.module.at(d.node)):
            return self._contract(d)
        return None

    def _contract(self, d: Def) -> ir.Contract | None:
        key = id(d.node)
        if key in self.contracts:
            return self.contracts[key]
        self.contracts[key] = None
        fn = d.node
        assert isinstance(fn, ast.FunctionDef)
        module = d.module
        if fn.returns is None:
            return None
        a = self.types.annotation(module, fn.returns)
        clauses = [(name, call) for name, call in a.meta]
        if not any(name in ("Requires", "Ensures") for name, _ in clauses):
            for name, call in clauses:
                where = "in the class's @spec" if name in CLAUSE_NAMES else "on an action method"
                self.error(module, call, "misplaced-clause", f"{name} goes {where}, not on a function")
            return None
        for name, call in clauses:
            if name not in ("Requires", "Ensures"):
                self.error(module, call, "misplaced-clause", f"a function takes Requires and Ensures, not {name}")
        params = params_of(self, module, fn, skip_receiver=False)
        names = set(arg_names(fn))
        requires: list[ir.Predicate] = []
        ensures: list[ir.Predicate] = []
        for name, call in clauses:
            if name not in ("Requires", "Ensures"):
                continue
            pred = self.types.predicate(module, call, name)
            if pred is None:
                continue
            allowed = names | ({"result"} if name == "Ensures" else set())
            if bind(self, pred, receiver=False, allowed=allowed, label=f"the {name} of {fn.name}"):
                scope = Scope(
                    self.loader.by_name.get(pred.module, module),
                    f"the {name} of {fn.name}",
                    CONSTANT,
                    names={n: CONSTANT for n in pred.params},
                )
                check_predicate(self, scope, pred)
            (requires if name == "Requires" else ensures).append(pred)
        for p in params:
            check_wheres(self, p.type, f"{fn.name}'s parameter {p.name}")
        returns = a.type or ir.TypeRef("none")
        check_wheres(self, returns, f"{fn.name}'s result")
        scope = Scope(module, f"the function {fn.name}", CONSTANT, names={p.name: CONSTANT for p in params}, in_body=True)
        self.checker.checked_functions[id(fn)] = True
        self.checker.body(scope, fn.body, writes_allowed=False)
        contract = ir.Contract(
            fn.name,
            d.qualname,
            module.display,
            module.name,
            tuple(params),
            returns,
            tuple(requires),
            tuple(ensures),
            fn,
            module.at(fn),
        )
        self.contracts[key] = contract
        return contract

    # -- models -----------------------------------------------------------

    def model_call(self, module: Module, node: ast.Call, depth: int = 0) -> tuple[ast.Call, list[ast.keyword]] | None:
        """The ``Model(...)`` call ``node`` is, through ``replace(model, ...)``, and its keywords."""
        b = self.loader.resolve(module, node.func)
        if isinstance(b, Lib) and b.name == "Model":
            return node, list(node.keywords)
        if isinstance(b, Std) and b.module == "dataclasses" and b.name == "replace" and node.args and depth < 32:
            base = self.loader.resolve(module, node.args[0])
            if isinstance(base, Def) and isinstance(base.node, ast.Call):
                inner = self.model_call(base.module, base.node, depth + 1)
                if inner is not None:
                    merged = {k.arg: k for k in inner[1]}
                    merged.update({k.arg: k for k in node.keywords})
                    return inner[0], list(merged.values())
        return None

    def model(self, d: Def) -> None:
        if id(d.node) in self.model_nodes:
            return
        self.model_nodes.add(id(d.node))
        assert isinstance(d.node, ast.Call)
        found = self.model_call(d.module, d.node)
        assert found is not None
        build = ModelBuild(self, d, *found)
        built = None
        with self.report.unit(f"model:{d.qualname}", d.module.at(d.node)):
            built = build.build()
            if built is None and not self.report.errors_in(f"model:{d.qualname}"):
                build.error(d.node, "bad-model", "the specification of this model cannot be read")
        # A model is never left out: one that cannot be read is there to be refused.
        self.models.append(built or build.model(None, {}, {}, (), (), (), None, None, True, (), ()))


# ---------------------------------------------------------------------------
# Shared checks
# ---------------------------------------------------------------------------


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
    body = _drop_docstring(p.node.body)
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
        scope = Scope(module, f"the Where on {label}", CONSTANT, names={w.params[0]: CONSTANT})
        check_predicate(scanner, scope, w)
    for arg in t.args:
        check_wheres(scanner, arg, label)


# ---------------------------------------------------------------------------
# Specifications
# ---------------------------------------------------------------------------


class SpecBuild:
    def __init__(self, scanner: Scanner, d: Def) -> None:
        self.s = scanner
        self.d = d
        self.module = d.module
        self.members = Members()
        self.constants: dict[str, ir.Field] = {}
        self.variables: dict[str, ir.Field] = {}
        self.clauses: dict[str, tuple[ir.Clause, Module]] = {}
        self.methods: dict[str, tuple[RawMethod, Module]] = {}
        self.primed_of: dict[str, set[str]] = {}

    def build(self) -> ir.Spec | None:
        s, d = self.s, self.d
        assert isinstance(d.node, ast.ClassDef)
        order = list(reversed(s.mro(d)))
        is_protocol = False
        for cls in order:
            raw = s.raw_class(cls)
            assert raw is not None
            is_protocol = raw.is_protocol
            for base, qualname in raw.unread:
                s.error(
                    cls.module, base, "unresolved-import", f"the base {qualname} is imported from a module no search root holds"
                )
            self.merge(raw)
        self.check_names()
        actions, operators = self.check_methods()
        refinements = self.check_refinements()
        self.check_clauses()
        self.check_init()
        return ir.Spec(
            name=d.name,
            qualname=d.qualname,
            path=self.module.display,
            module=self.module.name,
            is_protocol=is_protocol,
            constants=MappingProxyType(self.constants),
            variables=MappingProxyType(self.variables),
            clauses=MappingProxyType({k: c for k, (c, _) in self.clauses.items()}),
            actions=MappingProxyType(actions),
            operators=MappingProxyType(operators),
            refinements=MappingProxyType(refinements),
            location=self.module.at(d.node),
        )

    # -- merging along the MRO --------------------------------------------

    def merge(self, raw: RawClass) -> None:
        s, module = self.s, raw.d.module
        for name, (kind, call) in raw.clauses.items():
            if name in self.clauses:
                s.error(module, call, "duplicate-clause", f"the clause {name!r} has the name of one {raw.d.name} inherits")
                continue
            p = s.types.predicate(module, call, kind)
            if p is not None:
                self.clauses[name] = (ir.Clause(kind, name, p), module)  # type: ignore[arg-type]
        for name, (stmt, a) in raw.fields.items():
            if a.type is None:
                continue
            role = next(r for r in a.roles if r != "pure")
            previous = self.members.kind(name)
            if previous is not None and previous != role:
                s.error(module, stmt, "role-conflict", f"{name} is {previous} in a base and {role} here")
                continue
            if a.type.kind == "class":
                s.error(
                    module,
                    stmt.annotation,
                    "unsupported",
                    f"a {a.type} has no meaning a checker can give it; use values, tuples, sets and dicts",
                )
            has_default, default = self.default(module, stmt)
            f = ir.Field(name, role, a.type, module.at(stmt), has_default, default)  # type: ignore[arg-type]
            (self.constants if role == "constant" else self.variables)[name] = f
            self.members.kinds[name] = role
        for name, m in raw.methods.items():
            if name.startswith("__") and name.endswith("__"):
                continue
            self.methods[name] = (m, module)

    def default(self, module: Module, stmt: ast.AnnAssign) -> tuple[bool, ir.Value]:
        value = stmt.value
        if value is None:
            return False, None
        if isinstance(value, ast.Call):
            b = self.s.loader.resolve(module, value.func)
            if isinstance(b, Std) and b.module == "dataclasses" and b.name == "field":
                kw = {k.arg: k.value for k in value.keywords}
                if "default" in kw:
                    value = kw["default"]
                elif "default_factory" in kw:
                    factory = kw["default_factory"]
                    value = (
                        factory.body if isinstance(factory, ast.Lambda) and not factory.args.args else ast.Call(factory, [], [])
                    )
                    ast.copy_location(value, factory)
                else:
                    return False, None
        try:
            return True, self.s.values.evaluate(module, value)
        except Unsupported as e:
            self.s.error(module, e.node, e.code, f"a default here is a value a model can hold: {e}")
            return True, None

    def check_names(self) -> None:
        for name, (clause, _) in self.clauses.items():
            if name in self.members.kinds or name in self.methods:
                self.s.report.add(clause.predicate.location, "duplicate-clause", f"the clause {name!r} has the name of a member")

    # -- methods ----------------------------------------------------------

    def check_methods(self) -> tuple[dict[str, ir.Action], dict[str, ir.Operator]]:
        s = self.s
        kinds: dict[str, str] = {}
        # An override keeps the clauses of what it overrides: merge each method's metadata along the MRO.
        merged: dict[str, list[tuple[RawMethod, Module]]] = {}
        for cls in reversed(s.mro(self.d)):
            raw = s.raw_class(cls)
            assert raw is not None
            for name, m in raw.methods.items():
                if not (name.startswith("__") and name.endswith("__")):
                    merged.setdefault(name, []).append((m, cls.module))
        for name, chain in merged.items():
            metas = [(n, call, mod) for m, mod in chain for n, call in m.annotation.meta]
            pure = any("pure" in m.annotation.roles for m, _ in chain)
            refines = any(s._refines_target(mod, m.node) is not None for m, mod in chain)
            is_action = any(n == "Action" for n, _, _ in metas)
            m, mod = chain[-1]
            if m.decorated and (metas or pure):
                s.error(mod, m.node, "unsupported", "a staticmethod or classmethod cannot be an action or operator")
                continue
            if refines:
                kinds[name] = "refinement"
            elif is_action:
                kinds[name] = "action"
                if pure:
                    s.error(mod, m.node, "role-conflict", f"{name} is both an action and Pure")
            elif m.is_property or pure:
                kinds[name] = "property" if m.is_property else "operator"
                for n, call, cmod in metas:
                    s.error(cmod, call, "misplaced-clause", f"{n} belongs to an action; {name} is Pure")
            else:
                kinds[name] = "method"
                for n, call, cmod in metas:
                    s.error(cmod, call, "misplaced-clause", f"{n} without Action: mark {name} as an action with Action(...)")
            fn = m.node
            a = fn.args
            total = len(a.posonlyargs) + len(a.args) - 1
            self.members.arities[name] = (total - len(a.defaults), total + len(a.kwonlyargs))
        for name, kind in kinds.items():
            if kind != "refinement":
                self.members.kinds[name] = kind

        actions: dict[str, ir.Action] = {}
        operators: dict[str, ir.Operator] = {}
        facts_of: dict[str, tuple[set[str], set[str]]] = {}
        for name, chain in merged.items():
            role = kinds.get(name)
            m, mod = chain[-1]
            if role == "action":
                built = self.action(name, chain, facts_of)
                if built is not None:
                    actions[name] = built
            elif role in ("operator", "property"):
                params = params_of(s, mod, m.node, skip_receiver=True)
                receiver = m.node.args.args[0].arg if m.node.args.args else "self"
                if not is_ellipsis_body(m.node.body):
                    scope = Scope(
                        mod, f"the Pure operator {name}", CONSTANT, self.members, receiver, {p.name: CONSTANT for p in params}
                    )
                    facts = s.checker.body(scope, m.node.body, writes_allowed=False)
                    facts_of[name] = (facts.writes, facts.calls)
                returns = m.annotation.type
                if returns is not None:
                    check_wheres(s, returns, f"{name}'s result")
                operators[name] = ir.Operator(name, tuple(params), returns, m.node, m.is_property, True, mod.at(m.node), mod.name)
        # Helpers an action or operator calls are checked as bodies too.
        pending = {c for _, calls in facts_of.values() for c in calls if kinds.get(c) == "method"}
        while pending:
            name = pending.pop()
            if name in facts_of:
                continue
            m, mod = merged[name][-1]
            params = params_of(s, mod, m.node, skip_receiver=True)
            receiver = m.node.args.args[0].arg if m.node.args.args else "self"
            scope = Scope(mod, f"the method {name}", CONSTANT, self.members, receiver, {p.name: CONSTANT for p in params})
            facts = s.checker.body(scope, m.node.body, writes_allowed=True)
            facts_of[name] = (facts.writes, facts.calls)
            operators[name] = ir.Operator(
                name, tuple(params), m.annotation.type, m.node, m.is_property, False, mod.at(m.node), mod.name
            )
            pending |= {c for c in facts.calls if kinds.get(c) == "method" and c not in facts_of}
        self.check_calls(kinds, facts_of)
        writes = self.transitive_writes(facts_of)
        for name, op in list(operators.items()):
            if op.is_pure and writes.get(name):
                m, mod = merged[name][-1]
                s.error(
                    mod,
                    m.node,
                    "bad-write",
                    f"the Pure operator {name} writes {', '.join(sorted(writes[name]))}, through what it calls",
                )
        for name, action in list(actions.items()):
            primed = self.primed_of[name]
            frame: tuple[str, ...]
            if action.modifies is not None:
                frame = action.modifies
            elif action.body is not None:
                written = writes.get(name, set())
                frame = tuple(v for v, f in self.variables.items() if v in written or (f.role == "ghost" and v in primed))
            else:
                frame = tuple(v for v in self.variables if v in primed)
            actions[name] = ir.Action(**{**action.__dict__, "frame": frame})
        self.unannotated(kinds, merged)
        return actions, operators

    def action(
        self, name: str, chain: list[tuple[RawMethod, Module]], facts_of: dict[str, tuple[set[str], set[str]]]
    ) -> ir.Action | None:
        s = self.s
        m, mod = chain[-1]
        fn = m.node
        params = params_of(s, mod, fn, skip_receiver=True)
        names = set(arg_names(fn)[1:])
        for base, _ in chain[:-1]:
            base_names = [p.arg for p in [*base.node.args.posonlyargs, *base.node.args.args][1:]]
            if base_names != [p.arg for p in [*fn.args.posonlyargs, *fn.args.args][1:]]:
                s.error(
                    mod, fn, "bad-binding", f"{name} overrides {name} of a base with other parameters ({', '.join(base_names)})"
                )
        receiver = fn.args.args[0].arg if fn.args.args else None
        if receiver is None:
            s.error(mod, fn, "unsupported", f"the action {name} takes self")
            return None
        requires: list[ir.Predicate] = []
        ensures: list[ir.Predicate] = []
        predicate: ir.Predicate | None = None
        modifies: tuple[str, ...] | None = None
        has_action = False
        primed: set[str] = set()
        returns = m.annotation.type or ir.TypeRef("none")
        for raw, rmod in chain:
            if raw.annotation.type is not None and raw is m:
                returns = raw.annotation.type
            for kind, call in raw.annotation.meta:
                if kind in CLAUSE_NAMES:
                    s.error(rmod, call, "misplaced-clause", f"{kind} is a class clause; it goes in @spec")
                    continue
                if kind == "Modifies":
                    if modifies is not None:
                        s.error(rmod, call, "duplicate-clause", f"{name} has Modifies twice")
                        continue
                    modifies = self.modifies(rmod, call)
                    continue
                if kind == "Action":
                    if has_action:
                        s.error(rmod, call, "duplicate-clause", f"{name} has more than one Action")
                        continue
                    has_action = True
                    if not call.args and all(k.arg == "description" for k in call.keywords):
                        continue
                    predicate = s.types.predicate(rmod, call, "Action")
                    if predicate is not None and bind(s, predicate, receiver=True, allowed=names, label=f"the Action of {name}"):
                        receiver_name = predicate.params[0]
                        scope = Scope(
                            rmod,
                            f"the Action of {name}",
                            ACTION,
                            self.members,
                            receiver_name,
                            {n: CONSTANT for n in predicate.params[1:]},
                        )
                        check_predicate(s, scope, predicate)
                        primed |= self.primed(predicate, receiver_name)
                    continue
                pred = s.types.predicate(rmod, call, kind)
                if pred is None:
                    continue
                allowed = names | ({"result"} if kind == "Ensures" else set())
                if bind(s, pred, receiver=True, allowed=allowed, label=f"the {kind} of {name}"):
                    limit = STATE if kind == "Requires" else ACTION
                    bound = {n: ACTION if n == "result" else CONSTANT for n in pred.params[1:]}
                    scope = Scope(rmod, f"the {kind} of {name}", limit, self.members, pred.params[0], bound)
                    check_predicate(s, scope, pred)
                (requires if kind == "Requires" else ensures).append(pred)
        for p in params:
            check_wheres(s, p.type, f"{name}'s parameter {p.name}")
        check_wheres(s, returns, f"{name}'s result")
        body: tuple[ast.stmt, ...] | None = None
        body_owner = next(((raw, rmod) for raw, rmod in reversed(chain) if not is_ellipsis_body(raw.node.body)), None)
        if body_owner is not None:
            braw, bmod = body_owner
            scope = Scope(bmod, f"the body of {name}", CONSTANT, self.members, receiver, {p.name: CONSTANT for p in params})
            facts = s.checker.body(scope, braw.node.body, writes_allowed=True)
            facts_of[name] = (facts.writes, facts.calls)
            body = tuple(braw.node.body)
        elif predicate is None:
            s.error(
                mod, fn, "no-transition", f"{name} has Action() and no body: say its transition in Action(...) or write the body"
            )
        self.primed_of[name] = primed
        return ir.Action(
            name=name,
            params=tuple(params),
            returns=returns,
            requires=tuple(requires),
            predicate=predicate,
            ensures=tuple(ensures),
            modifies=modifies,
            body=body,
            frame=(),
            node=fn,
            location=mod.at(fn),
            module=mod.name,
        )

    def modifies(self, module: Module, call: ast.Call) -> tuple[str, ...]:
        names: list[str] = []
        for a in call.args:
            if not (isinstance(a, ast.Constant) and isinstance(a.value, str)):
                self.s.error(module, a, "bad-clause", "Modifies takes variable names as string literals")
                continue
            kind = self.members.kind(a.value)
            if kind is None:
                self.s.error(module, a, "unknown-name", f"Modifies names {a.value!r}, which is not a variable")
            elif kind not in ("state", "ghost"):
                self.s.error(module, a, "bad-write", f"Modifies names {a.value}, which is a {kind}, not a variable")
            elif a.value in names:
                self.s.error(module, a, "duplicate-clause", f"Modifies names {a.value} twice")
            else:
                names.append(a.value)
        if call.keywords:
            self.s.error(module, call, "bad-clause", "Modifies takes variable names only")
        return tuple(names)

    def primed(self, p: ir.Predicate, receiver: str) -> set[str]:
        out: set[str] = set()
        expr = predicate_expr(self.s, p)
        if expr is None:
            return out
        module = self.s.loader.by_name[p.module]
        for node in ast.walk(expr):
            if isinstance(node, ast.Call):
                b = self.s.loader.resolve(module, node.func)
                if isinstance(b, Lib) and b.name == "prime":
                    for inner in ast.walk(node):
                        if isinstance(inner, ast.Attribute) and isinstance(inner.value, ast.Name) and inner.value.id == receiver:
                            if self.members.kind(inner.attr) in ("state", "ghost"):
                                out.add(inner.attr)
                            elif self.members.kind(inner.attr) in ("property", "operator"):
                                out |= set(self.variables)  # an operator may read any variable
        return out

    def check_calls(self, kinds: dict[str, str], facts_of: dict[str, tuple[set[str], set[str]]]) -> None:
        """Actions and helpers calling each other in a cycle cannot be inlined."""
        graph = {
            n: {c for c in calls if kinds.get(c) in ("action", "method")}
            for n, (_, calls) in facts_of.items()
            if kinds.get(n) in ("action", "method")
        }
        state: dict[str, int] = {}

        def visit(n: str, path: list[str]) -> None:
            state[n] = 1
            for c in sorted(graph.get(n, ())):
                if state.get(c) == 1:
                    cycle = path[path.index(c) :] + [c] if c in path else [n, c]
                    m, mod = self.methods[cycle[0]]
                    self.s.error(
                        mod, m.node, "unsupported", f"recursion through {' -> '.join(cycle)} is not supported in actions"
                    )
                elif c not in state:
                    visit(c, [*path, c])
            state[n] = 2

        for n in sorted(graph):
            if n not in state:
                visit(n, [n])

    def transitive_writes(self, facts_of: dict[str, tuple[set[str], set[str]]]) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}

        def writes(n: str, seen: frozenset[str]) -> set[str]:
            if n in out:
                return out[n]
            if n not in facts_of or n in seen:
                return set()
            w, calls = facts_of[n]
            total = set(w)
            for c in calls:
                total |= writes(c, seen | {n})
            out[n] = total
            return total

        for n in facts_of:
            writes(n, frozenset())
        return out

    def unannotated(self, kinds: dict[str, str], merged: dict[str, list[tuple[RawMethod, Module]]]) -> None:
        for name, chain in merged.items():
            if kinds.get(name) != "method" or name.startswith("_"):
                continue
            m, mod = chain[-1]
            if is_ellipsis_body(m.node.body):
                continue
            receiver = m.node.args.args[0].arg if m.node.args.args else None
            if receiver is None:
                continue
            for node in ast.walk(m.node):
                target = None
                if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                    for t in node.targets if isinstance(node, ast.Assign) else [node.target]:
                        while isinstance(t, ast.Subscript):
                            t = t.value
                        if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == receiver:
                            target = t.attr
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    v = node.func.value
                    if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and v.value.id == receiver:
                        target = (
                            v.attr
                            if node.func.attr
                            in (
                                "append",
                                "extend",
                                "insert",
                                "pop",
                                "remove",
                                "clear",
                                "add",
                                "discard",
                                "update",
                                "setdefault",
                                "popitem",
                            )
                            else None
                        )
                if target is not None and self.members.kind(target) in ("state", "ghost"):
                    self.s.error(
                        mod,
                        m.node,
                        "unannotated-mutator",
                        f"{name} changes {target} but is not an action, so no check covers it; mark it with Action() or make it private",
                        "warning",
                    )
                    break

    # -- refinements ------------------------------------------------------

    def check_refinements(self) -> dict[str, ir.Refinement]:
        s = self.s
        out: dict[str, ir.Refinement] = {}
        for name, (m, mod) in self.methods.items():
            slice_ = s._refines_target(mod, m.node)
            if slice_ is None:
                continue
            head = slice_.value if isinstance(slice_, ast.Subscript) else slice_
            b = s.loader.resolve(mod, head)
            if isinstance(b, Unresolved):
                s.error(
                    mod, slice_, "unresolved-import", f"the refined {b.qualname} is imported from a module no search root holds"
                )
                continue
            if not (isinstance(b, Def) and isinstance(b.node, ast.ClassDef)):
                s.error(mod, slice_, "unknown-name", f"Refines[{ast.unparse(slice_)}] names no specification class")
                continue
            target = s.spec(b)
            if target is None:
                if id(b.node) in s.specs:
                    s.error(mod, slice_, "unsupported", f"{b.name} and {self.d.name} refine each other")
                continue
            body = _drop_docstring(m.node.body)
            call = body[0].value if len(body) == 1 and isinstance(body[0], ast.Return) else None
            cb = s.loader.resolve(mod, call.func) if isinstance(call, ast.Call) else None
            if not (isinstance(call, ast.Call) and isinstance(cb, Lib) and cb.name == "Refines") or call.args:
                s.error(mod, m.node, "unsupported", f"{name}'s body is one statement: return Refines(name=expression, ...)")
                continue
            receiver = m.node.args.args[0].arg if m.node.args.args else "self"
            mapping: dict[str, ast.expr] = {}
            for kw in call.keywords:
                if kw.arg is None:
                    s.error(mod, kw.value, "unsupported", "Refines(**mapping) is not supported; name each variable")
                    continue
                if kw.arg not in target.constants and kw.arg not in target.variables:
                    s.error(mod, kw.value, "unknown-name", f"{target.name} has no constant or variable {kw.arg!r}")
                    continue
                scope = Scope(mod, f"the refinement mapping of {kw.arg}", STATE, self.members, receiver)
                s.checker.expression(scope, kw.value)
                mapping[kw.arg] = kw.value
            for v in target.variables:
                if v not in mapping:
                    s.error(mod, m.node, "missing-mapping", f"{name} does not say what {target.name}'s variable {v} is")
            for c in target.constants:
                if c not in mapping:
                    if c in self.constants:
                        mapping[c] = ast.Attribute(ast.Name(receiver, ast.Load()), c, ast.Load())
                    else:
                        s.error(mod, m.node, "missing-mapping", f"{name} does not say what {target.name}'s constant {c} is")
            out[name] = ir.Refinement(name, target.qualname, MappingProxyType(mapping), mod.at(m.node), mod.name)
        return out

    # -- clauses ----------------------------------------------------------

    def check_clauses(self) -> None:
        s = self.s
        for name, (clause, module) in self.clauses.items():
            p = clause.predicate
            if len(p.params) != 1:
                s.report.add(p.location, "bad-binding", f"the {clause.kind} {name} takes one parameter, the state")
                continue
            scope = Scope(
                module,
                f"the {clause.kind} {name}",
                CLAUSE_LIMITS[clause.kind],
                self.members,
                p.params[0],
                fairness=clause.kind == "Fairness",
            )
            check_predicate(s, scope, p)
        for f in [*self.constants.values(), *self.variables.values()]:
            check_wheres(s, f.type, f.name)

    def check_init(self) -> None:
        mentioned: set[str] = set()
        for clause, _ in self.clauses.values():
            if clause.kind != "Init" or not clause.predicate.params:
                continue
            expr = predicate_expr(self.s, clause.predicate)
            receiver = clause.predicate.params[0]
            for node in ast.walk(expr) if expr is not None else ():
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == receiver:
                    mentioned.add(node.attr)
                    if self.members.kind(node.attr) in ("property", "operator"):
                        mentioned |= set(self.variables)
        for v, f in self.variables.items():
            if not f.has_default and v not in mentioned:
                self.s.report.add(
                    f.location, "no-init", f"{v} has no initial value: give it a default or say it in an Init clause"
                )


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class ModelBuild:
    def __init__(self, scanner: Scanner, d: Def, call: ast.Call, keywords: list[ast.keyword]) -> None:
        self.s = scanner
        self.d = d
        self.module = d.module
        self.call = call
        self.keywords = keywords
        self.used_keys: set[int] = set()

    def error(self, node: ast.AST, code: str, message: str, severity: ir.Severity = "error") -> None:
        self.s.report.add(self.module.at(node), code, message, severity)

    def build(self) -> ir.Model | None:
        s, call = self.s, self.call
        if len(call.args) != 1:
            self.error(call, "bad-model", "Model takes one specification, then keywords")
            return None
        kw: dict[str, ast.expr] = {}
        for k in self.keywords:
            if k.arg is None:
                self.error(k.value, "unsupported", "Model(**fields) is not supported; name each field")
            elif k.arg not in MODEL_FIELDS:
                self.error(k.value, "bad-model", f"Model has no field {k.arg!r}")
            else:
                kw[k.arg] = k.value
        target = call.args[0]
        b = s.loader.resolve(self.module, target)
        spec: ir.Spec | ir.Contract | None = None
        if isinstance(b, Def) and isinstance(b.node, ast.ClassDef):
            spec = s.spec(b)
        elif isinstance(b, Def) and isinstance(b.node, ast.FunctionDef):
            spec = s.contract(b)
            if spec is None:
                self.error(target, "bad-model", f"{b.name} has no Requires or Ensures, so there is nothing to check")
                return None
        elif isinstance(b, Unresolved):
            self.error(target, "unresolved-import", f"{b.qualname} is imported from a module no search root holds")
            return None
        else:
            self.error(
                target,
                "bad-model",
                f"a Model's specification is a class or a function with a contract, not {ast.unparse(target)}",
            )
            return None
        if spec is None:
            return None
        if isinstance(spec, ir.Contract):
            for field_name in (
                "constants",
                "actions",
                "invariants",
                "properties",
                "state_constraint",
                "action_constraint",
                "check_deadlock",
            ):
                if field_name in kw:
                    self.error(kw[field_name], "bad-model", f"a contract's model takes domains only, not {field_name}")
            domains = self.domains(kw.get("domains"), {p.name: p for p in spec.params}, spec)
            return self.model(spec, {}, domains, (), (), (), None, None, True, (), ())
        constants = self.constants(kw.get("constants"), spec)
        actions = self.names(kw.get("actions"), "actions", spec, set(spec.actions)) or tuple(spec.actions)
        all_invariants = [c.name for c in spec.clauses.values() if c.kind in ("Invariant", "ActionInvariant")]
        invariants = self.names(kw.get("invariants"), "invariants", spec, set(all_invariants))
        properties = self.names(kw.get("properties"), "properties", spec, {c.name for c in spec.clauses_of("Property")})
        if (
            kw.get("actions") is not None
            and self.names(kw.get("actions"), "actions", spec, set(spec.actions), report=False) == ()
        ):
            actions = ()
        if invariants is None:
            invariants = tuple(all_invariants)
        if properties is None:
            properties = tuple(c.name for c in spec.clauses_of("Property"))
        if not actions:
            self.error(
                kw.get("actions", call), "no-actions", f"the model of {spec.name} has no action, so no state has a successor"
            )
        params = {f"{a}.{p.name}": p for a in actions if a in spec.actions for p in spec.actions[a].params}
        domains = self.domains(kw.get("domains"), params, spec)
        state_constraint = self.constraint(kw.get("state_constraint"), "state_constraint", STATE, spec)
        action_constraint = self.constraint(kw.get("action_constraint"), "action_constraint", ACTION, spec)
        check_deadlock = True
        if "check_deadlock" in kw:
            v = kw["check_deadlock"]
            if isinstance(v, ast.Constant) and isinstance(v.value, bool):
                check_deadlock = v.value
            else:
                self.error(v, "bad-model", "check_deadlock is True or False")
        symmetric = tuple(n for n, v in constants.items() if isinstance(v, ir.SymmetrySet))
        dropped: tuple[str, ...] = ()
        if symmetric and (properties or spec.refinements):
            dropped, symmetric = symmetric, ()
            why = "a temporal property" if properties else "a refinement"
            self.error(
                kw.get("constants", call),
                "symmetry-dropped",
                f"the Symmetry of {', '.join(dropped)} is not used: the model checks {why}, which symmetry reduction would make unsound",
                "warning",
            )
        return self.model(
            spec,
            constants,
            domains,
            actions,
            invariants,
            properties,
            state_constraint,
            action_constraint,
            check_deadlock,
            symmetric,
            dropped,
        )

    def model(
        self,
        spec: ir.Spec | ir.Contract | None,
        constants: dict[str, ir.Value],
        domains: dict[str, tuple[ir.Value, ...]],
        actions: tuple[str, ...],
        invariants: tuple[str, ...],
        properties: tuple[str, ...],
        sc: ir.Predicate | None,
        ac: ir.Predicate | None,
        deadlock: bool,
        symmetry: tuple[str, ...],
        dropped: tuple[str, ...],
    ) -> ir.Model:
        return ir.Model(
            name=self.d.name,
            qualname=self.d.qualname,
            path=self.module.display,
            spec=spec,
            constants=MappingProxyType(constants),
            domains=MappingProxyType(domains),
            actions=tuple(actions),
            invariants=tuple(invariants),
            properties=tuple(properties),
            state_constraint=sc,
            action_constraint=ac,
            check_deadlock=deadlock,
            symmetry=symmetry,
            dropped_symmetry=dropped,
            location=self.module.at(self.d.node),
            sources=tuple(m.display for m in self.module.closure()),
        )

    def literal(self, node: ast.expr) -> tuple[Module, ast.expr]:
        """The expression a field's name stands for, followed through module-level names."""
        module = self.module
        for _ in range(32):
            if isinstance(node, (ast.Name, ast.Attribute)):
                b = self.s.loader.resolve(module, node)
                if isinstance(b, Def) and isinstance(b.node, ast.expr):
                    module, node = b.module, b.node
                    continue
            break
        return module, node

    def constants(self, node: ast.expr | None, spec: ir.Spec) -> dict[str, ir.Value]:
        out: dict[str, ir.Value] = {}
        if node is not None:
            module, lit = self.literal(node)
            if isinstance(lit, ast.Call) and isinstance(self.s.loader.resolve(module, lit.func), Builtin) and not lit.args:
                keys = [ast.Constant(k.arg) for k in lit.keywords]
                vals = [k.value for k in lit.keywords]
                lit = ast.copy_location(ast.Dict(keys, vals), lit)  # type: ignore[arg-type]
            if not isinstance(lit, ast.Dict):
                self.error(node, "bad-model", "constants is a dict literal of names to values")
                return out
            for k, v in zip(lit.keys, lit.values, strict=True):
                if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
                    self.s.report.add(module.at(k or v), "bad-model", "a constant is named by a string literal")
                    continue
                if k.value not in spec.constants:
                    hint = f"; {k.value} is a variable" if k.value in spec.variables else ""
                    self.s.report.add(module.at(k), "unknown-name", f"{spec.name} has no constant {k.value!r}{hint}")
                    continue
                try:
                    out[k.value] = self.s.values.evaluate(module, v)
                except Unsupported as e:
                    self.s.report.add(module.at(e.node), e.code, str(e))
                    continue
                self.check_value(module, v, out[k.value], spec.constants[k.value].type, f"the constant {k.value}")
        for name, f in spec.constants.items():
            if name not in out:
                if f.has_default:
                    out[name] = f.default
                else:
                    self.error(node or self.call, "unbound-constant", f"the model gives {spec.name}'s constant {name} no value")
        return out

    def names(
        self, node: ast.expr | None, label: str, spec: ir.Spec, valid: set[str], report: bool = True
    ) -> tuple[str, ...] | None:
        if node is None:
            return None
        module, lit = self.literal(node)
        if not isinstance(lit, (ast.List, ast.Tuple)):
            if report:
                self.error(node, "bad-model", f"{label} is a list of names")
            return None
        out = []
        for e in lit.elts:
            if not (isinstance(e, ast.Constant) and isinstance(e.value, str)):
                if report:
                    self.s.report.add(module.at(e), "bad-model", f"{label} holds names as string literals")
                continue
            if e.value not in valid:
                if report:
                    other = spec.clauses.get(e.value)
                    hint = f"; it is a{'n' if other and other.kind[0] in 'AEIOU' else ''} {other.kind}" if other else ""
                    self.s.report.add(
                        module.at(e),
                        "unknown-name",
                        f"{spec.name} has no {label[:-1] if label != 'properties' else 'property'} {e.value!r}{hint}",
                    )
                continue
            if e.value in out:
                if report:
                    self.s.report.add(module.at(e), "duplicate-clause", f"{label} names {e.value} twice")
                continue
            out.append(e.value)
        return tuple(out)

    def constraint(self, node: ast.expr | None, label: str, limit: int, spec: ir.Spec) -> ir.Predicate | None:
        if node is None:
            return None
        p = self.s.types.function(self.module, node, label)
        if p is None:
            return None
        if len(p.params) != 1:
            self.s.report.add(p.location, "bad-binding", f"{label} takes one parameter, the state")
            return p
        members = Members()
        for name in spec.constants:
            members.kinds[name] = "constant"
        for name, f in spec.variables.items():
            members.kinds[name] = f.role
        for name, op in spec.operators.items():
            if op.is_pure:
                members.kinds[name] = "property" if op.is_property else "operator"
                members.arities[name] = (len(op.params), len(op.params))
        scope = Scope(self.s.loader.by_name[p.module], f"the model's {label}", limit, members, p.params[0])
        check_predicate(self.s, scope, p)
        return p

    # -- domains ----------------------------------------------------------

    def domains(
        self, node: ast.expr | None, params: dict[str, ir.Param], spec: ir.Spec | ir.Contract
    ) -> dict[str, tuple[ir.Value, ...]]:
        entries: list[tuple[ir.TypeRef, tuple[ir.Value, ...], ast.expr, Module]] = []
        if node is not None:
            module, lit = self.literal(node)
            if not isinstance(lit, ast.Dict):
                self.error(node, "bad-model", "domains is a dict literal of types to collections")
            else:
                for k, v in zip(lit.keys, lit.values, strict=True):
                    if k is None:
                        self.s.report.add(module.at(v), "unsupported", "domains(**...) is not supported")
                        continue
                    if isinstance(k, ast.Constant) and isinstance(k.value, str):
                        self.s.report.add(module.at(k), "bad-model", f"domains are keyed by types, not by the name {k.value!r}")
                        continue
                    t = self.s.types.type(module, k)
                    if t is None:
                        continue
                    try:
                        value = self.s.values.evaluate(module, v)
                    except Unsupported as e:
                        self.s.report.add(module.at(e.node), e.code, str(e))
                        continue
                    if isinstance(value, ir.FunctionValue) or not isinstance(value, (tuple, frozenset)):
                        self.s.report.add(module.at(v), "bad-domain", f"the domain of {t} is a finite collection, not {value!r}")
                        continue
                    items = tuple(sorted(value, key=repr)) if isinstance(value, frozenset) else tuple(dict.fromkeys(value))
                    if not items:
                        self.s.report.add(
                            module.at(v), "vacuous", f"the domain of {t} is empty, so nothing of type {t} is checked"
                        )
                    for item in items:
                        if not self.fits(item, t):
                            self.s.report.add(
                                module.at(v), "bad-domain", f"the domain of {t} holds {item!r}, which is not of type {t}"
                            )
                            break
                    entries.append((t, items, k, module))
        out: dict[str, tuple[ir.Value, ...]] = {}
        for key, param in params.items():
            found = self.lookup(param.type, entries)
            if found is None:
                self.error(
                    node or self.d.node,
                    "missing-domain",
                    f"the model {self.d.name} gives no domain for {param.type}, the type of {key}",
                )
                continue
            out[key] = found
        inherited = node is not None and not any(k.value is node for k in getattr(self.d.node, "keywords", ()))
        for i, (t, _, k, module) in enumerate(entries):
            if i not in self.used_keys and not inherited:
                self.s.report.add(
                    module.at(k), "unused-domain", f"no parameter the model {self.d.name} checks has the type {t}", "warning"
                )
        return out

    def lookup(
        self, t: ir.TypeRef, entries: list[tuple[ir.TypeRef, tuple[ir.Value, ...], ast.expr, Module]]
    ) -> tuple[ir.Value, ...] | None:
        for alias in t.aliases:
            for i, (key, items, _, _) in enumerate(entries):
                if key.aliases and key.aliases[0] == alias:
                    self.used_keys.add(i)
                    return items
        if t.kind == "union":
            parts = [self.lookup(a, entries) for a in t.args]
            if all(p is not None for p in parts):
                return tuple(dict.fromkeys(v for p in parts for v in p))  # type: ignore[union-attr]
            return None
        if t.kind == "none":
            return (None,)
        if t.kind == "bool" and not t.wheres:
            return (False, True)
        if t.kind in ("literal", "enum"):
            return t.values
        for i, (key, items, _, _) in enumerate(entries):
            if not key.aliases and not key.wheres and key == t.bare():
                self.used_keys.add(i)
                return items
        if t.kind == "bool":
            return (False, True)
        return None

    def fits(self, v: ir.Value, t: ir.TypeRef) -> bool:
        k = t.kind
        if k == "int":
            return isinstance(v, int) and not isinstance(v, bool)
        if k == "bool":
            return isinstance(v, bool)
        if k == "str":
            return isinstance(v, str)
        if k == "none":
            return v is None
        if k == "sort":
            return isinstance(v, ir.ModelValueRef) and v.sort == t.name
        if k in ("literal", "enum"):
            return v in t.values
        if k == "seq":
            return isinstance(v, tuple) and all(self.fits(x, t.args[0]) for x in v) if t.args else isinstance(v, tuple)
        if k == "tuple":
            return isinstance(v, tuple) and len(v) == len(t.args) and all(self.fits(x, a) for x, a in zip(v, t.args, strict=True))
        if k == "set":
            return isinstance(v, frozenset) and (not t.args or all(self.fits(x, t.args[0]) for x in v))
        if k == "dict":
            return isinstance(v, ir.FunctionValue)
        if k == "union":
            return any(self.fits(v, a) for a in t.args)
        return True  # a type variable or class: any value

    def check_value(self, module: Module, node: ast.expr, value: ir.Value, t: ir.TypeRef, label: str) -> None:
        if not self.fits(value, t):
            self.s.report.add(module.at(node), "bad-domain", f"{label} is of type {t}, not {value!r}")
