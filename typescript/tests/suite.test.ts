/** The conformance suite's TypeScript cases (docs/checker.md §11), checked as far as no checker is needed. */

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { load } from "../src/frontend/index.js";

const SUITE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "tests", "checker");
const VERDICT = /^ \* {5}(\w+): (PASS|FAIL [\w-]+ \w+|ERROR [\w-]+)$/;

function expected(file: string): Map<string, string> {
  const block = fs.readFileSync(file, "utf8").split(" * Expected:\n", 2)[1]?.split(" */", 1)[0] ?? "";
  const out = new Map<string, string>();
  for (const line of block.split("\n")) {
    if (line.trim() === "*" || line.trim() === "") continue;
    const m = VERDICT.exec(line);
    assert.ok(m, `not a verdict line: ${line}`);
    out.set(m[1] as string, m[2] as string);
  }
  return out;
}

describe("the conformance suite's TypeScript cases", () => {
  const cases = fs
    .readdirSync(SUITE)
    .filter((f) => f.endsWith(".ts"))
    .sort();
  const doc = load([SUITE]);

  for (const name of cases) {
    const file = path.join(SUITE, name);
    const want = expected(file);
    const models = doc.models.filter((m) => path.resolve(doc.files[m.at[0]] as string) === file);

    it(`${name} states a verdict for each model`, () => {
      assert.deepEqual(new Set(models.map((m) => m.name)), new Set(want.keys()));
    });

    it(`${name}: the front-end gives each ERROR verdict and no other`, () => {
      for (const m of models) {
        const errors = [...new Set(m.diagnostics.map((i) => doc.diagnostics[i]).filter((d) => d?.severity === "error").map((d) => d?.code))].sort();
        const verdict = want.get(m.name) as string;
        assert.deepEqual(errors, verdict.startsWith("ERROR") ? [verdict.split(" ")[1]] : [], m.name);
      }
    });
  }
});
