/** The examples read without a diagnostic, run as ordinary TypeScript, and say which verdict a checker owes them. */

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { load, toJson } from "../src/frontend/index.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const EXAMPLES = path.join(ROOT, "examples");
const VERDICT = /^ \* {5}(\w+): (PASS|FAIL [\w-]+ \w+|ERROR [\w-]+)$/;

function expected(file: string): Map<string, string> {
  const text = fs.readFileSync(file, "utf8");
  const block = text.split(" * Expected:\n", 2)[1]?.split(" */", 1)[0] ?? "";
  const out = new Map<string, string>();
  for (const line of block.split("\n")) {
    if (line.trim() === "*" || line.trim() === "") continue;
    const m = VERDICT.exec(line);
    assert.ok(m, `not a verdict line: ${line}`);
    out.set(m[1] as string, m[2] as string);
  }
  return out;
}

const names = fs
  .readdirSync(EXAMPLES)
  .filter((f) => f.endsWith(".ts"))
  .map((f) => f.slice(0, -3))
  .sort();

describe("examples", () => {
  it("are the Python examples, ported", () => {
    const python = fs
      .readdirSync(path.join(ROOT, "..", "examples"))
      .filter((f) => f.endsWith(".py"))
      .map((f) => f.slice(0, -3))
      .sort();
    assert.deepEqual(names, python);
  });

  const doc = load([EXAMPLES]);

  it("read without a diagnostic", () => {
    assert.deepEqual(doc.diagnostics, []);
  });

  for (const name of names) {
    it(`${name} states a verdict for each model`, () => {
      const file = path.join(EXAMPLES, `${name}.ts`);
      const models = doc.models.filter((m) => doc.files[m.at[0]] !== undefined && path.resolve(doc.files[m.at[0]] as string) === file);
      assert.deepEqual(new Set(models.map((m) => m.name)), new Set(expected(file).keys()));
    });
  }

  // with TANNY naming a tanny binary, tanny checks the IR and gives the verdicts
  const tanny = process.env["TANNY"];
  it("are given their verdicts by tanny", { skip: tanny === undefined && "TANNY names no tanny binary" }, () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tt-examples-"));
    const ir = path.join(dir, "examples.json");
    fs.writeFileSync(ir, toJson(doc));
    const run = spawnSync(tanny as string, ["check", ir], { encoding: "utf8" });
    fs.rmSync(dir, { recursive: true });
    const got = new Map<string, string>();
    // PASS examples/x.ts::model  12 states   or   FAIL examples/x.ts::model  invariant name
    for (const line of run.stdout.split("\n").filter((l) => l !== "" && !l.startsWith(" "))) {
      const [verdict, rest = ""] = line.split(/ (.*)/s);
      const [unit = "", detail = ""] = rest.split("  ");
      const model = unit.split("::").pop() as string;
      got.set(model, verdict === "PASS" ? "PASS" : `${verdict} ${detail.split(" ").slice(0, 2).join(" ")}`);
    }
    const want = new Map(names.flatMap((n) => [...expected(path.join(EXAMPLES, `${n}.ts`))]));
    assert.deepEqual(got, want, run.stdout + run.stderr);
  });
});

describe("examples run as TypeScript", () => {
  it("DieHard's counterexample is a solution", async () => {
    const { DieHard } = await import("../examples/die_hard.js");
    const jugs = new DieHard();
    for (const step of ["fillBig", "pourBigToSmall", "emptySmall", "pourBigToSmall", "fillBig", "pourBigToSmall"] as const) jugs[step]();
    assert.equal(jugs.big, 4);
  });

  it("the ring buffer is a queue", async () => {
    const { RingBuffer } = await import("../examples/bounded_queue.js");
    const q = new RingBuffer<string>(3);
    q.push("a");
    q.push("b");
    assert.equal(q.pop(), "a");
    q.push("c");
    q.push("d");
    assert.deepEqual([q.pop(), q.pop(), q.pop()], ["b", "c", "d"]);
  });

  it("the contracts' functions compute what they promise", async () => {
    const { integerSqrt, binarySearch, clamp } = await import("../examples/contracts.js");
    for (let n = 0; n < 50; n++) {
      const r = integerSqrt(n);
      assert.ok(r * r <= n && n < (r + 1) * (r + 1));
    }
    assert.equal(binarySearch([1, 3, 5], 3), 1);
    assert.equal(binarySearch([1, 3, 5], 4), undefined);
    assert.equal(clamp(9, 0, 3), 3);
  });

  it("the semaphore's actions run", async () => {
    const { Semaphore } = await import("../examples/semaphore.js");
    const s = new Semaphore(2);
    assert.equal(s.acquire(), true);
    s.release();
    assert.equal(s.available, 2);
  });
});

describe("README", () => {
  it("its TypeScript reads without a diagnostic", () => {
    const text = fs.readFileSync(path.join(ROOT, "README.md"), "utf8");
    const blocks = [...text.matchAll(/^```ts\n(.*?)^```/gms)].map((m) => m[1] as string);
    assert.ok(blocks.length > 0);
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tt-readme-"));
    const files = blocks.map((b, i) => {
      const f = path.join(dir, `block${i}.ts`);
      fs.writeFileSync(f, b);
      return f;
    });
    const doc = load(files);
    assert.deepEqual(doc.diagnostics, []);
    assert.ok(doc.models.length > 0);
  });
});

/** Each fenced block of a Markdown text, in order: its language, and its body. */
function fenced(text: string): { lang: string; body: string }[] {
  return [...text.matchAll(/^```(\w*)\n(.*?)^```/gms)].map((m) => ({ lang: m[1] as string, body: m[2] as string }));
}

