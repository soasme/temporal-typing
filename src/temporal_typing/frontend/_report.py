"""Diagnostics as they are found: each once, in the unit it was found in."""

from __future__ import annotations

import ast
from collections.abc import Generator
from contextlib import contextmanager

from .ir import WARNINGS, Code, Diagnostic, Location

TOO_DEEP = "nested too deeply for the front-end to read"

Unit = tuple[str, str, str]
"""A unit: its kind (``class``, ``def``, ``unread`` or ``model``), the file it is in, and its name there.

An ``unread`` unit is a function's contract without its body, which an action
of another module calls by where a checker cannot read the body.
"""


class Unsupported(Exception):
    """A construct the front-end will not give a meaning to; the message says which."""

    def __init__(self, node: ast.AST, message: str, code: Code = "unsupported") -> None:
        super().__init__(message)
        self.node = node
        self.code: Code = code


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
        self.units: dict[Diagnostic, set[Unit | None]] = {}
        self.depends: dict[Unit, set[Unit]] = {}
        self.stack: list[Unit] = []

    @contextmanager
    def unit(self, key: Unit, at: Location) -> Generator[None, None, None]:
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

    def add(self, location: Location, code: Code, message: str) -> None:
        key = (location, code, message)
        if key not in self.items:
            self.items[key] = Diagnostic(location, code, message, "warning" if code in WARNINGS else "error")
        self.units.setdefault(self.items[key], set()).add(self.stack[-1] if self.stack else None)

    def errors_in(self, key: Unit) -> bool:
        """Whether an error was found in what ``key`` reads."""
        reach = self.reach(key)
        return any(d.severity == "error" and units & reach for d, units in self.units.items())

    def reach(self, key: Unit) -> set[Unit]:
        """``key`` and every unit it reads, directly or not."""
        out: set[Unit] = set()
        stack = [key]
        while stack:
            k = stack.pop()
            if k not in out:
                out.add(k)
                stack.extend(self.depends.get(k, ()))
        return out

    def sorted(self) -> tuple[Diagnostic, ...]:
        return tuple(sorted(self.items.values(), key=lambda d: (d.location, d.code, d.message)))
