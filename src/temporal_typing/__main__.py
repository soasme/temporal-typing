"""python -m temporal_typing PATH ...: what a checker would find in these files.

Prints each diagnostic, then each model and what a checker would check of
it. Exits 1 when there is an error, 0 otherwise.

python -m temporal_typing replay REPORT [PATH ...]: replay each FAIL of
REPORT, as ``tanny check --json`` writes it, on the code. Prints REPRODUCED,
DIVERGED or NOT CONFIRMED for each. Exits 1 when one diverged, 2 when the
report cannot be read, 0 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .frontend import Contract, Model, Program, files, load
from .replay import Outcome, replay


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
        if covers := [c.name for c in model.spec.clauses_of("Cover")]:
            parts.append("covers " + ", ".join(covers))
        if model.state_constraint or model.action_constraint:
            parts.append("bounded by a constraint")
        if model.symmetry:
            parts.append("symmetry of " + ", ".join(model.symmetry))
    if named := [c.contract.name for c in model.by_contract if not c.contract.opaque]:
        parts.append("by contract " + ", ".join(named))
    if trusted := [c.contract.name for c in model.by_contract if c.contract.opaque]:
        parts.append("trusts " + ", ".join(trusted))
    for key, values in model.domains.items():
        parts.append(f"{key} in {span(values)}")
    for c in model.by_contract:
        parts.extend(f"{c.contract.name}.{key} in {span(values)}" for key, values in c.domains.items())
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


def same(a: str | Path, b: str | Path) -> bool:
    """Whether two paths name one file, one perhaps relative to where the other was written."""
    a, b = Path(a), Path(b)
    return a == b or a.parts[-len(b.parts) :] == b.parts or b.parts[-len(a.parts) :] == a.parts


def pytest_file(replayed: list[tuple[Mapping[str, Any], Path, Outcome]], out: Path, roots: Sequence[str]) -> str:
    """A pytest file with a test for each FAIL replayed: it passes while the code has the counterexample."""

    def rel(p: str | Path) -> str:
        return Path(os.path.relpath(Path(p).resolve(), out.resolve().parent)).as_posix()

    lines = [
        '"""Counterexamples a checker found, replayed on the code: written by',
        "`python -m temporal_typing replay --pytest`. A test that fails is a",
        'counterexample the code does not have, or no longer has."""',
        "",
        "from pathlib import Path",
        "",
        "from temporal_typing.replay import replay",
        "",
        "HERE = Path(__file__).parent",
        f"ROOTS = [{', '.join(f'HERE / {rel(r)!r}' for r in roots)}]",
    ]
    for verdict, path, _ in replayed:
        test = re.sub(r"\W", "_", f"{path.stem}_{verdict['model']}_fails_{verdict['kind']}_{verdict['name'] or ''}").strip("_")
        lines += [
            "",
            "",
            f"def test_{test}() -> None:",
            "    verdict = {",
            *(f"        {k!r}: {verdict[k]!r}," for k in ("file", "model", "kind", "name")),
            *([f"        'trace': {verdict['trace']!r},"] if verdict["kind"] == "property" else []),
            "        'steps': [",
            *(f"            {s!r}," for s in verdict["steps"]),
            "        ],",
            "    }",
            f"    outcome = replay(verdict, HERE / {rel(path)!r}, ROOTS)",
            '    assert outcome.status == "REPRODUCED", outcome',
        ]
    return "\n".join(lines) + "\n"


def replay_main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m temporal_typing replay",
        description="Replay each counterexample a checker found on the code: its steps, then its failure.",
    )
    parser.add_argument("report", help="the output of tanny check --json")
    parser.add_argument("paths", nargs="*", help="where the report's files are, when not where it names them")
    parser.add_argument("--root", action="append", default=[], metavar="DIR", help="where to look for imported modules first")
    parser.add_argument("--pytest", metavar="FILE", help="write a pytest file replaying each counterexample replayed")
    args = parser.parse_args(argv)
    try:
        verdicts = json.loads(Path(args.report).read_text(encoding="utf-8"))["verdicts"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"{args.report}: not the output of tanny check --json: {e}", file=sys.stderr)
        return 2
    candidates = files(args.paths)
    replayed, counts = [], dict.fromkeys(("REPRODUCED", "DIVERGED", "NOT CONFIRMED"), 0)
    for v in verdicts:
        if v.get("verdict") != "FAIL":
            continue
        path = next((p for p in candidates if same(p, v["file"])), Path(v["file"]))
        outcome = replay(v, path, args.root)
        print(outcome)
        counts[outcome.status] += 1
        if outcome.status != "NOT CONFIRMED":
            replayed.append((v, path, outcome))
    if args.pytest:
        Path(args.pytest).write_text(pytest_file(replayed, Path(args.pytest), args.root), encoding="utf-8")
    n = sum(counts.values())
    print(f"{n} failure{'s' * (n != 1)}: " + ", ".join(f"{k} {s.lower()}" for s, k in counts.items()))
    return 1 if counts["DIVERGED"] else 0


def main(argv: Sequence[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["replay"]:
        return replay_main(argv[1:])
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
