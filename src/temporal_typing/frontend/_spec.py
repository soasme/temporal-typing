"""Building a specification: its class and bases merged along the MRO, and checked."""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import TYPE_CHECKING

from . import ir
from ._load import Def, Lib, Module, Std, Unresolved
from ._report import Unsupported
from ._subset import BodyFacts, MemberKind, Members, fields_written, writes_state
from ._syntax import arity, drop_docstring, is_ellipsis_body, param_names, positional, receiver
from ._types import Annotation
from ._vocab import CLAUSES, Level

if TYPE_CHECKING:
    from ._scan import Scanner

OPAQUE_ON_METHOD = "Opaque marks a module-level function's return type, not a method's"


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
    clauses: dict[str, tuple[ir.ClauseKind, ast.Call]] = field(default_factory=dict)
    fields: dict[str, tuple[ast.AnnAssign, Annotation]] = field(default_factory=dict)
    methods: dict[str, RawMethod] = field(default_factory=dict)
    bases: list[Def] = field(default_factory=list)
    unread: list[tuple[ast.expr, Unresolved]] = field(default_factory=list)
    """Bases imported from modules no search root holds."""
    is_protocol: bool = False
    declares: bool = False


class SpecBuild:
    def __init__(self, scanner: Scanner, d: Def) -> None:
        self.s = scanner
        self.d = d
        self.module = d.module
        self.members = Members()
        self.constants: dict[str, ir.Field] = {}
        self.variables: dict[str, ir.Field] = {}
        self.clauses: dict[str, ir.Clause] = {}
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
            for base, b in raw.unread:
                s.error(cls.module, base, "unresolved-import", b.message("the base "))
            self.merge(raw)
        self.check_names()
        actions, operators = self.check_methods()
        refinements = self.check_refinements()
        self.check_clauses()
        if not is_protocol:  # an interface: what implements it gives the initial values
            self.check_init()
        return ir.Spec(
            name=d.name,
            qualname=d.qualname,
            module=self.module.name,
            is_protocol=is_protocol,
            constants=MappingProxyType(self.constants),
            variables=MappingProxyType(self.variables),
            clauses=MappingProxyType(self.clauses),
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
                self.clauses[name] = ir.Clause(kind, name, p)
        for name, (stmt, a) in raw.fields.items():
            role = a.field_role
            previous = self.members.kind(name)
            if previous is not None and previous != role:
                s.error(module, stmt, "role-conflict", f"{name} is {previous} in a base and {role} here")
                continue
            if a.type is None:
                self.members.kinds[name] = role  # its type is an error, reported; its uses are not
                continue
            if a.type.kind == "class":
                s.error(
                    module,
                    stmt.annotation,
                    "unsupported",
                    f"a {a.type} has no meaning a checker can give it; use values, tuples, sets and dicts",
                )
            has_default, default = self.default(module, stmt)
            f = ir.Field(name, role, a.type, module.at(stmt), has_default, default)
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
        for name, clause in self.clauses.items():
            if name in self.members.kinds or name in self.methods:
                self.s.report.add(clause.predicate.location, "duplicate-clause", f"the clause {name!r} has the name of a member")

    # -- methods ----------------------------------------------------------

    def check_methods(self) -> tuple[dict[str, ir.Action], dict[str, ir.Operator]]:
        s = self.s
        kinds: dict[str, MemberKind] = {}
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
            refines = any(s.types.refines_target(mod, m.node) is not None for m, mod in chain)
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
                    s.error(
                        cmod,
                        call,
                        "misplaced-clause",
                        OPAQUE_ON_METHOD if n == "Opaque" else f"{n} belongs to an action; {name} is Pure",
                    )
            else:
                kinds[name] = "method"
                for n, call, cmod in metas:
                    message = f"{n} without Action: mark {name} as an action with Action(...)"
                    s.error(cmod, call, "misplaced-clause", OPAQUE_ON_METHOD if n == "Opaque" else message)
            self.members.arities[name] = arity(m.node, method=True)
        for name, kind in kinds.items():
            if kind != "refinement":
                self.members.kinds[name] = kind

        self.members.types = {name: f.type for name, f in {**self.constants, **self.variables}.items()}
        for name, chain in merged.items():
            fn = chain[-1][0].node
            state = receiver(fn)
            if state is not None and not is_ellipsis_body(fn.body):
                self.members.bodies.append((fn.body, state))
                if writes_state(fn.body, state):
                    self.members.writers.add(name)

        actions: dict[str, ir.Action] = {}
        operators: dict[str, ir.Operator] = {}
        facts_of: dict[str, BodyFacts] = {}
        for name, chain in merged.items():
            role = kinds.get(name)
            m, mod = chain[-1]
            if role == "action":
                built = self.action(name, chain, facts_of)
                if built is not None:
                    actions[name] = built
            elif role in ("operator", "property"):
                params = s.types.params(mod, m.node, skip_receiver=True)
                if not is_ellipsis_body(m.node.body):
                    facts_of[name] = self.method_body(mod, m.node, f"the Pure operator {name}", writes=False)
                returns = m.annotation.type
                if returns is not None:
                    s.checker.wheres(returns, f"{name}'s result")
                operators[name] = ir.Operator(name, tuple(params), returns, m.node, m.is_property, True, mod.at(m.node), mod.name)
        # Helpers an action or operator calls are checked as bodies too.
        pending = {c for facts in facts_of.values() for c in facts.calls if kinds.get(c) == "method"}
        while pending:
            name = pending.pop()
            if name in facts_of:
                continue
            m, mod = merged[name][-1]
            params = s.types.params(mod, m.node, skip_receiver=True)
            facts = facts_of[name] = self.method_body(mod, m.node, f"the method {name}", writes=True)
            operators[name] = ir.Operator(
                name, tuple(params), m.annotation.type, m.node, m.is_property, False, mod.at(m.node), mod.name
            )
            pending |= {c for c in facts.calls if kinds.get(c) == "method" and c not in facts_of}
        self.check_calls(kinds, facts_of)
        writes = self.transitive(facts_of, lambda f: f.writes)
        opaque = self.transitive(facts_of, lambda f: set(f.opaque))
        opaque_defs = {q: d for f in facts_of.values() for q, d in f.opaque.items()}
        for name, op in list(operators.items()):
            m, mod = merged[name][-1]
            if op.is_pure and writes.get(name):
                s.error(
                    mod,
                    m.node,
                    "bad-write",
                    f"the Pure operator {name} writes {', '.join(sorted(writes[name]))}, through what it calls",
                )
            if op.is_pure and opaque.get(name):
                called = ", ".join(sorted(q.rpartition(".")[2] for q in opaque[name]))
                s.error(mod, m.node, "unsupported", f"the Pure operator {name} calls the opaque {called}, through what it calls")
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
            contracts = (s.called_contract(opaque_defs[q]) for q in sorted(opaque.get(name, ())))
            actions[name] = replace(action, frame=frame, opaque_calls=tuple(c for c in contracts if c is not None))
        self.unannotated(kinds, merged)
        return actions, operators

    def action(self, name: str, chain: list[tuple[RawMethod, Module]], facts_of: dict[str, BodyFacts]) -> ir.Action | None:
        s = self.s
        m, mod = chain[-1]
        fn = m.node
        params = s.types.params(mod, fn, skip_receiver=True)
        names = set(param_names(fn)[1:])
        for base, _ in chain[:-1]:
            base_names = [p.arg for p in positional(base.node)[1:]]
            if base_names != [p.arg for p in positional(fn)[1:]]:
                s.error(
                    mod, fn, "bad-binding", f"{name} overrides {name} of a base with other parameters ({', '.join(base_names)})"
                )
        if receiver(fn) is None:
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
                if kind == "Opaque":
                    s.error(rmod, call, "misplaced-clause", OPAQUE_ON_METHOD)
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
                    label = f"the Action of {name}"
                    if predicate is not None and s.checker.bind(predicate, state=True, allowed=names, label=label):
                        bound = dict.fromkeys(predicate.params[1:], Level.CONSTANT)
                        s.checker.predicate(predicate, label, Level.ACTION, self.members, state=True, names=bound)
                        primed |= self.primed(predicate, predicate.params[0])
                    continue
                pred = s.types.predicate(rmod, call, kind)
                if pred is None:
                    continue
                allowed = names | ({"result"} if kind == "Ensures" else set())
                label = f"the {kind} of {name}"
                if s.checker.bind(pred, state=True, allowed=allowed, label=label):
                    limit = Level.STATE if kind == "Requires" else Level.ACTION
                    bound = {n: Level.ACTION if n == "result" else Level.CONSTANT for n in pred.params[1:]}
                    s.checker.predicate(pred, label, limit, self.members, state=True, names=bound)
                (requires if kind == "Requires" else ensures).append(pred)
        for p in params:
            s.checker.wheres(p.type, f"{name}'s parameter {p.name}")
        s.checker.wheres(returns, f"{name}'s result")
        body: tuple[ast.stmt, ...] | None = None
        body_owner = next(((raw, rmod) for raw, rmod in reversed(chain) if not is_ellipsis_body(raw.node.body)), None)
        if body_owner is not None:
            braw, bmod = body_owner
            facts_of[name] = self.method_body(bmod, braw.node, f"the body of {name}", writes=True)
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

    def primed(self, p: ir.Predicate, state: str) -> set[str]:
        out: set[str] = set()
        expr = self.s.checker.predicate_expr(p)
        if expr is None:
            return out
        module = self.s.loader.module_at(p.location)
        for node in ast.walk(expr):
            if isinstance(node, ast.Call):
                b = self.s.loader.resolve(module, node.func)
                if isinstance(b, Lib) and b.name == "prime":
                    for inner in ast.walk(node):
                        if isinstance(inner, ast.Attribute) and isinstance(inner.value, ast.Name) and inner.value.id == state:
                            if self.members.kind(inner.attr) in ("state", "ghost"):
                                out.add(inner.attr)
                            elif self.members.kind(inner.attr) in ("property", "operator"):
                                out |= set(self.variables)  # an operator may read any variable
        return out

    def check_calls(self, kinds: dict[str, MemberKind], facts_of: dict[str, BodyFacts]) -> None:
        """Actions and helpers calling each other in a cycle cannot be inlined."""
        graph = {
            n: {c for c in facts.calls if kinds.get(c) in ("action", "method")}
            for n, facts in facts_of.items()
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

    @staticmethod
    def transitive(facts_of: dict[str, BodyFacts], of: Callable[[BodyFacts], set[str]]) -> dict[str, set[str]]:
        """What ``of`` gives of each body and of every method it calls, directly or not."""
        out: dict[str, set[str]] = {}

        def reach(n: str, seen: frozenset[str]) -> set[str]:
            if n in out:
                return out[n]
            if n not in facts_of or n in seen:
                return set()
            total = set(of(facts_of[n]))
            for c in facts_of[n].calls:
                total |= reach(c, seen | {n})
            out[n] = total
            return total

        for n in facts_of:
            reach(n, frozenset())
        return out

    def unannotated(self, kinds: dict[str, MemberKind], merged: dict[str, list[tuple[RawMethod, Module]]]) -> None:
        for name, chain in merged.items():
            if kinds.get(name) != "method" or name.startswith("_"):
                continue
            m, mod = chain[-1]
            if is_ellipsis_body(m.node.body):
                continue
            state = receiver(m.node)
            if state is None:
                continue
            for target in fields_written(m.node.body, state):
                if self.members.kind(target) in ("state", "ghost"):
                    self.s.error(
                        mod,
                        m.node,
                        "unannotated-mutator",
                        f"{name} changes {target} but is not an action, so no check covers it; mark it with Action() or make it private",
                    )
                    break

    def method_body(self, module: Module, fn: ast.FunctionDef, label: str, *, writes: bool) -> BodyFacts:
        """Check a method's body: its first parameter the state, the others bound."""
        state = receiver(fn)
        if state is None:
            self.s.error(module, fn, "unsupported", f"{label} takes self")
            return BodyFacts()
        names = [n for n in param_names(fn) if n != state]
        types = {p.name: p.type for p in self.s.types.params(module, fn, skip_receiver=True)}
        return self.s.checker.body(module, fn.body, label, self.members, state, names, types, writes=writes)

    # -- refinements ------------------------------------------------------

    def check_refinements(self) -> dict[str, ir.Refinement]:
        s = self.s
        out: dict[str, ir.Refinement] = {}
        for name, (m, mod) in self.methods.items():
            slice_ = s.types.refines_target(mod, m.node)
            if slice_ is None:
                continue
            head = slice_.value if isinstance(slice_, ast.Subscript) else slice_
            b = s.loader.resolve(mod, head)
            if isinstance(b, Unresolved):
                s.error(mod, slice_, "unresolved-import", b.message("the refined "))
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
            state = receiver(m.node) or "self"
            mapping: dict[str, ast.expr] = {}
            for kw in call.keywords:
                if kw.arg is None:
                    s.error(mod, kw.value, "unsupported", "Refines(**mapping) is not supported; name each variable")
                    continue
                if kw.arg not in target.constants and kw.arg not in target.variables:
                    s.error(mod, kw.value, "unknown-name", f"{target.name} has no constant or variable {kw.arg!r}")
                    continue
                s.checker.expression(mod, kw.value, f"the refinement mapping of {kw.arg}", Level.STATE, self.members, state)
                mapping[kw.arg] = kw.value
            for v in target.variables:
                if v not in mapping:
                    s.error(mod, m.node, "missing-mapping", f"{name} does not say what {target.name}'s variable {v} is")
            for c in target.constants:
                if c not in mapping:
                    if c in self.constants:
                        mapping[c] = ast.Attribute(ast.Name(state, ast.Load()), c, ast.Load())
                    else:
                        s.error(mod, m.node, "missing-mapping", f"{name} does not say what {target.name}'s constant {c} is")
            out[name] = ir.Refinement(name, target.qualname, MappingProxyType(mapping), mod.at(m.node), mod.name)
        return out

    # -- clauses ----------------------------------------------------------

    def check_clauses(self) -> None:
        s = self.s
        for name, clause in self.clauses.items():
            p = clause.predicate
            if len(p.params) != 1:
                s.report.add(p.location, "bad-binding", f"the {clause.kind} {name} takes one parameter, the state")
                continue
            label = f"the {clause.kind} {name}"
            s.checker.predicate(p, label, CLAUSES[clause.kind], self.members, state=True, fairness=clause.kind == "Fairness")
        for f in [*self.constants.values(), *self.variables.values()]:
            s.checker.wheres(f.type, f.name)

    def check_init(self) -> None:
        mentioned: set[str] = set()
        for clause in self.clauses.values():
            if clause.kind != "Init" or not clause.predicate.params:
                continue
            expr = self.s.checker.predicate_expr(clause.predicate)
            state = clause.predicate.params[0]
            for node in ast.walk(expr) if expr is not None else ():
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == state:
                    mentioned.add(node.attr)
                    if self.members.kind(node.attr) in ("property", "operator"):
                        mentioned |= set(self.variables)
        for v, f in self.variables.items():
            if not f.has_default and v not in mentioned:
                self.s.report.add(
                    f.location, "no-init", f"{v} has no initial value: give it a default or say it in an Init clause"
                )