describe("the documents", () => {
  const REPO = path.dirname(ROOT);
  const DOCS = ["README.md", "docs/guide.md", "docs/semantics.md", "docs/languages/typescript.md", "skills/temporal-typing/SKILL.md"].filter((d) =>
    fs.existsSync(path.join(REPO, d)),
  );

  it("each one's TypeScript, its blocks in order one module, reads without a diagnostic", () => {
    let read = 0;
    for (const name of DOCS) {
      const text = fs.readFileSync(path.join(REPO, name), "utf8");
      const blocks = fenced(text)
        .filter((b) => b.lang === "ts")
        .map((b) => b.body);
      if (blocks.length === 0) continue;
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tt-docs-"));
      const file = path.join(dir, `${path.basename(name, ".md")}.ts`);
      fs.writeFileSync(file, blocks.join("\n"));
      const doc = load([file]);
      assert.deepEqual(doc.diagnostics, [], name);
      read += 1;
    }
    assert.ok(read > 0);
  });

  // with TANNY naming a tanny binary: the guide's models are one in each language
  const tanny = process.env["TANNY"];
  it("the guide's models have the same verdicts in Python and TypeScript", { skip: tanny === undefined && "TANNY names no tanny binary" }, () => {
    const text = fs.readFileSync(path.join(REPO, "docs/guide.md"), "utf8");
    // a Python block that replays, tests or guards runs code: a module that holds it is not one a checker reads
    const runs = /\b(replay|machine|guard)\(/;
    const of = (lang: string) =>
      fenced(text)
        .filter((b) => b.lang === lang && !(lang === "python" && runs.test(b.body)))
        .map((b) => b.body)
        .join("\n");
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tt-guide-"));
    fs.writeFileSync(path.join(dir, "guide.py"), `from __future__ import annotations\n${of("python")}`);
    const ts = path.join(dir, "guide.ts");
    fs.writeFileSync(ts, of("ts"));
    fs.writeFileSync(path.join(dir, "guide.json"), toJson(load([ts])));
    // a model's verdict and its number of states, its name as one word
    const verdicts = (file: string) => {
      const out = spawnSync(tanny as string, ["check", "--json", path.join(dir, file)], { encoding: "utf8" });
      const report = JSON.parse(out.stdout) as { verdicts: { model: string; verdict: string; detail: string }[] };
      return report.verdicts.map((v) => `${v.model.replaceAll("_", "").toLowerCase()} ${v.verdict} ${v.detail.split(";")[0]}`).sort();
    };
    const python = verdicts("guide.py");
    assert.ok(python.length > 0);
    assert.deepEqual(verdicts("guide.json"), python);
  });

  it("each one's JavaScript runs", () => {
    // under the package, where `temporal-typing` names it
    const dir = fs.mkdtempSync(path.join(ROOT, "dist", "tt-docs-"));
    let ran = 0;
    for (const name of DOCS) {
      for (const [i, b] of fenced(fs.readFileSync(path.join(REPO, name), "utf8")).entries()) {
        if (b.lang !== "js") continue;
        const file = path.join(dir, `${path.basename(name, ".md")}-${i}.mjs`);
        fs.writeFileSync(file, b.body);
        const out = spawnSync(process.execPath, [file], { cwd: REPO, encoding: "utf8" });
        assert.equal(out.status, 0, `${name}: ${out.stderr}`);
        ran += 1;
      }
    }
    fs.rmSync(dir, { recursive: true });
    assert.ok(ran > 0);
  });

  it("each transcript of the command is what it prints", () => {
    const cli = path.join(ROOT, "dist", "src", "cli.js");
    let ran = 0;
    for (const name of DOCS) {
      const text = fs.readFileSync(path.join(REPO, name), "utf8");
      for (const b of fenced(text).filter((b) => b.lang === "")) {
        const lines = b.body.trimEnd().split("\n");
        const first = lines[0] ?? "";
        if (!first.startsWith("$ npx temporal-typing ") || first.includes(">")) continue;
        const args = first.slice("$ npx temporal-typing ".length).split(" ");
        const out = spawnSync(process.execPath, [cli, ...args], { cwd: REPO, encoding: "utf8" });
        // what it printed is up to the next command of the block, which another tool runs
        const next = lines.findIndex((l, i) => i > 0 && l.startsWith("$ "));
        assert.deepEqual(out.stdout.trimEnd().split("\n"), lines.slice(1, next < 0 ? undefined : next), `${name}: ${first}`);
        ran += 1;
      }
    }
    assert.ok(ran > 0);
  });
});

describe("the command", () => {
  it("writes a document longer than a pipe's buffer whole", () => {
    // 80 specifications: some 200 KiB of IR, past the 64 KiB a pipe takes at once
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "temporal-typing-cli-"));
    const specs = Array.from(
      { length: 80 },
      (_, i) => `@spec({ start: init((s: C${i}) => s.x === 0), small: invariant((s: C${i}) => s.x < 5) })
export class C${i} { x: State<number> = 0; @action() tick(): void { this.x = (this.x + 1) % 3; } }
export const m${i} = new Model(C${i});`,
    );
    const file = path.join(dir, "many.ts");
    fs.writeFileSync(file, `import { action, init, invariant, Model, spec, type State } from "temporal-typing";\n${specs.join("\n")}\n`);
    const cli = path.join(ROOT, "dist", "src", "cli.js");
    const out = spawnSync(process.execPath, [cli, "--ir", file], { encoding: "utf8", maxBuffer: 1 << 26 });
    fs.rmSync(dir, { recursive: true });
    assert.equal(out.status, 0, out.stderr);
    assert.ok(out.stdout.length > 1 << 16, `${out.stdout.length} characters`);
    assert.equal(JSON.parse(out.stdout).models.length, 80);
  });
});
