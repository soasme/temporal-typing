"""Reading modules from source, and what each name in them is bound to.

Nothing here imports or runs user code: a module is its syntax tree, and a
name is bound to what its import or top-level statement says.
"""

from __future__ import annotations

import ast
import builtins
import collections.abc
import dataclasses
import enum
import sys
import typing
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import temporal_typing

from ._names import undefined
from .ir import Diagnostic, Location, Severity

LIBRARY = "temporal_typing"
LIBRARY_NAMES = frozenset(temporal_typing.__all__)
TYPING_MODULES = frozenset({"typing", "typing_extensions", "collections.abc"})
STDLIB = frozenset(sys.stdlib_module_names)
TOO_DEEP = "nested too deeply for the front-end to read"
STD_NAMES = {m.__name__: frozenset(dir(m)) for m in (typing, dataclasses, enum, collections.abc)}


# ---------------------------------------------------------------------------
# Bindings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Lib:
    """A ``temporal_typing`` name; ``name`` is empty for the module itself."""

    name: str


@dataclass(frozen=True)
class Std:
    """A name from a standard module the front-end knows: ``typing.Annotated``, ``enum.Enum``.

    ``name`` is empty for the module itself.
    """

    module: str
    name: str


@dataclass(frozen=True)
class Builtin:
    name: str


@dataclass(frozen=True)
class Def:
    """A top-level ``class``, ``def`` or ``name = value`` of a module."""

    module: Module
    name: str
    node: ast.ClassDef | ast.FunctionDef | ast.expr

    @property
    def qualname(self) -> str:
        return f"{self.module.name}.{self.name}"


@dataclass(frozen=True)
class ModuleRef:
    module: Module


@dataclass(frozen=True)
class External:
    """A name from a module the front-end does not read: the standard library's, say."""

    qualname: str


@dataclass(frozen=True)
class Unresolved:
    """A name imported from a module no search root holds."""

    qualname: str


Binding = Lib | Std | Builtin | Def | ModuleRef | External | Unresolved


# ---------------------------------------------------------------------------
# Modules
# ---------------------------------------------------------------------------


@dataclass(eq=False)
class Module:
    name: str
    path: Path
    display: str
    tree: ast.Module
    package: str
    bindings: dict[str, Binding] = field(default_factory=dict)
    origins: dict[str, ast.AST] = field(default_factory=dict)
    imports: list[Module] = field(default_factory=list)
    loaded: bool = False

    def closure(self) -> list[Module]:
        """This module and every local module it imports, directly or not."""
        out: list[Module] = []
        stack: list[Module] = [self]
        while stack:
            m = stack.pop()
            if m not in out:
                out.append(m)
                stack.extend(m.imports)
        return out

    def at(self, node: ast.AST) -> Location:
        return Location(self.display, getattr(node, "lineno", 1), getattr(node, "col_offset", 0) + 1)


class Report:
    """The diagnostics found so far, each once, and the units they were found in.

    A unit is what a checker checks or refuses as a whole: a class, a
    module-level function, a model. Reading one unit can read another, a base
    or a function it calls; ``depends`` records that, so a model is refused
    for the errors of what it reads and no more. A diagnostic found outside
    any unit (a syntax error, an import) belongs to its file.
    """

    def __init__(self) -> None:
        self.items: dict[tuple[Location, str, str], Diagnostic] = {}
        self.units: dict[Diagnostic, set[str | None]] = {}
        self.depends: dict[str, set[str]] = {}
        self.stack: list[str] = []

    @contextmanager
    def unit(self, key: str, at: Location) -> Iterator[None]:
        """Read the unit ``key``; one too deeply nested to read is refused, at ``at``, and the rest go on."""
        if self.stack:
            self.depends.setdefault(self.stack[-1], set()).add(key)
        self.stack.append(key)
        try:
            yield
        except RecursionError:
            self.add(at, "unsupported", TOO_DEEP)
        finally:
            self.stack.pop()

    def add(self, location: Location, code: str, message: str, severity: Severity = "error") -> None:
        key = (location, code, message)
        if key not in self.items:
            self.items[key] = Diagnostic(location, code, message, severity)
        self.units.setdefault(self.items[key], set()).add(self.stack[-1] if self.stack else None)

    def errors_in(self, key: str) -> bool:
        """Whether an error was found in what ``key`` reads."""
        reach = self.reach(key)
        return any(d.severity == "error" and units & reach for d, units in self.units.items())

    def reach(self, key: str) -> set[str]:
        """``key`` and every unit it reads, directly or not."""
        out: set[str] = set()
        stack = [key]
        while stack:
            k = stack.pop()
            if k not in out:
                out.add(k)
                stack.extend(self.depends.get(k, ()))
        return out

    def sorted(self) -> tuple[Diagnostic, ...]:
        return tuple(sorted(self.items.values(), key=lambda d: (d.location, d.code, d.message)))


