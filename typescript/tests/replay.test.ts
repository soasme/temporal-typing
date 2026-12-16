/**
 * temporal-typing replay: counterexamples replayed on the examples, with bugs
 * planted in them, as tests/test_replay.py replays the Python ones. Each
 * report is what `tanny check --json` gives the planted example: its kind,
 * name and trace are Tanny 0.9.0's, and its steps the trace as IR values.
 */

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { load, toJson, type Value } from "../src/frontend/index.js";
import { fromItf, type Itf, replay, type Status, type Verdict } from "../src/replay.js";

const PACKAGE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const EXAMPLES = path.join(PACKAGE, "examples");
const CLI = path.join(PACKAGE, "dist", "src", "cli.js");
// traces tanny 0.12.0's `check --itf` wrote: die_hard's, and bounded_queue's with its `shape` planted to fail at head 1
const ITF = path.join(path.dirname(PACKAGE), "tests", "itf");

type Taken = [string | null, Record<string, Value>] | [string, Record<string, Value>, Record<string, Value>];

const DIE_HARD: Taken[] = [
  [null, { small: 0, big: 0 }],
  ["fillBig", { small: 0, big: 5 }],
  ["pourBigToSmall", { small: 3, big: 2 }],
  ["emptySmall", { small: 0, big: 2 }],
  ["pourBigToSmall", { small: 2, big: 0 }],
  ["fillBig", { small: 2, big: 5 }],
  ["pourBigToSmall", { small: 3, big: 4 }],
];

// the semaphore of capacity 3, acquired until none is left
const EMPTIED: Taken[] = [
  [null, { available: 3 }],
  ["acquire", { available: 2 }],
  ["acquire", { available: 1 }],
  ["acquire", { available: 0 }],
];

function fail(file: string, model: string, kind: string, name: string, taken: Taken[], trace: string[] = []): Verdict & { verdict: string } {
  const steps = taken.map((t) => ({ action: t[0], args: t.length === 3 ? t[1] : {}, state: t[t.length - 1] as Record<string, Value> }));
  return { file, model, verdict: "FAIL", kind, name, trace, steps };
}

/** A folder of its own, where each example is copied with a bug planted. */
function folder(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), "tt-replay-"));
}

function plant(dir: string, example: string, ...edits: [string, string][]): string {
  let text = fs.readFileSync(path.join(EXAMPLES, example), "utf8");
  for (const [old, now] of edits) {
    assert.ok(text.includes(old), old);
    text = text.replace(old, now);
  }
  const file = path.join(dir, example);
  fs.writeFileSync(file, text);
  return file;
}

async function outcome(verdict: Verdict, status: Status, detail: string): Promise<void> {
  const got = await replay(verdict);
  assert.deepEqual([got.status, got.detail], [status, detail]);
}

const example = (name: string): string => path.join(EXAMPLES, name);

describe("replay of a trace's version", () => {
  it("reads version 0, and a trace that names none is of version 0", async () => {
    for (const version of [{ temporal_trace: 0 }, {}])
      await outcome({ ...fail(example("die_hard.ts"), "implModel", "invariant", "notSolved", DIE_HARD), ...version }, "REPRODUCED", "invariant notSolved is false after step 7");
  });

  it("does not confirm a trace of another version", () =>
    outcome(
      { ...fail(example("die_hard.ts"), "implModel", "invariant", "notSolved", DIE_HARD), temporal_trace: 1 },
      "NOT CONFIRMED",
      "its trace is of version 1, and replay reads version 0",
    ));
});

