"""python -m temporal_typing PATH ...: what a checker would find in these files.

Prints each diagnostic, then each model and what a checker would check of
it. Exits 1 when there is an error, 0 otherwise.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from .frontend import Contract, Model, Program, files, load


def span(values: tuple[object, ...]) -> str:
    """``1..5`` for consecutive ints, else the values."""
    ints = [v for v in values if isinstance(v, int) and not isinstance(v, bool)]
    if len(values) > 2 and len(ints) == len(values) and ints == list(range(ints[0], ints[0] + len(ints))):
        return f"{ints[0]}..{ints[-1]}"
    shown = ", ".join(map(repr, values[:8]))
    return "{" + shown + (f", ... {len(values) - 8} more" if len(values) > 8 else "") + "}"


def describe(model: Model) -> str:
    parts = []
    if model.spec is None:
        parts.append("cannot be read")
    elif isinstance(model.spec, Contract):
        parts.append(f"the contract of {model.spec.name}")
    else:
        parts.append(model.spec.name)
        parts.append(f"{len(model.actions)} action{'s' * (len(model.actions) != 1)}")
        if model.invariants:
            parts.append("invariants " + ", ".join(model.invariants))
        if model.properties:
            parts.append("properties " + ", ".join(model.properties))
        if model.state_constraint or model.action_constraint:
            parts.append("bounded by a constraint")
        if model.symmetry:
            parts.append("symmetry of " + ", ".join(model.symmetry))
    for key, values in model.domains.items():
        parts.append(f"{key} in {span(values)}")
    return f"{model.location.path}:{model.location.line}: {model.name}: " + "; ".join(parts)


def as_json(program: Program) -> str:
    return json.dumps(
        {
            "diagnostics": [
                {
                    "path": d.location.path,
                    "line": d.location.line,
                    "column": d.location.column,
                    "severity": d.severity,
                    "code": d.code,
                    "message": d.message,
                }
                for d in program.diagnostics
            ],
            "models": [
                {
                    "name": m.name,
                    "path": m.location.path,
                    "line": m.location.line,
                    "spec": m.spec.name if m.spec is not None else None,
                    "actions": list(m.actions),
                    "invariants": list(m.invariants),
                    "properties": list(m.properties),
                    "domains": {k: [repr(v) for v in vs] for k, vs in m.domains.items()},
                    "symmetry": list(m.symmetry),
                }
                for m in program.models
            ],
        },
        indent=2,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m temporal_typing",
        description="Read temporal-typing declarations from source, as every checker does, and report what is wrong with them.",
    )
    parser.add_argument("paths", nargs="+", help="Python files, or directories to search")
    parser.add_argument("--root", action="append", default=[], metavar="DIR", help="where to look for imported modules first")
    parser.add_argument("--json", action="store_true", help="print diagnostics and models as JSON")
    parser.add_argument("-q", "--quiet", action="store_true", help="print diagnostics only")
    args = parser.parse_args(argv)

    program = load(args.paths, roots=args.root)
    if args.json:
        print(as_json(program))
    else:
        for d in program.diagnostics:
            print(d)
        if not args.quiet:
            for m in program.models:
                print(describe(m))
            n = len(files(args.paths))
            e, w = len(program.errors), len(program.warnings)
            print(
                f"{n} file{'s' * (n != 1)}: {len(program.specs)} specification{'s' * (len(program.specs) != 1)}, "
                f"{len(program.contracts)} contract{'s' * (len(program.contracts) != 1)}, "
                f"{len(program.models)} model{'s' * (len(program.models) != 1)}; "
                f"{e} error{'s' * (e != 1)}, {w} warning{'s' * (w != 1)}"
            )
    return 1 if program.errors else 0


if __name__ == "__main__":
    sys.exit(main())