class Loader:
    """Finds modules under the search roots and binds their top-level names."""

    def __init__(self, roots: list[Path], report: Report) -> None:
        self.roots = roots
        self.report = report
        self.by_path: dict[Path, Module] = {}
        self.by_name: dict[str, Module] = {}
        self.cwd = Path.cwd()

    # -- finding ----------------------------------------------------------

    def module_name(self, path: Path) -> tuple[str, str]:
        """The dotted name a path has under the nearest root, and its package."""
        path = path.resolve()
        parts = [path.stem] if path.name != "__init__.py" else []
        directory = path.parent
        while (directory / "__init__.py").exists() and directory.parent != directory:
            parts.insert(0, directory.name)
            directory = directory.parent
        name = ".".join(parts) or path.parent.name
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        return name, package

    def find(self, name: str) -> Path | None:
        relative = Path(*name.split("."))
        for root in self.roots:
            for candidate in (root / relative.with_suffix(".py"), root / relative / "__init__.py"):
                if candidate.is_file():
                    return candidate.resolve()
        return None

    def display(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.cwd))
        except ValueError:
            return str(path)

    def load_path(self, path: Path) -> Module | None:
        path = path.resolve()
        if path in self.by_path:
            return self.by_path[path]
        name, package = self.module_name(path)
        display = self.display(path)
        try:
            source = path.read_text(encoding="utf-8")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # the compiler's warnings are the user's linter's to give
                tree = ast.parse(source, filename=display)
                compile(tree, display, "exec", dont_inherit=True)  # what only the compiler rejects; nothing runs
        except SyntaxError as e:
            location = Location(display, e.lineno or 1, (e.offset or 1))
            self.report.add(location, "syntax-error", e.msg)
            return None
        except (RecursionError, MemoryError):
            self.report.add(Location(display, 1, 1), "syntax-error", "the file is nested too deeply to compile")
            return None
        except (OSError, UnicodeDecodeError, ValueError) as e:
            self.report.add(Location(display, 1, 1), "syntax-error", f"cannot read the file: {e}")
            return None
        module = Module(name, path, display, tree, package)
        self.by_path[path] = module
        self.by_name.setdefault(name, module)
        self.bind(module)
        try:
            for node, message in undefined(tree, source, display):
                self.report.add(module.at(node), "unknown-name", message)
        except RecursionError:
            self.report.add(Location(display, 1, 1), "unsupported", TOO_DEEP)
        return module

    def load_name(self, name: str) -> Module | None:
        if name in self.by_name:
            return self.by_name[name]
        path = self.find(name)
        return None if path is None else self.load_path(path)

    # -- binding ----------------------------------------------------------

    def bind(self, module: Module) -> None:
        for stmt in _top_level(module.tree.body):
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    if alias.asname:
                        self.set(module, alias.asname, self.import_module(module, alias.name, stmt), stmt)
                    else:
                        top = alias.name.partition(".")[0]
                        self.set(module, top, self.import_module(module, top, stmt), stmt)
            elif isinstance(stmt, ast.ImportFrom):
                source = self.absolute(module, stmt)
                if source is None:
                    for alias in stmt.names:
                        self.set(
                            module,
                            alias.asname or alias.name,
                            Unresolved(f"{'.' * stmt.level}{stmt.module or ''}.{alias.name}"),
                            stmt,
                        )
                    continue
                for alias in stmt.names:
                    if alias.name == "*":
                        self.import_star(module, source, stmt)
                    else:
                        self.set(module, alias.asname or alias.name, self.import_name(module, source, alias.name, stmt), stmt)
            elif isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                self.set(module, stmt.name, Def(module, stmt.name, stmt), stmt)  # type: ignore[arg-type]
            elif isinstance(stmt, ast.Assign):
                if len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    self.set(module, stmt.targets[0].id, Def(module, stmt.targets[0].id, stmt.value), stmt)
                else:
                    for target in stmt.targets:
                        for name in ast.walk(target):
                            if isinstance(name, ast.Name):
                                self.set(module, name.id, External(f"{module.name}.{name.id}"), stmt)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if stmt.value is not None:
                    self.set(module, stmt.target.id, Def(module, stmt.target.id, stmt.value), stmt)
            elif sys.version_info >= (3, 12) and isinstance(stmt, ast.TypeAlias):
                self.set(module, stmt.name.id, Def(module, stmt.name.id, stmt.value), stmt)
        module.loaded = True

    def set(self, module: Module, name: str, binding: Binding, node: ast.AST) -> None:
        module.bindings[name] = binding
        module.origins[name] = node
        other = binding.module if isinstance(binding, (Def, ModuleRef)) else None
        if other is not None and other is not module and other not in module.imports:
            module.imports.append(other)

    def absolute(self, module: Module, stmt: ast.ImportFrom) -> str | None:
        if stmt.level == 0:
            return stmt.module or ""
        parts = module.package.split(".") if module.package else []
        if stmt.level - 1 > len(parts):
            self.report.add(module.at(stmt), "unresolved-import", "this relative import goes above the top package")
            return None
        base = parts[: len(parts) - (stmt.level - 1)]
        return ".".join([*base, *([stmt.module] if stmt.module else [])])

    def import_module(self, module: Module, name: str, node: ast.AST) -> Binding:
        if name == LIBRARY:
            return Lib("")
        if name in TYPING_MODULES or name in ("dataclasses", "enum"):
            return Std("typing" if name in TYPING_MODULES else name, "")
        found = self.load_name(name)
        if found is not None:
            return ModuleRef(found)
        if name.partition(".")[0] in STDLIB or name.startswith(LIBRARY + "."):
            return External(name)
        return Unresolved(name)

    def import_name(self, module: Module, source: str, name: str, node: ast.AST) -> Binding:
        if source == LIBRARY:
            if name not in LIBRARY_NAMES:
                self.report.add(module.at(node), "unknown-name", f"temporal_typing has no {name!r}")
            return Lib(name)
        if source in TYPING_MODULES or source in ("dataclasses", "enum"):
            if source in STD_NAMES and name not in STD_NAMES[source]:
                self.report.add(module.at(node), "unknown-name", f"{source} has no {name!r}")
            return Std("typing" if source in TYPING_MODULES else source, name)
        found = self.load_name(source)
        if found is not None:
            return self.member(found, name, node, module)
        submodule = self.load_name(f"{source}.{name}") if source else None
        if submodule is not None:
            return ModuleRef(submodule)
        if source.partition(".")[0] in STDLIB or source.startswith(LIBRARY + "."):
            return External(f"{source}.{name}")
        return Unresolved(f"{source}.{name}")

    def member(self, source: Module, name: str, node: ast.AST, importer: Module) -> Binding:
        if not source.loaded:
            return Unresolved(f"{source.name}.{name}")  # an import cycle: not yet bound
        if name in source.bindings:
            return source.bindings[name]
        sub = self.load_name(f"{source.name}.{name}")
        if sub is not None:
            return ModuleRef(sub)
        self.report.add(importer.at(node), "unknown-name", f"{source.name} defines no {name!r}")
        return Unresolved(f"{source.name}.{name}")

    def import_star(self, module: Module, source: str, node: ast.AST) -> None:
        if source == LIBRARY:
            for name in LIBRARY_NAMES:
                self.set(module, name, Lib(name), node)
            return
        found = self.load_name(source)
        if found is None:
            if source.partition(".")[0] not in STDLIB:
                self.report.add(module.at(node), "unresolved-import", f"no search root holds {source!r}")
            return
        for name, binding in found.bindings.items():
            if not name.startswith("_"):
                self.set(module, name, binding, node)

    # -- resolving --------------------------------------------------------

    def resolve(self, module: Module, node: ast.expr) -> Binding | None:
        """What a name or dotted name in ``module`` is bound to, or None."""
        if isinstance(node, ast.Name):
            if node.id in module.bindings:
                return module.bindings[node.id]
            if hasattr(builtins, node.id):
                return Builtin(node.id)
            return None
        if isinstance(node, ast.Attribute):
            base = self.resolve(module, node.value)
            if isinstance(base, Lib) and base.name == "":
                return Lib(node.attr) if node.attr in LIBRARY_NAMES else None
            if isinstance(base, Std) and base.name == "":
                return Std(base.module, node.attr)
            if isinstance(base, ModuleRef):
                if node.attr in base.module.bindings:
                    return base.module.bindings[node.attr]
                sub = self.load_name(f"{base.module.name}.{node.attr}")
                return ModuleRef(sub) if sub is not None else None
            if isinstance(base, (External, Unresolved)):
                return type(base)(f"{base.qualname}.{node.attr}")
        return None


def _top_level(body: list[ast.stmt]) -> list[ast.stmt]:
    """A module's statements, with those under a top-level ``if`` or ``try`` too."""
    out: list[ast.stmt] = []
    for stmt in body:
        if isinstance(stmt, ast.If):
            out.extend(_top_level(stmt.body))
            out.extend(_top_level(stmt.orelse))
        elif isinstance(stmt, ast.Try):
            out.extend(_top_level(stmt.body))
            for handler in stmt.handlers:
                out.extend(_top_level(handler.body))
            out.extend(_top_level(stmt.orelse))
            out.extend(_top_level(stmt.finalbody))
        else:
            out.append(stmt)
    return out