describe("replay of invariants", () => {
  it("finds the invariant false in the last state", () =>
    outcome(fail(example("die_hard.ts"), "implModel", "invariant", "notSolved", DIE_HARD), "REPRODUCED", "invariant notSolved is false after step 7"));

  it("diverges where the code takes a step otherwise", () => {
    const file = plant(folder(), "die_hard.ts", ["const poured = Math.min(this.big, 3 - this.small);", "const poured = Math.min(this.big, 2 - this.small);"]);
    return outcome(
      fail(file, "implModel", "invariant", "notSolved", DIE_HARD),
      "DIVERGED",
      "at step 3, pourBigToSmall(): small is 2 where the checker has 3",
    );
  });

  it("does not replay an action with no body", () =>
    outcome(
      fail(example("die_hard.ts"), "specModel", "invariant", "notSolved", DIE_HARD),
      "NOT CONFIRMED",
      "fillBig is not an action with a body: its step is not replayed",
    ));

  it("evaluates the Where of a variable's type", () => {
    const file = plant(
      folder(),
      "die_hard.ts",
      ["  big: State<number> = 0;", "  big: State<NotFour> = 0;"],
      ['import { action, init, invariant, Model, prime, spec, type State } from "temporal-typing";', 'import { action, init, invariant, Model, prime, spec, type State, type Where } from "temporal-typing";\n\nconst notFour = (x: number) => x !== 4;\ntype NotFour = Where<number, typeof notFour>;'],
    );
    return outcome(fail(file, "implModel", "invariant", "big", DIE_HARD), "REPRODUCED", "invariant big is false after step 7");
  });

  it("takes ghosts from the checker and a guard from the code", async () => {
    const overdrawn: Taken[] = [
      [null, { balance: 0, ledger: { seq: [] } }],
      ["withdraw", { amount: 3 }, { balance: -3, ledger: { seq: [-3] } }],
    ];
    const file = plant(folder(), "bank_account.ts", ["  @requires((s: BankAccount, amount: Positive) => amount <= s.available)\n", ""]);
    await outcome(fail(file, "smallAccountModel", "invariant", "withinLimit", overdrawn), "REPRODUCED", "invariant withinLimit is false after step 2");
    await outcome(
      fail(example("bank_account.ts"), "smallAccountModel", "invariant", "withinLimit", overdrawn),
      "DIVERGED",
      "at step 2, withdraw(amount=3): its guard is false, where the checker takes the step",
    );
  });

  it("decodes model values, sets and maps, an empty map as tanny writes it", () => {
    const file = path.join(folder(), "votes.ts");
    fs.writeFileSync(
      file,
      `import { action, equal, init, invariant, Model, type ModelValue, modelValue, requires, spec, type State } from "temporal-typing";

type Voter = ModelValue<"Voter">;

@spec({
  init: init((s: Votes) => equal(s.voted, new Set()) && equal(s.tally, new Map())),
  oneEach: invariant((s: Votes) => s.voted.size === (s.tally.get("yes") ?? 0) + (s.tally.get("no") ?? 0)),
})
export class Votes {
  voted: State<ReadonlySet<Voter>> = new Set();
  tally: State<ReadonlyMap<string, number>> = new Map();

  @requires((s: Votes, v: Voter, _c: "yes" | "no") => !s.voted.has(v))
  @action()
  vote(v: Voter, c: "yes" | "no"): void {
    this.voted = new Set(this.voted).add(v);
    this.tally = new Map(this.tally).set(c, (this.tally.get(c) ?? 0) + (v === modelValue<Voter>("v2") ? 2 : 1));
  }
}

export const votesModel = new Model(Votes, { domains: { Voter: [modelValue<Voter>("v1"), modelValue<Voter>("v2")] }, checkDeadlock: false });
`,
    );
    const twice: Taken[] = [
      [null, { tally: { seq: [] }, voted: { set: [] } }],
      ["vote", { c: "yes", v: { model: ["Voter", "v2"] } }, { tally: { map: [["yes", 2]] }, voted: { set: [{ model: ["Voter", "v2"] }] } }],
    ];
    return outcome(fail(file, "votesModel", "invariant", "oneEach", twice), "REPRODUCED", "invariant oneEach is false after step 2");
  });
});

