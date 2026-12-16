"""Finding the specifications, contracts and models of a module, each read once."""

from __future__ import annotations

import ast
import sys

from . import ir
from ._contract import build_contract
from ._load import Builtin, Def, Lib, Loader, Module, Std, Unresolved
from ._model import ModelBuild
from ._report import Report
from ._spec import RawClass, RawMethod, SpecBuild
from ._subset import Checker
from ._syntax import definitions
from ._types import Annotation, Types
from ._values import Values
from ._vocab import clause_list, is_clause_kind

SPECIAL = frozenset({"__init__", "__post_init__", "__repr__", "__str__"})
"""The special methods a class may define: none changes what Python does with what it declares."""

BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match) + (
    (ast.TryStar,) if sys.version_info >= (3, 11) else ()
)


def _is_main(test: ast.expr) -> bool:
    """Whether ``test`` is ``__name__ == "__main__"``: false when the module is imported, so what it guards never runs then."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        return False
    sides = [test.left, *test.comparators]
    name = [isinstance(e, ast.Name) and e.id == "__name__" for e in sides]
    main = [isinstance(e, ast.Constant) and e.value == "__main__" for e in sides]
    return (name[0] and main[1]) or (main[0] and name[1])


def _decorated(name: str) -> str:
    """Why a decorator of ``name`` is refused."""
    return f"a decorator may replace {name} with what the front-end does not read"


class Scanner:
    def __init__(self, loader: Loader, report: Report) -> None:
        self.loader = loader
        self.report = report
        self.values = Values(loader)
        self.types = Types(loader, report)
        self.checker = Checker(loader, report)
        self.raw: dict[int, RawClass | None] = {}
        self.specs: dict[int, ir.Spec | None] = {}
        self.building: set[int] = set()
        self.mros: dict[int, list[Def]] = {}
        self.contracts: dict[int, ir.Contract | None] = {}
        self.unread: dict[int, ir.Contract | None] = {}
        self.models: list[ir.Model] = []
        self.model_nodes: set[int] = set()

    def error(self, module: Module, node: ast.AST, code: ir.Code, message: str) -> None:
        self.report.add(module.at(node), code, message)

    # -- a module ---------------------------------------------------------

    def scan(self, module: Module) -> None:
        self.decorators(module)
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

    def decorators(self, module: Module) -> None:
        """Reports a temporal_typing name used as a decorator: only @spec is one, and only of a class."""
        for node in definitions(module.tree):
            for dec in node.decorator_list:
                b = self.loader.resolve(module, dec.func if isinstance(dec, ast.Call) else dec)
                if isinstance(b, Lib) and b.name and not (b.name == "spec" and isinstance(node, ast.ClassDef)):
                    what = "@spec decorates a class only" if b.name == "spec" else f"{b.name} is not a decorator"
                    self.error(module, dec, "misplaced-clause", what)

    def runtime(self, module: Module) -> None:
        """Reports what runs when the module is imported and may change what the front-end reads as declared.

        That is a statement at its top level other than a definition, an
        import or a name bound; a decorator other than ``@property``, a
        library name and ``@dataclass`` (not frozen, whose writes raise);
        and in a class, a statement that branches or loops, a metaclass, or
        a special method that changes how its attributes are read or
        written, its values compared, or its subclasses made.
        """
        for stmt in module.tree.body:
            if isinstance(stmt, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Pass)):
                continue
            if sys.version_info >= (3, 12) and isinstance(stmt, ast.TypeAlias):
                continue
            if isinstance(stmt, ast.Assign) and all(isinstance(t, ast.Name) for t in stmt.targets):
                continue
            if isinstance(stmt, (ast.AnnAssign, ast.AugAssign)) and isinstance(stmt.target, ast.Name):
                continue
            if (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and (isinstance(stmt.value.value, str) or stmt.value.value is Ellipsis)
            ):
                continue
            if isinstance(stmt, ast.If) and _is_main(stmt.test):
                continue
            if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                what = "an assignment to what is not a name"
            elif isinstance(stmt, ast.Expr):
                what = "a statement that calls"
            else:
                what = "a statement that is not a definition"
            self.error(
                module,
                stmt,
                "unsupported",
                f"{what} runs when the module is imported, and may change what the front-end reads as declared",
            )
        classes = [s for s in module.tree.body if isinstance(s, ast.ClassDef)]
        defs = [s for s in module.tree.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
        while classes:
            c = classes.pop()
            for dec in c.decorator_list:
                call = dec if isinstance(dec, ast.Call) else None
                b = self.loader.resolve(module, call.func if call else dec)
                frozen = call is not None and any(k.arg == "frozen" for k in call.keywords)
                if isinstance(b, Lib) or (b == Std("dataclasses", "dataclass") and not frozen):
                    continue
                why = "a frozen dataclass raises at each write to its fields" if frozen else _decorated(c.name)
                self.error(module, dec, "unsupported", why)
            for k in c.keywords:
                if k.arg == "metaclass":
                    self.error(module, k, "unsupported", f"a metaclass may change what {c.name} declares")
            for stmt in c.body:
                if isinstance(stmt, ast.ClassDef):
                    classes.append(stmt)
                elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = stmt.name
                    if name.startswith("__") and name.endswith("__") and name not in SPECIAL:
                        self.error(
                            module,
                            stmt,
                            "unsupported",
                            f"{name} changes what Python does with {c.name}, which the front-end does not follow",
                        )
                    defs.append(stmt)
                elif isinstance(stmt, BRANCHES):
                    self.error(
                        module,
                        stmt,
                        "unsupported",
                        f"a statement that branches or loops in {c.name} decides what it declares as it runs",
                    )
        for d in defs:
            for dec in d.decorator_list:
                b = self.loader.resolve(module, dec.func if isinstance(dec, ast.Call) else dec)
                if not (isinstance(b, Lib) or b == Builtin("property")):
                    self.error(module, dec, "unsupported", _decorated(d.name))

    def _old_style(self, module: Module, stmt: ast.AnnAssign) -> bool:
        """Whether ``stmt`` is a class clause written as an annotated attribute, as 0.2.0 had it; reports it."""
        for node in ast.walk(stmt.annotation):
            if isinstance(node, ast.Call):
                b = self.loader.resolve(module, node.func)
                if isinstance(b, Lib) and is_clause_kind(b.name):
                    name = stmt.target.id if isinstance(stmt.target, ast.Name) else "name"
                    self.error(
                        module, stmt, "misplaced-clause", f"a class clause goes in the class's @spec({name}={b.name}(...))"
                    )
                    return True
        return False

    # -- classes ----------------------------------------------------------

    def raw_class(self, d: Def) -> RawClass | None:
        with self.report.unit(d.unit("class"), d.module.at(d.node)):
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
            slots = call is not None and any(
                k.arg == "slots" and not (isinstance(k.value, ast.Constant) and not k.value.value) for k in call.keywords
            )
            if spec_seen and slots and b == Std("dataclasses", "dataclass"):
                self.error(
                    module,
                    dec,
                    "misplaced-clause",
                    "@dataclass(slots=True) makes a new class, which @spec did not see: put @spec above it",
                )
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
                    if not (isinstance(clause, ast.Call) and isinstance(cb, Lib) and is_clause_kind(cb.name)):
                        label = cb.name if isinstance(cb, Lib) else ast.unparse(clause)
                        self.error(
                            module,
                            clause,
                            "misplaced-clause" if isinstance(cb, Lib) else "bad-clause",
                            f"@spec takes {clause_list()}, not {label}",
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
                raw.unread.append((base, b))
        for stmt in node.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if not self.types.mentions_library(module, stmt.annotation):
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
                    if stmt.returns is not None and self.types.mentions_library(module, stmt.returns):
                        self.error(module, stmt, "unsupported", f"{stmt.name} is async; an action or operator is a plain def")
                    continue
                refines = self.types.refines_target(module, stmt) is not None
                ours = stmt.returns is not None and not refines and self.types.mentions_library(module, stmt.returns)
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
        with self.report.unit(d.unit("class"), d.module.at(d.node)):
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
        with self.report.unit(d.unit("def"), d.module.at(d.node)):
            return self._contract(d)
        return None

    def called_contract(self, d: Def) -> ir.Contract | None:
        """The contract an action's body calls ``d`` by: its own, or, where a checker cannot read its body, trusted."""
        why = None if self.checker.opaque(d) else self.checker.unreadable(d)
        return self.contract(d) if why is None else self.unread_contract(d, why)

    def unread_contract(self, d: Def, why: str) -> ir.Contract | None:
        """``d``'s contract, trusted, its body not read: an action of another module calls it, and ``why`` a checker cannot read it."""
        with self.report.unit(d.unit("unread"), d.module.at(d.node)):
            key = id(d.node)
            if key not in self.unread:
                self.unread[key] = None
                self.unread[key] = build_contract(self, d, why)
            return self.unread[key]
        return None

    def _contract(self, d: Def) -> ir.Contract | None:
        key = id(d.node)
        if key not in self.contracts:
            self.contracts[key] = None
            self.contracts[key] = build_contract(self, d)
        return self.contracts[key]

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
        with self.report.unit(d.unit("model"), d.module.at(d.node)):
            built = build.build()
            if built is None and not self.report.errors_in(d.unit("model")):
                build.error(d.node, "bad-model", "the specification of this model cannot be read")
        # A model is never left out: one that cannot be read is there to be refused.
        self.models.append(built or build.model(None, {}, {}, (), (), (), None, None, True, (), ()))
