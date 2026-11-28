"""The part every checker shares: reading temporal-typing declarations from source.

``load(paths)`` reads Python files without importing or running them, and
gives a ``Program``: the specifications, contracts and models it found,
resolved as docs/semantics.md says, and a diagnostic for everything in them
docs/checker.md says a checker must reject. A checker translates what is
left; it never has to guess.

>>> program = load(["examples/semaphore.py"])
>>> [m.name for m in program.models], program.errors
(['semaphore_model'], ())
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from os import PathLike
from pathlib import Path
from typing import Union

from ._load import Loader, Report
from ._scan import Scanner
from .ir import (
    Action,
    Clause,
    Contract,
    Diagnostic,
    Field,
    FunctionValue,
    Location,
    Model,
    ModelValueRef,
    Operator,
    Param,
    Predicate,
    Refinement,
    Spec,
    SymmetrySet,
    TypeRef,
)

PathArg = Union[str, "PathLike[str]"]


@dataclass(frozen=True)
class Program:
    """What ``load`` found: specifications, contracts and models, and what is wrong with them."""

    specs: tuple[Spec, ...]
    contracts: tuple[Contract, ...]
    models: tuple[Model, ...]
    diagnostics: tuple[Diagnostic, ...]

    @property
    def errors(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.diagnostics if d.severity == "error")

    @property
    def warnings(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.diagnostics if d.severity == "warning")

    def errors_of(self, model: Model) -> tuple[Diagnostic, ...]:
        """The errors in the files ``model`` is read from: a checker checks it only when there are none."""
        sources = set(model.sources)
        return tuple(d for d in self.errors if d.location.path in sources)


def files(paths: Iterable[PathArg]) -> list[Path]:
    """The Python files ``paths`` name: files as they are, directories searched for ``*.py``."""
    out: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            out.extend(sorted(f for f in p.rglob("*.py") if not any(part.startswith(".") for part in f.parts)))
        else:
            out.append(p)
    return out


def load(paths: Iterable[PathArg], roots: Iterable[PathArg] = ()) -> Program:
    """Read the files ``paths`` names, and the local modules they import.

    An import is looked up in ``roots`` first, then in the directory of each
    file and above it as far as its package goes, as Python would find it
    when the file runs as a script.
    """
    targets = files(paths)
    search = [Path(r).resolve() for r in roots]
    for t in targets:
        directory = t.resolve().parent
        candidates = [directory]
        while (directory / "__init__.py").exists() and directory.parent != directory:
            directory = directory.parent
            candidates.append(directory)
        for c in candidates:
            if c not in search:
                search.append(c)
    report = Report()
    loader = Loader(search, report)
    scanner = Scanner(loader, report)
    modules = []
    for t in targets:
        if not t.exists():
            report.add(Location(str(t), 1, 1), "syntax-error", "no such file")
            continue
        m = loader.load_path(t)
        if m is not None:
            modules.append(m)
    for m in modules:
        scanner.scan(m)
    seen: set[int] = set()
    specs = []
    for s in scanner.specs.values():
        if s is not None and id(s) not in seen:
            seen.add(id(s))
            specs.append(s)
    contracts = [c for c in scanner.contracts.values() if c is not None]
    order = {m.display: i for i, m in enumerate(modules)}
    specs.sort(key=lambda s: (order.get(s.path, len(order)), s.location.line))
    contracts.sort(key=lambda c: (order.get(c.path, len(order)), c.location.line))
    models = sorted(scanner.models, key=lambda m: (order.get(m.path, len(order)), m.location.line))
    return Program(tuple(specs), tuple(contracts), tuple(models), report.sorted())


__all__ = [
    "Action",
    "Clause",
    "Contract",
    "Diagnostic",
    "Field",
    "FunctionValue",
    "Location",
    "Model",
    "ModelValueRef",
    "Operator",
    "Param",
    "Predicate",
    "Program",
    "Refinement",
    "Spec",
    "SymmetrySet",
    "TypeRef",
    "files",
    "load",
]