describe("replay of failures", () => {
  // an assert in pop's body, with pop's guard planted away
  it("finds an assertion thrown in the last state", () => {
    const file = plant(folder(), "bounded_queue.ts", ["  @requires((s: RingBuffer<T>) => s.size > 0)\n", ""]);
    return outcome(
      fail(file, "ringBufferModel", "assertion", "pop", [[null, { buf: { seq: [null, null, null] }, head: 0, size: 0 }]]),
      "REPRODUCED",
      "pop() throws AssertionError: assertion failed after step 1",
    );
  });

  const SOURCES = `import { action, init, Model, spec, type State } from "temporal-typing";

@spec({ init: init((s: Counter) => s.n === 0n) })
export class Counter {
  n: State<bigint> = 0n;

  @action()
  tick(): void {
    this.n = this.n + 1n + 0n / (2n - this.n);
  }
}

@spec({ init: init((s: Walk) => s.i === 0) })
export class Walk {
  xs: State<readonly number[]> = [1, 2];
  i: State<number> = 0;

  @action()
  step(): void {
    this.i = this.xs[this.i] as number;
  }
}

@spec({ init: init((s: Gate) => s.n === 0) })
export class Gate {
  n: State<number> = 0;

  @action()
  open(): void {
    if (this.n === 1) throw new Error("shut");
    this.n += 1;
  }
}

export const counterModel = new Model(Counter, { checkDeadlock: false });
export const walkModel = new Model(Walk, { checkDeadlock: false });
export const gateModel = new Model(Gate, { checkDeadlock: false });
`;
  const file = path.join(folder(), "failures.ts");
  fs.writeFileSync(file, SOURCES);

  it("finds a runtime failure JavaScript throws", () =>
    // a bigint divided by zero throws, as the checker fails
    outcome(
      fail(file, "counterModel", "runtime", "tick", [[null, { n: 0 }], ["tick", { n: 1 }], ["tick", { n: 2 }]]),
      "REPRODUCED",
      "tick() throws RangeError: Division by zero after step 3",
    ));

  it("does not confirm a runtime failure JavaScript does not throw", () =>
    outcome(
      fail(file, "walkModel", "runtime", "step", [[null, { xs: { seq: [1, 2] }, i: 0 }], ["step", { xs: { seq: [1, 2] }, i: 1 }], ["step", { xs: { seq: [1, 2] }, i: 2 }]]),
      "NOT CONFIRMED",
      "no call of step throws after step 3: JavaScript gives undefined for an index out of range and goes past the safe integers without throwing",
    ));

  it("takes a throw statement as a refusal, not a failure", async () => {
    const shut: Taken[] = [[null, { n: 1 }]];
    await outcome(fail(file, "gateModel", "assertion", "open", shut), "DIVERGED", "no call of open fails after step 1, where the checker says one does");
    await outcome(
      fail(file, "gateModel", "runtime", "open", shut),
      "NOT CONFIRMED",
      "no call of open throws after step 1: JavaScript gives undefined for an index out of range and goes past the safe integers without throwing",
    );
  });
});

describe("replay of deadlocks", () => {
  it("finds no action enabled", () => {
    const file = plant(folder(), "semaphore.ts", ["@requires((s: Semaphore) => s.available < s.capacity)", "@requires((s: Semaphore) => 0 < s.available && s.available < s.capacity)"]);
    return outcome(fail(file, "semaphoreModel", "deadlock", "", EMPTIED), "REPRODUCED", "no action is enabled after step 4");
  });

  it("diverges where an action is enabled", () =>
    outcome(
      fail(example("semaphore.ts"), "semaphoreModel", "deadlock", "", EMPTIED),
      "DIVERGED",
      "release() takes a step after step 4, where the checker says none can",
    ));
});

describe("replay of lassos", () => {
  const file = plant(folder(), "semaphore.ts", ["leadsTo(s.available === 0, s.available > 0)", "leadsTo(s.available === 0, s.available === s.capacity)"]);
  const lasso: Taken[] = [...EMPTIED, ["release", { available: 1 }]];

  it("takes the loop once", () =>
    outcome(
      fail(file, "semaphoreModel", "property", "progress", lasso, ["back to state 4"]),
      "REPRODUCED",
      "the loop from state 4 is taken once, acquire() closing it",
    ));

  it("diverges on a loop the code cannot close", () =>
    outcome(
      fail(file, "semaphoreModel", "property", "progress", lasso, ["back to state 1"]),
      "DIVERGED",
      "no action takes the state after step 5 back to state 1, where the checker loops",
    ));

  it("does not confirm a trace with no loop", () =>
    outcome(fail(file, "semaphoreModel", "property", "progress", lasso), "NOT CONFIRMED", "the trace gives no loop: its 5 steps are replayed"));
});

