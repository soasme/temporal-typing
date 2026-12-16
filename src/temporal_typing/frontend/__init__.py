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
from dataclasses import dataclass, field
from os import PathLike
from pathlib import Path
from typing import TypeVar, Union

from ._load import Loader
from ._report import Report
from ._scan import Scanner
from .ir import (
    Action,
    Clause,
    Contract,
    ContractCall,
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
    report: Report = field(repr=False, compare=False)

    @property
    def errors(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.diagnostics if d.severity == "error")

    @property
    def warnings(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.diagnostics if d.severity == "warning")

    def diagnostics_of(self, model: Model) -> tuple[Diagnostic, ...]:
        """The diagnostics of what ``model`` reads.

        That is those of its specification or contract, of their bases,
        refinement targets and the functions they call, of the model itself,
        and those outside any of these (a syntax error, an import) in the
        files it is read from. An error elsewhere leaves the model checked.
        """
        reach = self.report.reach(("model", model.location.path, model.name))
        sources = set(model.sources)

        def mine(d: Diagnostic) -> bool:
            units = self.report.units.get(d, set())
            return any(u in reach for u in units if u is not None) or (None in units and d.location.path in sources)

        return tuple(d for d in self.diagnostics if mine(d))

    def errors_of(self, model: Model) -> tuple[Diagnostic, ...]:
        """The errors of what ``model`` reads: a checker checks the model only when there are none."""
        return tuple(d for d in self.diagnostics_of(model) if d.severity == "error")


def files(paths: Iterable[PathArg]) -> list[Path]:
    """The Python files ``paths`` name: files as they are, directories searched for ``*.py``."""
    out: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            out.extend(sorted(f for f in p.rglob("*.py") if not any(part.startswith(".") for part in f.relative_to(p).parts)))
        else:
            out.append(p)
    return out


T = TypeVar("T", Spec, Contract, Model)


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
    for m in list(loader.by_path.values()):
        scanner.runtime(m)
    for m in modules:
        scanner.scan(m)
    order = {m.display: i for i, m in enumerate(modules)}

    def by_place(units: Iterable[T | None]) -> tuple[T, ...]:
        """Units in the order of the files named, then of their lines; a module only imported comes after."""
        return tuple(
            sorted((u for u in units if u is not None), key=lambda u: (order.get(u.location.path, len(order)), u.location.line))
        )

    return Program(
        by_place(scanner.specs.values()), by_place(scanner.contracts.values()), by_place(scanner.models), report.sorted(), report
    )


__all__ = [
    "Action",
    "Clause",
    "Contract",
    "ContractCall",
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
