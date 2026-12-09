"""Building a model: its specification, constants, selections and domains resolved, and checked."""

from __future__ import annotations

import ast
from types import MappingProxyType
from typing import TYPE_CHECKING

from . import ir
from ._load import Builtin, Def, Module, Unresolved
from ._report import Unsupported
from ._subset import Members
from ._syntax import arity
from ._vocab import MODEL_FIELDS, Level

if TYPE_CHECKING:
    from ._scan import Scanner


class ModelBuild:
    def __init__(self, scanner: Scanner, d: Def, call: ast.Call, keywords: list[ast.keyword]) -> None:
        self.s = scanner
        self.d = d
        self.module = d.module
        self.call = call
        self.keywords = keywords
        self.used_keys: set[int] = set()

    def error(self, node: ast.AST, code: ir.Code, message: str) -> None:
        self.s.report.add(self.module.at(node), code, message)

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
            if spec.opaque:
                self.error(target, "bad-model", f"{b.name} is opaque: its contract is trusted, so there is nothing to check")
                return None
        elif isinstance(b, Unresolved):
            self.error(target, "unresolved-import", b.message())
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
            for field_name in MODEL_FIELDS:
                if field_name == "domains":
                    continue
                if field_name in kw:
                    self.error(kw[field_name], "bad-model", f"a contract's model takes domains only, not {field_name}")
            entries = self.entries(kw.get("domains"))
            domains = self.resolve(kw.get("domains"), {p.name: (p.type, p.name) for p in spec.params}, entries)
            self.unused(kw.get("domains"), entries)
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
        params = {
            f"{a}.{p.name}": (p.type, f"{a}.{p.name}") for a in actions if a in spec.actions for p in spec.actions[a].params
        }
        entries = self.entries(kw.get("domains"))
        domains = self.resolve(kw.get("domains"), params, entries)
        calls = [
            ir.ContractCall(c, MappingProxyType(self.resolve(kw.get("domains"), self.signature(c), entries)))
            for c in self.contracts(kw.get("by_contract"))
        ]
        trusted = {c.qualname: c for a in actions if a in spec.actions for c in spec.actions[a].opaque_calls}
        for _, c in sorted(trusted.items()):
            returns = {"return": (c.returns, f"{c.name}'s result")}
            calls.append(ir.ContractCall(c, MappingProxyType(self.resolve(kw.get("domains"), returns, entries))))
        self.unused(kw.get("domains"), entries)
        state_constraint = self.constraint(kw.get("state_constraint"), "state_constraint", Level.STATE, spec)
        action_constraint = self.constraint(kw.get("action_constraint"), "action_constraint", Level.ACTION, spec)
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
            tuple(calls),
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
        by_contract: tuple[ir.ContractCall, ...] = (),
    ) -> ir.Model:
        return ir.Model(
            name=self.d.name,
            qualname=self.d.qualname,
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
            by_contract=by_contract,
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
                keys: list[ast.expr | None] = [ast.Constant(k.arg) for k in lit.keywords]
                vals: list[ast.expr] = [k.value for k in lit.keywords]
                lit = ast.copy_location(ast.Dict(keys, vals), lit)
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

    def constraint(self, node: ast.expr | None, label: str, limit: Level, spec: ir.Spec) -> ir.Predicate | None:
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
                members.arities[name] = arity(op.node, method=True)
        self.s.checker.predicate(p, f"the model's {label}", limit, members, state=True)
        return p

    # -- domains ----------------------------------------------------------

    def contracts(self, node: ast.expr | None) -> list[ir.Contract]:
        """The contracts ``by_contract`` names, each once."""
        out: list[ir.Contract] = []
        if node is None:
            return out
        module, lit = self.literal(node)
        if not isinstance(lit, (ast.List, ast.Tuple)):
            self.error(node, "bad-model", "by_contract is a list of functions with a contract")
            return out
        for e in lit.elts:
            b = self.s.loader.resolve(module, e)
            if isinstance(b, Unresolved):
                self.s.report.add(module.at(e), "unresolved-import", b.message())
                continue
            if not (isinstance(b, Def) and isinstance(b.node, ast.FunctionDef)):
                self.s.report.add(module.at(e), "bad-model", f"by_contract names functions with a contract, not {ast.unparse(e)}")
                continue
            c = self.s.contract(b)
            if c is None:
                self.s.report.add(module.at(e), "bad-model", f"{b.name} has no Requires or Ensures, so it is no contract")
            elif c.opaque:
                self.s.report.add(
                    module.at(e),
                    "bad-model",
                    f"{b.name} is opaque: its calls are by its contract already, which is trusted, not checked",
                )
            elif any(x.qualname == c.qualname for x in out):
                self.s.report.add(module.at(e), "duplicate-clause", f"by_contract names {b.name} twice")
            else:
                out.append(c)
        return out

    @staticmethod
    def signature(c: ir.Contract) -> dict[str, tuple[ir.TypeRef, str]]:
        """A contract's parameters, and its result as ``return``, each with its type and how a message names it."""
        out = {p.name: (p.type, f"{c.name}'s parameter {p.name}") for p in c.params}
        out["return"] = (c.returns, f"{c.name}'s result")
        return out

    def entries(self, node: ast.expr | None) -> list[tuple[ir.TypeRef, tuple[ir.Value, ...], ast.expr, Module]]:
        """The model's domains as written: each type, its values, and where it is."""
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
        return entries

    def resolve(
        self,
        node: ast.expr | None,
        params: dict[str, tuple[ir.TypeRef, str]],
        entries: list[tuple[ir.TypeRef, tuple[ir.Value, ...], ast.expr, Module]],
    ) -> dict[str, tuple[ir.Value, ...]]:
        """The values of each of ``params``, by its type, from ``entries``."""
        out: dict[str, tuple[ir.Value, ...]] = {}
        for key, (t, label) in params.items():
            found = self.lookup(t, entries)
            if found is None:
                self.error(
                    node or self.d.node, "missing-domain", f"the model {self.d.name} gives no domain for {t}, the type of {label}"
                )
                continue
            out[key] = found
        return out

    def unused(self, node: ast.expr | None, entries: list[tuple[ir.TypeRef, tuple[ir.Value, ...], ast.expr, Module]]) -> None:
        inherited = node is not None and not any(k.value is node for k in getattr(self.d.node, "keywords", ()))
        for i, (t, _, k, module) in enumerate(entries):
            if i not in self.used_keys and not inherited:
                self.s.report.add(module.at(k), "unused-domain", f"no parameter the model {self.d.name} checks has the type {t}")

    def lookup(
        self, t: ir.TypeRef, entries: list[tuple[ir.TypeRef, tuple[ir.Value, ...], ast.expr, Module]]
    ) -> tuple[ir.Value, ...] | None:
        for alias in t.aliases:
            for i, (key, items, _, _) in enumerate(entries):
                if key.aliases and key.aliases[0] == alias:
                    self.used_keys.add(i)
                    return items
        if t.kind == "union":
            resolved: list[tuple[ir.Value, ...]] = []
            for a in t.args:
                found = self.lookup(a, entries)
                if found is None:
                    return None
                resolved.append(found)
            return tuple(dict.fromkeys(v for p in resolved for v in p))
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
            return any(type(x) is type(v) and x == v for x in t.values)
        if k == "seq":
            return isinstance(v, tuple) and all(self.fits(x, t.args[0]) for x in v)
        if k == "tuple":
            return isinstance(v, tuple) and len(v) == len(t.args) and all(self.fits(x, a) for x, a in zip(v, t.args, strict=True))
        if k == "set":
            return isinstance(v, frozenset) and all(self.fits(x, t.args[0]) for x in v)
        if k == "dict":
            return isinstance(v, ir.FunctionValue) and all(
                self.fits(x, t.args[0]) and self.fits(y, t.args[1]) for x, y in v.items
            )
        if k == "union":
            return any(self.fits(v, a) for a in t.args)
        return True  # a type variable or class: any value

    def check_value(self, module: Module, node: ast.expr, value: ir.Value, t: ir.TypeRef, label: str) -> None:
        if not self.fits(value, t):
            self.s.report.add(module.at(node), "bad-domain", f"{label} is of type {t}, not {value!r}")