describe("replay of what only a checker evaluates", () => {
  it("does not confirm it", async () => {
    await outcome(
      fail(example("die_hard.ts"), "implModel", "action-invariant", "x", DIE_HARD),
      "NOT CONFIRMED",
      "the action-invariant failure is the checker's to confirm: its 7 steps are replayed",
    );
    await outcome(fail(example("contracts.ts"), "sqrtModel", "contract", "integerSqrt", [[null, {}]]), "NOT CONFIRMED", "a contract's failure is not replayed");
    await outcome(fail("examples/die_hard.py", "impl_model", "invariant", "not_solved", DIE_HARD), "NOT CONFIRMED", "examples/die_hard.py is not a TypeScript file");
    await outcome(fail(example("die_hard.ts"), "implModel", "invariant", "notSolved", []), "NOT CONFIRMED", "no counterexample's steps");
  });
});

describe("replay of an ITF trace", () => {
  const trace = (name: string): Itf => JSON.parse(fs.readFileSync(path.join(ITF, `${name}.itf.json`), "utf8")) as Itf;

  it("is a verdict of the trace's actions, picks and states, with no failure", () => {
    const verdict = fromItf(trace("bounded_queue.ringBufferModel"), "ringBufferModel");
    assert.deepEqual([verdict.file, verdict.kind, verdict.temporal_trace, verdict.steps?.length], ["typescript/examples/bounded_queue.ts", null, 0, 3]);
    assert.deepEqual(verdict.steps?.[1], { action: "push", args: { item: "e1" }, state: { buf: { seq: ["e1", null, null] }, head: 0, size: 1 } });
    assert.deepEqual(verdict.steps?.[2]?.args, {});
  });

  it("makes each ITF value an IR value", () => {
    const values = {
      n: { "#bigint": "-3" },
      big: { "#bigint": "9007199254740993" },
      t: { "#tup": [1, "a"] },
      s: { "#set": [] },
      m: { "#map": [[{ "#bigint": "1" }, [true]]] },
      o: { tag: "None", value: {} },
      v: { tag: "Busy", value: { "#bigint": "2" } },
    };
    const verdict = fromItf({ vars: [...Object.keys(values), "mbt::actionTaken"], states: [{ ...values, "mbt::actionTaken": "init" }] }, "m");
    assert.deepEqual(verdict.steps?.[0]?.state, {
      n: -3,
      big: 9007199254740993n,
      t: { tuple: [1, "a"] },
      s: { set: [] },
      m: { map: [[1, { seq: [true] }]] },
      o: null,
      v: { variant: ["Busy", [2]] },
    });
  });

  it("takes each step on the code", async () => {
    await replayed(fromItf(trace("die_hard.implModel"), "implModel"), example("die_hard.ts"), "REPRODUCED", "its 7 steps are taken");
    await replayed(fromItf(trace("bounded_queue.ringBufferModel"), "ringBufferModel"), example("bounded_queue.ts"), "REPRODUCED", "its 3 steps are taken");
  });

  it("names the first step the code takes otherwise", async () => {
    const dir = folder();
    const dieHard = plant(dir, "die_hard.ts", ["const poured = Math.min(this.big, 3 - this.small);", "const poured = Math.min(this.big, 2 - this.small);"]);
    await replayed(fromItf(trace("die_hard.implModel"), "implModel"), dieHard, "DIVERGED", "at step 3, pourBigToSmall(): big is 3 where the checker has 2");
    const queue = plant(dir, "bounded_queue.ts", ["buf[(this.head + this.size) % this.capacity] = item;", "buf[(this.head + this.size + 1) % this.capacity] = item;"]);
    await replayed(
      fromItf(trace("bounded_queue.ringBufferModel"), "ringBufferModel"),
      queue,
      "DIVERGED",
      "at step 2, push(item='e1'): buf is [ undefined, 'e1', undefined ] where the checker has [ 'e1', undefined, undefined ]",
    );
  });
});

async function replayed(verdict: Verdict, file: string, status: Status, detail: string): Promise<void> {
  const got = await replay(verdict, file);
  assert.deepEqual([got.status, got.detail], [status, detail]);
}

