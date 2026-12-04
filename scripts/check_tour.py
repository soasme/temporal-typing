"""Check every lesson of the tour with tanny, in Python and in TypeScript: the two must agree.

Each lesson, and each solution, gives the same verdicts in both languages:
the same models, verdicts, clauses and numbers of states, its names in
snake_case and camelCase taken as one. An ERROR is compared by verdict only,
since which diagnostic a front-end gives first is its own. A solution passes.

    python3 scripts/check_tour.py --tanny tanny

TypeScript is read with typescript/dist/src/cli.js --ir (npm run build).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LESSONS = ROOT / "docs" / "tour" / "src" / "lessons"
FRONTEND = ROOT / "typescript" / "dist" / "src" / "cli.js"

Verdict = tuple[str, str, str, str, str]


def _name(s: str | None) -> str:
    return (s or "").replace("_", "").lower()


def _verdicts(report: dict) -> list[Verdict]:
    out: list[Verdict] = []
    for v in report["verdicts"]:
        if v["verdict"] == "ERROR":
            out.append((_name(v["model"]), "ERROR", "", "", ""))
            continue
        states = re.match(r"(\d+) states", v.get("detail") or "")
        out.append((_name(v["model"]), v["verdict"], v.get("kind") or "", _name(v.get("name")), states[1] if states else ""))
    return out


def check(tanny: str, src: Path) -> list[Verdict]:
    """tanny's verdicts on one lesson file, read as a lesson of its language."""
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / f"lesson{src.suffix}"
        shutil.copy(src, file)
        if src.suffix == ".ts":
            ir = subprocess.run(["node", str(FRONTEND), "--ir", file.name], cwd=tmp, capture_output=True, text=True)
            if ir.returncode != 0 and not ir.stdout:
                raise SystemExit(f"{src}: the front-end failed: {ir.stderr}")
            file = Path(tmp) / "lesson.json"
            file.write_text(ir.stdout, encoding="utf-8")
        run = subprocess.run([tanny, "check", "--json", file.name], cwd=tmp, capture_output=True, text=True)
        report = json.loads(run.stdout)
    if report.get("unread"):
        raise SystemExit(f"{src}: tanny read nothing: {report['unread']}")
    return _verdicts(report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tanny", default="tanny", help="the tanny command")
    args = parser.parse_args()
    failures = 0
    for d in sorted(p for p in LESSONS.glob("*/*") if p.is_dir()):
        for stem in ("lesson", "solution"):
            if not (d / f"{stem}.py").exists():
                continue
            py, ts = check(args.tanny, d / f"{stem}.py"), check(args.tanny, d / f"{stem}.ts")
            wrong = []
            if py != ts:
                wrong.append(f"Python gives {py}, TypeScript {ts}")
            if stem == "solution" and any(v[1] != "PASS" for v in py + ts):
                wrong.append("the solution does not pass")
            where = f"{d.relative_to(LESSONS)}/{stem}"
            print(f"{'FAIL' if wrong else 'ok'}  {where}: {', '.join(f'{v[1]} {v[0]}' for v in py)}")
            for w in wrong:
                print(f"      {w}")
            failures += bool(wrong)
    print(f"{failures} lesson(s) disagree")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
