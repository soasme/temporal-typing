/** The npm package holds the compiled front-end, and is released with the Python package's version. */

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const PACKAGE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const ROOT = path.dirname(PACKAGE);
const manifest = JSON.parse(fs.readFileSync(path.join(PACKAGE, "package.json"), "utf8")) as {
  version: string;
  main: string;
  types: string;
  bin: Record<string, string>;
  exports: Record<string, string>;
};

describe("the npm package", () => {
  it("has the version of the Python package, since one tag releases both", () => {
    const pyproject = fs.readFileSync(path.join(ROOT, "pyproject.toml"), "utf8");
    const version = /^version = "([^"]+)"/m.exec(pyproject)?.[1];
    assert.equal(manifest.version, version);
  });

  it("packs every file its entry points name, the licence, and no tests", () => {
    // The scripts are skipped: prepack would delete the dist/ these tests run from.
    const run = spawnSync("npm", ["pack", "--dry-run", "--json", "--ignore-scripts"], { cwd: PACKAGE, encoding: "utf8" });
    assert.equal(run.status, 0, run.stderr);
    const files = new Set((JSON.parse(run.stdout) as [{ files: { path: string }[] }])[0].files.map((f) => f.path));
    const named = [manifest.main, manifest.types, ...Object.values(manifest.bin), ...Object.values(manifest.exports)];
    for (const file of named) assert.ok(files.has(file.replace(/^\.\//, "")), `${file} is not packed`);
    assert.ok(files.has("LICENSE"));
    assert.deepEqual([...files].filter((f) => f.includes("tests/")), []);
  });
});
