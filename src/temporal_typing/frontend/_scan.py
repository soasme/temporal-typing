"""Finding the specifications, contracts and models of a module, each read once."""

from __future__ import annotations

import ast

from . import ir
from ._load import Builtin, Def, Lib, Loader, Module, Report, Std, Unresolved
from ._model import ModelBuild
from ._shared import RawClass, RawMethod, arg_names, bind, check_predicate, check_wheres, params_of
from ._spec import SpecBuild
from ._subset import CONSTANT, Checker, Scope
from ._values import CLAUSE_NAMES, Annotation, Types, Values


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
        self.checker.checked_functions.add(id(fn))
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
