"""Measure the front-end, and write docs/benchmark.md.

    python bench/frontend.py            # print the table
    python bench/frontend.py --write    # and write docs/benchmark.md
    python bench/frontend.py --check    # fail if a case is 25% slower than docs/benchmark.md says

Each case is timed as the best of several runs, so the numbers measure the
code rather than the machine's other work.
"""

from __future__ import annotations

import argparse
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from temporal_typing.frontend import load  # noqa: E402

REPORT = ROOT / "docs" / "benchmark.md"
SLOWER = 1.25


def big_spec(actions: int, variables: int) -> str:
    """One specification with many variables and actions, each action a body and a contract."""
    lines = [
        "from dataclasses import dataclass",
        "from typing import Annotated",
        "from temporal_typing import Action, Constant, Init, Invariant, Model, Requires, Ensures, State, prime, spec",
        "",
        "@spec(",
        "    init=Init(lambda s: " + " and ".join(f"s.v{i} == 0" for i in range(variables)) + "),",
        *(f"    bounded{i}=Invariant(lambda s: 0 <= s.v{i} <= s.cap)," for i in range(variables)),
        ")",
        "@dataclass",
        "class Big:",
        "    cap: Constant[int] = 3",
        *(f"    v{i}: State[int] = 0" for i in range(variables)),
    ]
    for a in range(actions):
        v = a % variables
        w = (a * 7 + 1) % variables
        lines += [
            "",
            f"    def act{a}(self, k: bool) -> Annotated[None, Action(), Requires(lambda s, k: s.v{v} < s.cap),"
            f" Ensures(lambda s, k, result: prime(s.v{v}) == s.v{v} + 1)]:",
            f"        if k and self.v{w} > 0:",
            f"            self.v{w} -= 1",
            f"        self.v{v} = self.v{v} + 1",
            "        for i in range(2):",
            f"            if i == 1 and self.v{v} > self.cap:",
            "                break",
        ]
    lines += ["", "model = Model(Big)"]
    return "\n".join(lines) + "\n"


def best(fn: Callable[[], object], runs: int) -> float:
    times = []
    for _ in range(runs):
        started = time.perf_counter()
        fn()
        times.append(time.perf_counter() - started)
    return min(times)


def cases(tmp: Path) -> list[tuple[str, str, Callable[[], object], int]]:
    big = tmp / "big.py"
    big.write_text(big_spec(200, 40), encoding="utf-8")
    many = tmp / "many"
    many.mkdir()
    for i in range(30):
        for f in (ROOT / "examples").glob("*.py"):
            shutil.copy(f, many / f"{f.stem}_{i}.py")
    shutil.copy(ROOT / "examples" / "bounded_queue.py", many / "bounded_queue.py")
    lines = big.read_text().count("\n")
    n_many = len(list(many.glob("*.py")))

    def check(paths: list[Path]) -> Callable[[], object]:
        def run() -> object:
            program = load(paths)
            assert not program.errors, program.errors[:3]
            return program

        return run

    def import_time() -> object:
        return subprocess.run([sys.executable, "-c", "import temporal_typing"], check=True, env={"PYTHONPATH": str(ROOT / "src")})

    def frontend_import() -> object:
        return subprocess.run(
            [sys.executable, "-c", "import temporal_typing.frontend"], check=True, env={"PYTHONPATH": str(ROOT / "src")}
        )

    return [
        ("examples", "examples/: 7 files, 11 models", check([ROOT / "examples"]), 20),
        ("big", f"one specification: 40 variables, 200 actions ({lines} lines)", check([big]), 5),
        ("many", f"{n_many} files of examples copied 30 times", check([many]), 3),
        ("import", "python -c 'import temporal_typing'", import_time, 10),
        ("import-frontend", "python -c 'import temporal_typing.frontend'", frontend_import, 10),
    ]


def recorded() -> dict[str, float]:
    if not REPORT.exists():
        return {}
    out = {}
    for line in REPORT.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| `([a-z-]+)` \|.*\| ([0-9.]+) ms \|$", line)
        if m:
            out[m.group(1)] = float(m.group(2))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    before = recorded()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for key, what, fn, runs in cases(Path(tmp)):
            ms = best(fn, runs) * 1000
            rows.append((key, what, ms))
            was = before.get(key)
            change = f" ({ms / was - 1:+.0%} on the report)" if was else ""
            print(f"{key:16} {ms:9.1f} ms{change}")
    regressions = [(k, ms, before[k]) for k, _, ms in rows if k in before and ms > before[k] * SLOWER]
    if args.write:
        table = "\n".join(f"| `{k}` | {what} | {ms:.1f} ms |" for k, what, ms in rows)
        REPORT.write_text(
            f"""# Benchmark

How long the front-end takes to read declarations, measured by
`make bench` (`bench/frontend.py`): each case is the best of several runs.
`make bench-check` fails when a case is more than {SLOWER - 1:.0%} slower than this
report.

Measured with Python {platform.python_version()} on {platform.system()} {platform.machine()}.

| Case | What is read | Time |
|---|---|---|
{table}
""",
            encoding="utf-8",
        )
        print(f"wrote {REPORT.relative_to(ROOT)}")
    if args.check and regressions:
        for k, ms, was in regressions:
            print(f"{k}: {ms:.1f} ms, against {was:.1f} ms in the report", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
