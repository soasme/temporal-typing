"""The architecture's rules, as docs/architecture/README.md states them: each is checked here."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path
from typing import get_args

import temporal_typing
from temporal_typing.frontend import _vocab
from temporal_typing.frontend.ir import WARNINGS, ClauseKind, Code

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "temporal_typing"
FRONTEND = PACKAGE / "frontend"

LAYERS = (
    ("ir",),
    ("_syntax",),
    ("_vocab",),
    ("_report",),
    ("_names",),
    ("_load",),
    ("_types",),
    ("_values",),
    ("_subset",),
    ("_spec", "_contract", "_model"),
    ("_scan",),
    ("__init__",),
)
"""The front-end's modules, each layer importing only from layers above it (docs/architecture/README.md)."""


def imports(path: Path) -> list[tuple[str, bool]]:
    """The front-end modules ``path`` imports, each with whether only for type checking."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    guarded = {
        id(n)
        for stmt in tree.body
        if isinstance(stmt, ast.If) and ast.unparse(stmt.test) == "TYPE_CHECKING"
        for n in ast.walk(stmt)
    }
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            names = [node.module] if node.module else [a.name for a in node.names]
            out += [(n, id(node) in guarded) for n in names]
    return out


class Codes(unittest.TestCase):
    def test_checker_md_lists_every_code_in_order(self) -> None:
        text = (ROOT / "docs" / "checker.md").read_text(encoding="utf-8")
        section = text[text.index("## 9. Diagnostics") : text.index("## 10.")]
        rows = re.findall(r"^\| `([a-z-]+)` \| (.*) \|$", section, re.MULTILINE)
        self.assertEqual([code for code, _ in rows], list(get_args(Code)))
        self.assertEqual({code for code, when in rows if when.startswith("*warning*")}, WARNINGS)


class Vocabulary(unittest.TestCase):
    GROUPS = (
        set(_vocab.ROLES),
        set(_vocab.CLAUSES),
        _vocab.METHOD_CLAUSES,
        _vocab.TYPE_CLAUSES,
        set(_vocab.TEMPORAL_PRIMITIVES),
        _vocab.FAIRNESS_PRIMITIVES,
        _vocab.STEP_PRIMITIVES,
        _vocab.MODELS,
        _vocab.DECLARING,
        _vocab.RUNTIME,
    )

    def test_every_library_name_is_in_exactly_one_group(self) -> None:
        names = [n for group in self.GROUPS for n in group]
        self.assertEqual(sorted(names), sorted(temporal_typing.__all__))

    def test_the_class_clauses_are_the_library_s(self) -> None:
        library = [c.__name__ for c in temporal_typing._ClassClause.__subclasses__()]
        self.assertEqual(list(_vocab.CLAUSES), library)
        self.assertEqual(list(get_args(ClauseKind)), library)

    def test_the_roles_are_the_library_s(self) -> None:
        for name, role in _vocab.ROLES.items():
            self.assertEqual(getattr(temporal_typing, name).__metadata__, (temporal_typing.Role(role),))


class Dependencies(unittest.TestCase):
    def test_every_front_end_module_has_a_layer(self) -> None:
        self.assertEqual(sorted(p.stem for p in FRONTEND.glob("*.py")), sorted(m for layer in LAYERS for m in layer))

    def test_a_module_imports_only_from_layers_above_it(self) -> None:
        rank = {m: i for i, layer in enumerate(LAYERS) for m in layer}
        for path in FRONTEND.glob("*.py"):
            for name, type_only in imports(path):
                with self.subTest(module=path.stem, imports=name):
                    if type_only:  # a builder names the scanner it is given (ADR 0003)
                        self.assertEqual((rank[path.stem], name), (rank["_spec"], "_scan"))
                    else:
                        self.assertLess(rank[name], rank[path.stem])

    def test_the_cli_and_the_replay_use_the_public_api_only(self) -> None:
        for module, public in (("__main__", {"frontend", "replay"}), ("replay", {None, "frontend"})):
            tree = ast.parse((PACKAGE / f"{module}.py").read_text(encoding="utf-8"))
            sources = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level}
            self.assertEqual(sources, public, module)

    def test_the_run_time_checks_use_the_declarations_and_their_clauses_only(self) -> None:
        for module, uses in (("_clauses", {None}), ("testing", {None, "_clauses", "guard"}), ("guard", {"_clauses"})):
            tree = ast.parse((PACKAGE / f"{module}.py").read_text(encoding="utf-8"))
            sources = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level}
            self.assertEqual(sources, uses, module)

    def test_the_declarations_do_not_know_the_front_end(self) -> None:
        tree = ast.parse((PACKAGE / "__init__.py").read_text(encoding="utf-8"))
        modules = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        modules |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertFalse({m for m in modules if "frontend" in m})


class State(unittest.TestCase):
    MUTABLE = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)

    def test_no_module_level_mutable_state(self) -> None:
        """All state lives for one load(): a module-level table is a frozenset, tuple or MappingProxyType."""
        for path in FRONTEND.glob("*.py"):
            for stmt in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(stmt, ast.Assign) and [ast.unparse(t) for t in stmt.targets] == ["__all__"]:
                    continue  # a list by convention
                if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and stmt.value is not None:
                    value = stmt.value
                    with self.subTest(module=path.stem, line=stmt.lineno):
                        self.assertNotIsInstance(value, self.MUTABLE)
                        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                            self.assertNotIn(value.func.id, ("list", "dict", "set", "defaultdict"))


if __name__ == "__main__":
    unittest.main()
