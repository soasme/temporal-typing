"""docs/schemas: the Temporal IR's and the trace's JSON Schemas (docs/ir.md §10, §11), against what is written."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "docs" / "schemas"
CLI = ROOT / "typescript" / "dist" / "src" / "cli.js"


def written(command: list[str], cwd: Path) -> Any:
    """The document ``command`` prints; it exits 1 where the files have an error, as tests/checker's do."""
    run = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    if run.returncode not in (0, 1):
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


@unittest.skipUnless(importlib.util.find_spec("jsonschema"), "jsonschema is a development dependency")
class Schemas(unittest.TestCase):
    def setUp(self) -> None:
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource

        schemas = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in SCHEMAS.glob("*.json")}
        registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
        for s in schemas.values():
            Draft202012Validator.check_schema(s)
        self.ir = Draft202012Validator(schemas["ir.v0.json"], registry=registry)
        self.trace = Draft202012Validator(schemas["trace.v0.json"], registry=registry)
        self.state = Draft202012Validator({"$ref": schemas["trace.v0.json"]["$id"] + "#/$defs/state"}, registry=registry)

    def valid(self, validator: Any, doc: Any) -> None:
        errors = [f"{list(e.absolute_path)}: {e.message[:300]}" for e in validator.iter_errors(doc)]
        self.assertEqual(errors[:5], [])

    def test_the_typescript_front_end_writes_ir_v0(self) -> None:
        if not CLI.is_file() or shutil.which("node") is None:
            self.skipTest("the TypeScript front-end is not built: make typescript builds it")
        self.valid(self.ir, written(["node", str(CLI), "--ir", "typescript/examples", "tests/checker"], ROOT))

    def test_the_rust_front_end_writes_ir_v0(self) -> None:
        if shutil.which("cargo") is None:
            self.skipTest("no cargo")
        command = ["cargo", "run", "-q", "-p", "temporal-typing-frontend", "--", "--ir", "--source"]
        for files in ["temporal-typing/examples", "temporal-typing-frontend/tests/mir"]:
            with self.subTest(files):
                self.valid(self.ir, written([*command, files], ROOT / "rust"))

    def test_what_ir_v0_does_not_have_is_refused(self) -> None:
        doc = {
            "temporal_ir": 0,
            "language": "typescript",
            "files": [],
            "specs": [],
            "functions": [],
            "models": [],
            "diagnostics": [],
        }
        lit = {"k": "lit", "v": 1}
        pred = {"expr": {"k": "op", "op": "int.lt", "args": [lit, lit]}, "at": [0, 1, 1]}
        model = {
            "name": "m", "at": [0, 1, 1], "spec": None, "contract": None, "constants": [], "domains": [], "actions": [],
            "invariants": [], "properties": [], "symmetry": [], "state_constraint": pred, "action_constraint": None,
            "check_deadlock": True, "diagnostics": [],
        }  # fmt: skip
        self.valid(self.ir, {**doc, "models": [model]})
        unknown = {"expr": {"k": "op", "op": "int.lt_py", "args": [lit, lit]}, "at": [0, 1, 1]}
        for wrong in [
            {**doc, "temporal_ir": 1},
            {**doc, "comments": []},
            {**doc, "models": [{**model, "state_constraint": unknown}]},
        ]:
            self.assertFalse(self.ir.is_valid(wrong), wrong)

    def test_the_traces_ir_md_gives_are_trace_v0(self) -> None:
        text = (ROOT / "docs" / "ir.md").read_text(encoding="utf-8")
        section = text[text.index("## 10. Traces") : text.index("## 11.")]
        steps, states = re.findall(r"^```\w*\n(.*?)^```", section, re.S | re.M)
        self.valid(self.trace, json.loads(steps))
        located = json.loads(steps)
        located["steps"][1]["at"] = "examples/die_hard.py:32"
        self.valid(self.trace, located)
        for line in states.splitlines():
            self.valid(self.state, json.loads(line))
        self.assertFalse(self.trace.is_valid({**json.loads(steps), "temporal_trace": 1}))
        self.assertFalse(self.state.is_valid({"#temporal_trace": 1}))

    def test_the_steps_tanny_gives_are_trace_v0(self) -> None:
        tanny = os.environ.get("TANNY") or shutil.which("tanny")
        if tanny is None:
            self.skipTest("no tanny: TANNY names none, and none is on PATH")
        verdicts = written([tanny, "check", "--json", "examples/die_hard.py"], ROOT)["verdicts"]
        traces = [v for v in verdicts if v.get("steps")]
        if not traces:
            self.skipTest("this tanny gives no steps of a Python model")
        for v in traces:  # Tanny 0.12.0 and earlier name no version: a reader takes it as 0
            self.valid(self.trace, {"temporal_trace": 0, **v})


if __name__ == "__main__":
    unittest.main()
