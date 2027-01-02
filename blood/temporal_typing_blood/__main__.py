"""python -m temporal_typing_blood [--ir] [-q] PATH ...

Read the Blood files and directories given, print every diagnostic and a line for each model
saying what a checker would check of it; with --ir, print the Temporal IR document instead.
Exits 1 when there is an error.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .dump import NoDumper
from .read import load

MANIFESTS = ("package.blood", "workspace.blood")


def plural(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def summary(doc: dict, quiet: bool) -> list[str]:
    def place(at: list[int]) -> str:
        return f"{doc['files'][at[0]]}:{at[1]}"

    out = []
    errors = [d for d in doc["diagnostics"] if d["severity"] == "error"]
    for d in doc["diagnostics"]:
        if not (quiet and d["severity"] == "warning"):
            out.append(f"{place(d['at'])}: {d['severity']}[{d['code']}]: {d['message']}")
    specs = {s["qualname"]: s for s in doc["specs"]}
    for m in doc["models"]:
        if quiet or any(doc["diagnostics"][i]["severity"] == "error" for i in m["diagnostics"]):
            continue
        if m["contract"]:
            out.append(f"{place(m['at'])}: {m['name']}: contract {m['contract'].rpartition('.')[2]}")
            continue
        spec = specs[m["spec"]]
        parts = [spec["name"], plural(len(m["actions"]), "action")]
        if m["invariants"]:
            parts.append(f"invariants {', '.join(m['invariants'])}")
        if m["properties"]:
            parts.append(f"properties {', '.join(m['properties'])}")
        out.append(f"{place(m['at'])}: {m['name']}: {'; '.join(parts)}")
    contracts = sum(1 for f in doc["functions"] if f["requires"] or f["ensures"])
    out.append(
        f"{plural(len(doc['files']), 'file')}: {plural(len(doc['specs']), 'specification')}, "
        f"{plural(contracts, 'contract')}, {plural(len(doc['models']), 'model')}; "
        f"{plural(len(errors), 'error')}, {plural(len(doc['diagnostics']) - len(errors), 'warning')}"
    )
    return out


def files(paths: list[str]) -> list[str]:
    found: list[str] = []
    for p in map(Path, paths):
        found += sorted(str(f) for f in p.rglob("*.blood") if f.name not in MANIFESTS) if p.is_dir() else [str(p)]
    return found


def main(argv: list[str]) -> int:
    flags = {a for a in argv if a.startswith("-")}
    paths = [a for a in argv if not a.startswith("-")]
    if not paths or flags & {"-h", "--help"}:
        print("usage: python -m temporal_typing_blood [--ir] [-q] PATH ...")
        return 2 if not paths else 0
    try:
        doc = load(files(paths))
    except NoDumper as e:
        print(f"temporal-typing: {e}", file=sys.stderr)
        return 2
    if "--ir" in flags:
        print(json.dumps(doc))
    else:
        print("\n".join(summary(doc, bool(flags & {"-q", "--quiet"}))))
    return 1 if any(d["severity"] == "error" for d in doc["diagnostics"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
