"""Building a specification: its class and bases merged along the MRO, and checked."""

from __future__ import annotations

import ast
from types import MappingProxyType
from typing import TYPE_CHECKING

from . import ir
from ._load import Def, Lib, Module, Std, Unresolved
from ._report import Unsupported
from ._shared import Members, RawClass, RawMethod, arg_names, bind, check_predicate, check_wheres, params_of, predicate_expr
from ._subset import Scope, drop_docstring, is_ellipsis_body
from ._vocab import CLAUSES, Level

if TYPE_CHECKING:
    from ._scan import Scanner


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
                        mod,
                        f"the Pure operator {name}",
                        Level.CONSTANT,
                        self.members,
                        receiver,
                        {p.name: Level.CONSTANT for p in params},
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
            scope = Scope(
                mod, f"the method {name}", Level.CONSTANT, self.members, receiver, {p.name: Level.CONSTANT for p in params}
            )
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
                if kind in CLAUSES:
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
                            Level.ACTION,
                            self.members,
                            receiver_name,
                            {n: Level.CONSTANT for n in predicate.params[1:]},
                        )
                        check_predicate(s, scope, predicate)
                        primed |= self.primed(predicate, receiver_name)
                    continue
                pred = s.types.predicate(rmod, call, kind)
                if pred is None:
                    continue
                allowed = names | ({"result"} if kind == "Ensures" else set())
                if bind(s, pred, receiver=True, allowed=allowed, label=f"the {kind} of {name}"):
                    limit = Level.STATE if kind == "Requires" else Level.ACTION
                    bound = {n: Level.ACTION if n == "result" else Level.CONSTANT for n in pred.params[1:]}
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
            scope = Scope(
                bmod, f"the body of {name}", Level.CONSTANT, self.members, receiver, {p.name: Level.CONSTANT for p in params}
            )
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
            body = drop_docstring(m.node.body)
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
                scope = Scope(mod, f"the refinement mapping of {kw.arg}", Level.STATE, self.members, receiver)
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
                CLAUSES[clause.kind],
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
