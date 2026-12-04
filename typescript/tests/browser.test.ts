/** The front-end bundled for a browser reads files in memory as the front-end reads them from disk. */

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { load, toJson } from "../src/frontend/index.js";

const PACKAGE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const EXAMPLES = path.join(PACKAGE, "examples");
const BUNDLE = path.join(PACKAGE, "dist", "browser", "frontend.js");

type Browser = { read(sources: Record<string, string>): unknown; toJson(doc: unknown): string };
const browser = (await import(BUNDLE)) as Browser;

/** Both front-ends' documents of one file, read from its directory. */
function both(name: string, text: string): [string, string] {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tt-browser-"));
  fs.writeFileSync(path.join(dir, name), text);
  const cwd = process.cwd();
  process.chdir(dir);
  try {
    return [browser.toJson(browser.read({ [name]: text })), toJson(load([name]))];
  } finally {
    process.chdir(cwd);
  }
}

describe("the front-end bundled for a browser", () => {
  for (const name of fs.readdirSync(EXAMPLES).filter((f) => f.endsWith(".ts"))) {
    it(`gives examples/${name} the document the front-end gives it`, () => {
      const [b, n] = both(name, fs.readFileSync(path.join(EXAMPLES, name), "utf8"));
      assert.equal(b, n);
    });
  }

  it("gives an error the place the front-end gives it", () => {
    const source = fs.readFileSync(path.join(EXAMPLES, "hour_clock.ts"), "utf8").replace("s.hr + 1", "s.hour + 1");
    const [b, n] = both("lesson.ts", source);
    assert.equal(b, n);
    assert.match(b, /TS2339/);
  });
});
