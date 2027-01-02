"""Write docs/languages/constructs.md: what each front-end reads and refuses, as its tests say.

    python scripts/constructs.py           # write the page
    python scripts/constructs.py --check   # fail if the page is not what the tests say

Python's rows come from the marks of tests/conformance, TypeScript's from the
cases of typescript/tests/frontend.test.ts, and both languages' verdicts from
the Expected blocks of tests/checker.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import tokenize
from pathlib import Path
from typing import get_args

from temporal_typing.frontend.ir import WARNINGS, Code

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "docs" / "languages" / "constructs.md"
CONFORMANCE = ROOT / "tests" / "conformance"
CHECKER = ROOT / "tests" / "checker"
TS_CASES = ROOT / "typescript" / "tests" / "frontend.test.ts"
CODES = frozenset(get_args(Code))

MARK = re.compile(r"\b[EW]:((?:\s+[a-z][a-z-]*)+)")
DESCRIBE = re.compile(r'^describe\("(.+)", ', re.M)
IT = re.compile(r'^  it\("(.+)", ', re.M)
REFUSED = re.compile(r'(?:\)|doc), "([a-z-]+)"(?:, "[^"]*")?\);')
WARNED = re.compile(r"codes\(doc\), \[([^\]]*)\]")

Row = tuple[str, list[str]]


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def code(text: str) -> str:
    """``text`` as a code span: fenced by more backticks than it holds in a row."""
    fence = "`" * (max(map(len, re.findall("`+", text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def result(codes: list[str]) -> str:
    unknown = set(codes) - CODES
    assert not unknown, f"not a diagnostic code: {sorted(unknown)}"
    if not codes:
        return "read"
    return ", ".join(f"`{c}` (warning)" if c in WARNINGS else f"`{c}`" for c in dict.fromkeys(codes))


def table(rows: list[Row], header: str) -> list[str]:
    out = [f"| {header} | Result |", "| --- | --- |"]
    out += [f"| {cell(construct)} | {result(codes)} |" for construct, codes in rows]
    return [*out, ""]


def about(path: Path) -> str:
    """The first paragraph of a module's docstring, if it opens with one."""
    tokens = tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline)
    first = next(tok for tok in tokens if tok.type not in (tokenize.COMMENT, tokenize.NL))
    return " ".join(first.string.strip('"').strip().split("\n\n")[0].split()) if first.type == tokenize.STRING else ""


def conformance(path: Path) -> list[Row]:
    """Each marked line of a fixture, as written, with the codes its mark gives."""
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = []
    for tok in tokenize.generate_tokens(io.StringIO("\n".join(lines) + "\n").readline):
        codes = [c for found in MARK.findall(tok.string) for c in found.split()] if tok.type == tokenize.COMMENT else []
        if codes:
            line, col = tok.start
            rows.append((code(lines[line - 1][:col].strip().rstrip(",")), codes))
    return rows


def suite(suffix: str) -> list[str]:
    """The Expected block of each tests/checker case: each model and its verdict."""
    out = ["| Case | Model | Expected |", "| --- | --- | --- |"]
    for path in sorted(CHECKER.glob(f"*{suffix}")):
        text = path.read_text(encoding="utf-8")
        if "Expected:\n" in text:
            block = re.split(r'"""|\*/', text.split("Expected:\n", 1)[1], maxsplit=1)[0]
            for line in block.splitlines():
                model, _, verdict = line.strip(" *").partition(": ")
                out += [f"| `{path.name}` | `{model}` | {verdict} |"] if model else []
    return [*out, ""]


def python() -> list[str]:
    out = [
        "## Python",
        "",
        "### The conformance suite",
        "",
        "The verdict a checker owes each model of `tests/checker`: a PASS or FAIL",
        "model is read and checked; an ERROR one is refused.",
        "",
        *suite(".py"),
        "### What the front-end refuses",
        "",
        "Each line `tests/conformance` marks, as written there, and the diagnostic",
        "the front-end gives it. The lines a fixture leaves unmarked are read.",
        "",
    ]
    for path in sorted(CONFORMANCE.rglob("*.py")):
        rows = conformance(path)
        if rows:
            out += [f"#### {path.relative_to(CONFORMANCE).as_posix()}", ""]
            out += [about(path), ""] if about(path) else []
            out += table(rows, "Construct")
    return out


def typescript() -> list[str]:
    out = [
        "## TypeScript",
        "",
        "### The conformance suite",
        "",
        "The verdict a checker owes each model of `tests/checker`'s TypeScript cases.",
        "",
        *suite(".ts"),
        "### What the front-end reads and refuses",
        "",
        "Each case of `typescript/tests/frontend.test.ts`, and the diagnostics it",
        "expects.",
        "",
    ]
    source = TS_CASES.read_text(encoding="utf-8")
    for group, body in zip(DESCRIBE.findall(source), DESCRIBE.split(source)[2::2], strict=True):
        rows: list[Row] = []
        for title, case in zip(IT.findall(body), IT.split(body)[2::2], strict=True):
            codes = REFUSED.findall(case)
            assert len(codes) == case.count("refused("), f"{title}: a refusal not read"
            codes += [c.strip(' "') for found in WARNED.findall(case) for c in found.split(",") if c.strip()]
            rows.append((title, codes))
        out += [f"#### {group[0].upper()}{group[1:]}", "", *table(rows, "Construct")]
    return out


def page() -> str:
    lines = [
        "# Constructs",
        "",
        "<!-- Written by scripts/constructs.py from the tests: do not edit. -->",
        "",
        "What each front-end reads and what it refuses, with the diagnostic it",
        "gives, as its tests check it. [checker.md §9](../checker.md) says what",
        "each code means. The Rust and Blood front-ends, experimental, have no",
        "case in this page yet; blood/cases holds Blood's.",
        "",
        *python(),
        *typescript(),
    ]
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="fail if the page is out of date")
    args = parser.parse_args(argv)
    text = page()
    if not args.check:
        PAGE.write_text(text, encoding="utf-8")
    elif PAGE.read_text(encoding="utf-8") != text:
        print(f"{PAGE.relative_to(ROOT)} is out of date: run python scripts/constructs.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
