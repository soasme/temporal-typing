"""The Blood front-end (experimental): the IR it writes, the diagnostics it gives, and the verdicts a checker owes.

The compiler's own parser reads the files, so these tests need the dumper (`make blood`, or
TTDUMP naming it); the verdicts need tanny, and `blood check` and `blood test` of the
examples need the Blood compiler, 0.0.30 (BLOOD names it). Each is skipped without its tool.
Goldens are in blood/cases: UPDATE_GOLDEN=1 rewrites them.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BLOOD = ROOT / "blood"
sys.path.insert(0, str(BLOOD))

from temporal_typing_blood import load  # noqa: E402
from temporal_typing_blood.__main__ import summary  # noqa: E402
from temporal_typing_blood.dump import NoDumper, dumper  # noqa: E402

TANNY = os.environ.get("TANNY") or shutil.which("tanny")
COMPILER = os.environ.get("BLOOD") or shutil.which("blood")
UPDATE = bool(os.environ.get("UPDATE_GOLDEN"))


def have_dumper() -> bool:
    try:
        dumper()
    except NoDumper:
        return False
    return True


def rel(paths: list[Path]) -> list[str]:
    return [str(p.relative_to(ROOT)) for p in paths]


def examples() -> list[Path]:
    return sorted(p for p in (BLOOD / "examples").glob("*.blood") if p.name != "package.blood")


def cases(kind: str) -> list[Path]:
    return sorted((BLOOD / "cases" / kind).glob("*.blood"))


def verdicts(doc: dict, cwd: Path = ROOT) -> str:
    """What `tanny check` prints of an IR document; tanny 0.17 does not read language blood yet, and is given rust, whose values print alike."""
    assert TANNY is not None
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ir.json"
        for language in ("blood", "rust"):
            path.write_text(json.dumps({**doc, "language": language}), encoding="utf-8")
            run = subprocess.run([TANNY, "check", str(path)], capture_output=True, text=True, cwd=cwd, check=False)
            if "unknown variant" not in run.stdout + run.stderr:
                return run.stdout.strip()
    raise AssertionError(run.stdout + run.stderr)


def golden(test: unittest.TestCase, path: Path, text: str) -> None:
    if UPDATE or not path.exists():
        path.write_text(text + "\n", encoding="utf-8")
    test.assertEqual(path.read_text(encoding="utf-8").rstrip("\n"), text)


def expected(path: Path) -> dict[str, str]:
    """The `Expected:` lines of a file's leading doc comment: each model's verdict."""
    out: dict[str, str] = {}
    inside = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("///"):
            break
        body = line.removeprefix("///")
        if body.strip() == "Expected:":
            inside = True
        elif inside and body.startswith("     "):
            model, _, verdict = body.strip().partition(": ")
            out[model] = verdict
    return out


def verdict_of(line: str) -> tuple[str, str]:
    """`FAIL invariant not_solved` of a line `FAIL file::model  invariant not_solved at ...`."""
    head, _, rest = line.partition("  ")
    model = head.split("::")[-1].split()[0] if "::" in head else head
    return model, " ".join([head.split()[0], *rest.split()[:2]]) if head.startswith("FAIL") else head.split()[0]


@unittest.skipUnless(have_dumper(), "the dumper is not built: make blood")
class Blood(unittest.TestCase):
    def test_the_examples_are_read_without_a_diagnostic_and_each_model_states_a_verdict(self) -> None:
        files = examples()
        doc = load(rel(files))
        self.assertEqual(doc["diagnostics"], [])
        for path in files:
            models = {m["name"] for m in doc["models"] if doc["files"][m["at"][0]] == str(path.relative_to(ROOT))}
            self.assertEqual(models, set(expected(path)), path.name)

    @unittest.skipUnless(TANNY, "tanny is not on the path")
    def test_a_checker_gives_the_examples_their_verdicts(self) -> None:
        files = examples()
        out = verdicts(load(rel(files)))
        got = dict(verdict_of(line) for line in out.splitlines() if line.startswith(("PASS", "FAIL")))
        want = {m: v for p in files for m, v in expected(p).items()}
        self.assertEqual(got, want, out)

    def test_each_case_reads_as_its_golden_says(self) -> None:
        for kind in ("pass", "fail", "refused"):
            for path in cases(kind):
                with self.subTest(f"{kind}/{path.name}"):
                    doc = load(rel([path]))
                    text = "\n".join(summary(doc, False))
                    has_error = any(d["severity"] == "error" for d in doc["diagnostics"])
                    self.assertEqual(has_error, kind == "refused", text)
                    golden(self, path.with_suffix(".read"), text)

    @unittest.skipUnless(TANNY, "tanny is not on the path")
    def test_each_case_is_checked_as_its_golden_says(self) -> None:
        for kind in ("pass", "fail"):
            for path in cases(kind):
                with self.subTest(f"{kind}/{path.name}"):
                    out = verdicts(load(rel([path])))
                    first = [line for line in out.splitlines() if line.startswith(("PASS", "FAIL", "ERROR"))]
                    self.assertTrue(first and all(line.startswith(kind.upper()) for line in first), out)
                    golden(self, path.with_suffix(".verdict"), out)

    @unittest.skipUnless(TANNY, "tanny is not on the path")
    def test_a_body_that_breaks_its_transition_fails(self) -> None:
        """Break an example on purpose: a check that cannot fail proves nothing."""
        source = (BLOOD / "examples" / "semaphore.blood").read_text(encoding="utf-8")
        self.assertIn("s.available += 1", source)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "semaphore.blood"
            path.write_text(source.replace("s.available += 1", "s.available += 2"), encoding="utf-8")
            out = verdicts(load([str(path)]))
        self.assertIn("FAIL", out)
        self.assertIn("conformance release", out)

    def test_the_reading_in_the_docs_is_what_the_command_prints(self) -> None:
        page = (ROOT / "docs" / "languages" / "blood.md").read_text(encoding="utf-8")
        shown = page.split("$ PYTHONPATH=blood python3 -m temporal_typing_blood blood/examples/hour_clock.blood\n")[1].split(
            "```"
        )[0]
        self.assertEqual(shown.rstrip("\n"), "\n".join(summary(load(["blood/examples/hour_clock.blood"]), False)))

    def test_a_file_that_does_not_parse_is_a_syntax_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.blood"
            path.write_text("namespace bad\npub fn f( {\n", encoding="utf-8")
            doc = load([str(path)])
        self.assertEqual([d["code"] for d in doc["diagnostics"]], ["syntax-error"])

    def test_the_ir_is_ir_v0(self) -> None:
        if importlib.util.find_spec("jsonschema") is None:
            self.skipTest("jsonschema is a development dependency")
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource

        schemas = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "docs" / "schemas").glob("*.json")}
        registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
        validator = Draft202012Validator(schemas["ir.v0.json"], registry=registry)
        paths = examples() + cases("pass") + cases("fail")
        doc: Any = load(rel(paths))
        self.assertEqual([e.message[:200] for e in validator.iter_errors(doc)][:3], [])


@unittest.skipUnless(COMPILER, "the Blood compiler is not on the path: BLOOD names it")
class Compiler(unittest.TestCase):
    """The examples and the cases are Blood the compiler accepts, and the examples run as they were."""

    def run_blood(self, verb: str) -> str:
        assert COMPILER is not None
        run = subprocess.run(
            [COMPILER, verb],
            cwd=BLOOD,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "BLOOD_TOOLCHAIN": "local"},
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return run.stdout

    def test_blood_checks_the_examples_and_the_cases(self) -> None:
        self.assertIn("ok", self.run_blood("check"))

    def test_the_examples_run_as_tests(self) -> None:
        self.assertIn("failed=0", self.run_blood("test"))


if __name__ == "__main__":
    unittest.main()