describe("temporal-typing replay", () => {
  const dir = folder();
  const report = (...verdicts: object[]): string => {
    const file = path.join(dir, "report.json");
    fs.writeFileSync(file, JSON.stringify({ schema_version: 1, verdicts, diagnostics: [], unread: [] }));
    return file;
  };
  const run = (...args: string[]) => spawnSync(process.execPath, [CLI, "replay", ...args], { cwd: PACKAGE, encoding: "utf8" });

  it("exits 0 when none diverged", () => {
    const r = run(
      report(
        fail("examples/die_hard.ts", "implModel", "invariant", "notSolved", DIE_HARD),
        fail("examples/die_hard.ts", "specModel", "invariant", "notSolved", DIE_HARD),
        { file: "examples/hour_clock.ts", model: "hourClockModel", verdict: "PASS" },
      ),
      EXAMPLES,
    );
    const lines = r.stdout.trimEnd().split("\n");
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.equal(lines[0], "REPRODUCED examples/die_hard.ts::implModel  invariant notSolved is false after step 7");
    assert.equal(lines.at(-1), "2 failures: 1 reproduced, 0 diverged, 1 not confirmed");
  });

  it("exits 1 when one diverged", () => {
    assert.equal(run(report(fail(example("semaphore.ts"), "semaphoreModel", "deadlock", "", EMPTIED))).status, 1);
  });

  it("--test writes a test of each counterexample replayed", () => {
    const overdrawn: Taken[] = [
      [null, { balance: 0, ledger: { seq: [] } }],
      ["withdraw", { amount: 3 }, { balance: -3, ledger: { seq: [-3] } }],
    ];
    const planted = plant(folder(), "bank_account.ts", ["  @requires((s: BankAccount, amount: Positive) => amount <= s.available)\n", ""]);
    // under the package, where `temporal-typing/replay` names it
    const tests = fs.mkdtempSync(path.join(PACKAGE, "dist", "tt-test-"));
    const out = path.join(tests, "counterexamples.test.js");
    const r = run(
      report(fail("bank_account.ts", "smallAccountModel", "invariant", "withinLimit", overdrawn), fail(example("die_hard.ts"), "specModel", "invariant", "notSolved", DIE_HARD)),
      planted,
      "--test",
      out,
    );
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.deepEqual(fs.readFileSync(out, "utf8").match(/^test\(.*$/gm), ['test("bank_account smallAccountModel fails invariant withinLimit", async () => {']);
    // a test runner of its own, not reporting to this one
    const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => k !== "NODE_TEST_CONTEXT"));
    const test = () => spawnSync(process.execPath, ["--test", out], { encoding: "utf8", env });
    const passed = test();
    assert.equal(passed.status, 0, passed.stdout); // the counterexample is in the code: the test passes
    fs.copyFileSync(example("bank_account.ts"), planted);
    assert.equal(test().status, 1); // the bug fixed, it fails
    fs.rmSync(tests, { recursive: true });
  });

  it("exits 2 on what is not a report", () => {
    const bad = path.join(dir, "bad.json");
    fs.writeFileSync(bad, "{}");
    assert.equal(run(bad).status, 2);
    assert.equal(run(path.join(dir, "missing.json")).status, 2);
  });
});

// with TANNY naming a tanny binary, a counterexample tanny finds is replayed
describe("replay of tanny's counterexample", () => {
  const tanny = process.env["TANNY"];
  it("is reproduced", { skip: tanny === undefined && "TANNY names no tanny binary" }, async () => {
    const dir = folder();
    const file = plant(dir, "semaphore.ts", ["@requires((s: Semaphore) => s.available < s.capacity)", "@requires((s: Semaphore) => 0 < s.available && s.available < s.capacity)"]);
    const ir = path.join(dir, "semaphore.json");
    fs.writeFileSync(ir, toJson(load([file])));
    const run = spawnSync(tanny as string, ["check", "--json", ir], { encoding: "utf8" });
    const verdict = (JSON.parse(run.stdout) as { verdicts: Verdict[] }).verdicts[0] as Verdict;
    assert.equal(verdict.kind, "deadlock", run.stdout);
    const got = await replay(verdict, file);
    assert.deepEqual([got.status, got.detail], ["REPRODUCED", "no action is enabled after step 4"]);
  });
});
