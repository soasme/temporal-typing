/** The front-end reads with the TypeScript the user installed, and says so where that has no compiler API. */

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { requireCompilerApi } from "../src/frontend/program.js";

const PACKAGE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");

describe("the compiler API", () => {
  it("is the installed TypeScript's", () => {
    requireCompilerApi();
  });

  it("is refused where the installed TypeScript has none, as TypeScript 7", () => {
    assert.throws(() => requireCompilerApi({ version: "7.0.2" }), /through its compiler API, which the installed typescript 7\.0\.2 does not have/);
    assert.throws(() => requireCompilerApi({}), /the installed typescript does not have: use TypeScript 5\.9 to 6/);
  });

  it("is the user's: a peer dependency, not the package's own", () => {
    const manifest = JSON.parse(fs.readFileSync(path.join(PACKAGE, "package.json"), "utf8")) as Record<string, Record<string, string>>;
    assert.equal(manifest.dependencies, undefined);
    assert.equal(manifest.peerDependencies?.typescript, ">=5.9.3 <7");
  });
});
