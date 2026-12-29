/** What the front-end makes of each TypeScript construct: its IR, or the diagnostic that refuses it. */

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { type Document, type Expr, load, type Stmt } from "../src/frontend/index.js";

const HEADER = `import * as tt from "temporal-typing";
import { action, init, invariant, Model, prime, spec, equal, forall, exists, range, requires, ensures, contract, type State, type Constant, type Pure, type Where, type ModelValue, modelValue, assert as check } from "temporal-typing";
`;

/** The document of one file holding `source`, after the header's imports. */
function read(source: string): Document {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tt-"));
  const file = path.join(dir, "m.ts");
  fs.writeFileSync(file, HEADER + source);
  return load([file]);
}

function codes(doc: Document): string[] {
  return doc.diagnostics.map((d) => d.code);
}

/** A spec of one variable `x` of `type`, an action whose body is `body`, and its model. */
function body(type: string, init: string, statements: string, extra = ""): Document {
  return read(`
@spec()
class S {
  x: State<${type}> = ${init};
  ${extra}
  @action()
  step(): void {
    ${statements}
  }
}
export const m = new Model(S);
`);
}

/** The statements of `step`. */
function stmts(doc: Document): Stmt[] {
  assert.deepEqual(doc.diagnostics, [], JSON.stringify(doc.diagnostics));
  const a = doc.specs[0]?.actions.find((x) => x.name === "step");
  assert.ok(a?.body);
  return a.body;
}

/** The value the body's first assignment of `x` writes. */
function written(doc: Document): Expr {
  const s = stmts(doc).find((x): x is Extract<Stmt, { k: "assign" }> => x.k === "assign" && "var" in x && x.var === "x");
  assert.ok(s, "no assignment of x");
  return s.value;
}

/** A refusal, by code and a fragment of its message. */
function refused(doc: Document, code: string, fragment = ""): void {
  const d = doc.diagnostics.find((x) => x.code === code);
  assert.ok(d, `no ${code} in ${JSON.stringify(doc.diagnostics)}`);
  assert.ok(d.message.includes(fragment), d.message);
}

describe("numbers", () => {
  it("number arithmetic keeps to the safe integers", () => {
    const e = written(body("number", "0", "this.x = this.x + 1;"));
    assert.equal(e.k, "op");
    assert.deepEqual(e.k === "op" && e.range, [-(2n ** 53n - 1n), 2n ** 53n - 1n]);
  });

  it("bigint arithmetic is unbounded", () => {
    const e = written(body("bigint", "0n", "this.x = this.x * 2n;"));
    assert.ok(e.k === "op" && e.range === undefined);
  });

  it("% is the remainder of truncation", () => {
    const e = written(body("number", "0", "this.x = this.x % 3;"));
    assert.ok(e.k === "op" && e.op === "int.rem_trunc");
  });

  it("/ of numbers is refused, and taken under Math.floor and Math.trunc", () => {
    refused(body("number", "0", "this.x = this.x / 2;"), "unsupported", "Math.floor");
    const f = written(body("number", "0", "this.x = Math.floor(this.x / 2);"));
    assert.ok(f.k === "op" && f.op === "int.div_floor");
    const t = written(body("number", "0", "this.x = Math.trunc(this.x / 2);"));
    assert.ok(t.k === "op" && t.op === "int.div_trunc");
  });

  it("/ of bigints truncates", () => {
    const e = written(body("bigint", "0n", "this.x = this.x / 2n;"));
    assert.ok(e.k === "op" && e.op === "int.div_trunc");
  });

  it("a fraction or an unsafe integer is refused", () => {
    refused(body("number", "0", "this.x = 1.5;"), "unsupported", "not an integer");
    refused(body("number", "0", "this.x = 9007199254740993;"), "unsupported", "not an integer");
  });

  it("++, --, += and friends write their variable", () => {
    for (const [stmt, op] of [
      ["this.x++;", "int.add"],
      ["--this.x;", "int.sub"],
      ["this.x += 2;", "int.add"],
      ["this.x *= 2;", "int.mul"],
      ["this.x **= 2;", "int.pow"],
      ["this.x %= 2;", "int.rem_trunc"],
    ] as const) {
      const e = written(body("number", "0", stmt));
      assert.ok(e.k === "op" && e.op === op, stmt);
    }
  });

  it("Math.min and Math.max of several fold", () => {
    const e = written(body("number", "0", "this.x = Math.max(this.x, 1, 2);"));
    assert.ok(e.k === "op" && e.op === "int.max" && e.args[0]?.k === "op");
  });

  it("a Math of the program's own is not JavaScript's", () => {
    refused(read(`const Math = { min: (a: number, _b: number) => a };
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = Math.min(this.x, 1); } }
export const m = new Model(S);`), "unsupported");
  });
});

describe("conditions", () => {
  it("a branch TypeScript knows is dead reads its variables as declared", () => {
    // tsc narrows x to never in the branch; the front-end lowers it as number
    const doc = body("number | undefined", "undefined", "this.x = undefined; if (this.x !== undefined) { this.x = this.x + 1; }");
    assert.equal(stmts(doc).length, 2);
    // where o is undefined, `o ?? 2` is never evaluated: tsc types it never
    const and = body("number | undefined", "undefined", "this.x = 1; const b = this.x === undefined && 3 !== (this.x ?? 2 + 1);");
    assert.equal(stmts(and).length, 2);
    const truth = body("number | undefined", "undefined", "this.x = 1; const b = this.x === undefined && ((this.x ?? 2) ? true : false);");
    assert.equal(stmts(truth).length, 2);
  });

  it("a number as a condition is a comparison with 0", () => {
    const [s] = stmts(body("number", "0", "if (this.x) this.x = 0;"));
    assert.ok(s?.k === "if" && s.cond.k === "op" && s.cond.op === "ne");
  });

  it("an array as a condition is refused: it is always true", () => {
    refused(body("number[]", "[]", "if (this.x) this.x = [];"), "unsupported", "always true");
  });

  it("an optional array as a condition is a test of undefined", () => {
    const [s] = stmts(body("number[] | undefined", "undefined", "if (this.x) this.x = undefined;"));
    assert.ok(s?.k === "if" && s.cond.k === "op" && s.cond.op === "ne");
  });

  it("&& and || of booleans only", () => {
    refused(body("number", "0", "this.x = this.x || 1;"), "unsupported", "conditional");
    const [s] = stmts(body("boolean", "false", "this.x = this.x && !this.x;"));
    assert.ok(s?.k === "assign" && s.value.k === "op" && s.value.op === "and");
  });

  it("== and != are refused", () => {
    refused(body("number", "0", "if (this.x == 1) this.x = 0;"), "unsupported", "===");
  });

  it("=== of arrays is refused, and equal compares them", () => {
    refused(body("number[]", "[]", "if (this.x === []) this.x = [];"), "unsupported", "equal(a, b)");
    const [s] = stmts(body("number[]", "[]", "if (equal(this.x, [])) this.x = [1];"));
    assert.ok(s?.k === "if" && s.cond.k === "op" && s.cond.op === "eq");
  });

  it("=== undefined of anything is identity", () => {
    const [s] = stmts(body("number[] | undefined", "undefined", "if (this.x === undefined) this.x = [];"));
    assert.ok(s?.k === "if");
  });

  it("?? and ! test undefined", () => {
    const e = written(body("number | undefined", "undefined", "this.x = this.x ?? 1;"));
    assert.equal(e.k, "let");
    const f = written(body("number", "0", "this.x = this.m.get(1)!;", "m: State<Map<number, number>> = new Map([[1, 2]]);"));
    assert.ok(f.k === "op" && f.op === "map.get");
  });

  it("null is refused", () => {
    refused(body("number | null", "null", "this.x = 1;"), "unsupported", "null");
  });
});

describe("arrays, sets and maps", () => {
  it("indexing reads by position, and fails out of range", () => {
    const e = written(body("number", "0", "this.x = this.xs[0]!;", "xs: State<number[]> = [1];"));
    assert.equal(e.k, "let");
  });

  it("push, pop and shift change a variable", () => {
    const [p] = stmts(body("number[]", "[]", "this.x.push(1, 2);"));
    assert.ok(p?.k === "assign" && p.value.k === "op" && p.value.op === "seq.append");
    const [q] = stmts(body("number[]", "[]", "this.x.pop();"));
    assert.ok(q?.k === "assign" && q.value.k === "if", "pop of an empty array changes nothing");
  });

  it("array methods with an index go over the enumeration", () => {
    const e = written(body("number[]", "[]", "this.x = this.x.map((v, i) => v + i);"));
    assert.ok(e.k === "op" && e.op === "seq.map" && e.args[0]?.k === "op" && e.args[0].op === "seq.enumerate");
  });

  it("sort takes an ascending comparator", () => {
    refused(body("number[]", "[]", "this.x.sort();"), "unsupported", "strings");
    const [s] = stmts(body("number[]", "[]", "this.x.sort((a, b) => a - b);"));
    assert.ok(s?.k === "assign" && s.value.k === "op" && s.value.op === "seq.sort");
  });

  it("a spread is a concatenation", () => {
    const e = written(body("number[]", "[]", "this.x = [0, ...this.x, 1];"));
    assert.ok(e.k === "op" && e.op === "seq.concat");
  });

  it("a set's methods are the set operators", () => {
    const e = written(body("Set<number>", "new Set()", "this.x = this.x.union(new Set([1]));"));
    assert.ok(e.k === "op" && e.op === "set.union");
  });

  it("a set of arrays is refused: Set compares them by reference", () => {
    refused(body("Set<number[]>", "new Set()", ""), "unsupported", "by reference");
  });

  it("iterating a Set or Map is refused: it shows insertion order", () => {
    refused(body("number", "0", "for (const v of this.s) this.x += v;", "s: State<Set<number>> = new Set();"), "unsupported", "insertions");
    refused(body("number[]", "[]", "this.x = [...this.s];", "s: State<Set<number>> = new Set();"), "unsupported", "insertions");
  });

  it("a Map from a set's spread is map.from_set", () => {
    const e = written(body("Map<number, number>", "new Map()", "this.x = new Map([...this.s].map((k) => [k, 0]));", "s: State<Set<number>> = new Set([1]);"));
    assert.ok(e.k === "op" && e.op === "map.from_set");
  });

  it("new Map(m).set(k, v) is map.put; m.get(k) is undefined where k is not a key", () => {
    const e = written(body("Map<number, number>", "new Map()", "this.x = new Map(this.x).set(1, 2);"));
    assert.ok(e.k === "op" && e.op === "map.put");
    const g = written(body("number | undefined", "undefined", "this.x = this.m.get(1);", "m: State<Map<number, number>> = new Map();"));
    assert.ok(g.k === "op" && g.op === "map.get_or");
  });

  it("a change in place in an expression is refused", () => {
    refused(body("number", "0", "this.x = this.xs.push(1);", "xs: State<number[]> = [];"), "unsupported", "statement");
  });
});

describe("aliasing", () => {
  it("a variable assigned another's array is refused", () => {
    refused(body("number[]", "[]", "this.x = this.y;", "y: State<number[]> = [];"), "unsupported", "copy");
  });

  it("a local copy changes in place, and is then assigned", () => {
    const s = stmts(body("number[]", "[]", "const ys = [...this.x]; ys.push(1); this.x = ys;"));
    assert.equal(s.length, 3);
  });

  it("a local that shares the state is not changed in place", () => {
    refused(body("number[]", "[]", "const ys = this.x; ys.push(1);"), "unsupported", "share");
  });

  it("the state is not changed in place while a local shares it", () => {
    refused(body("number[]", "[]", "const ys = this.x; this.x.push(1); this.n = ys.length;", "n: State<number> = 0;"), "unsupported", "shares");
  });

  it("a local given to the state is not changed after", () => {
    refused(body("number[]", "[]", "const ys = [1]; this.x = ys; ys.push(2);"), "unsupported", "share");
  });
});

describe("statements", () => {
  it("a for ... of over an array is a for", () => {
    const [s] = stmts(body("number", "0", "for (const v of this.xs) this.x += v;", "xs: State<number[]> = [];"));
    assert.equal(s?.k, "for");
  });

  it("a for (;;) is a while", () => {
    const s = stmts(body("number", "0", "for (let i = 0; i < 3; i++) this.x += i;"));
    assert.equal(s.at(-1)?.k, "while");
  });

  it("continue in a for (;;) is refused: it would skip the update", () => {
    refused(body("number", "0", "for (let i = 0; i < 3; i++) { if (i === 1) continue; this.x += i; }"), "unsupported", "continue");
  });

  it("a throw before a change refuses the step; after one it is refused", () => {
    const [s] = stmts(body("number", "0", "if (this.x > 3) throw new Error('full'); this.x += 1;"));
    assert.ok(s?.k === "if" && s.then[0]?.k === "refuse");
    refused(body("number", "0", "this.x += 1; if (this.x > 3) throw new Error('full');"), "unsupported", "throw before");
  });

  it("assert is an obligation", () => {
    const [s] = stmts(body("number", "0", "check(this.x >= 0);"));
    assert.equal(s?.k, "assert");
  });

  it("an expression thrown away is refused", () => {
    refused(body("number", "0", "this.x + 1;"), "unsupported", "thrown away");
  });

  it("a destructuring of a tuple reads its fields", () => {
    const s = stmts(body("number", "0", "const [a, b] = this.p; this.x = a + b;", "p: State<[number, number]> = [1, 2];"));
    assert.equal(s.length, 4);
  });
});

describe("specifications", () => {
  it("a default is an initial value; an init clause that mentions a variable replaces it", () => {
    const doc = read(`
@spec({ start: init((s: S) => s.y === 2) })
class S { x: State<number> = 0; y: State<number> = 5; @action() step(): void { this.x = 1; } }
export const m = new Model(S);`);
    assert.deepEqual(doc.diagnostics, []);
    assert.equal(doc.specs[0]?.init.length, 2);
  });

  it("a variable with no initial value is reported", () => {
    refused(read(`@spec() class S { x!: State<number>; @action() step(): void { this.x = 1; } }
export const m = new Model(S);`), "no-init");
  });

  it("a prime in an invariant is above its level", () => {
    refused(read(`@spec({ bad: invariant((s: S) => prime(s.x) === s.x) })
class S { x: State<number> = 0; @action() step(): void { this.x = 1; } }
export const m = new Model(S);`), "level-error");
  });

  it("an action field has no body; its predicate is the transition", () => {
    const doc = read(`@spec() abstract class S { x: State<number> = 0; @action((s: S, n: number) => prime(s.x) === n) set!: (n: number) => void; }
export const m = new Model(S, { domains: { number: [1, 2] } });`);
    assert.deepEqual(doc.diagnostics, []);
    assert.equal(doc.specs[0]?.actions[0]?.body, null);
    assert.deepEqual(doc.models[0]?.domains, [["S.set.n", [1, 2]]]);
  });

  it("a constructor's parameter property is a field", () => {
    const doc = read(`@spec() class S { x: State<number> = 0; constructor(readonly n: Constant<number>) {} @action() step(): void { this.x = this.n; } }
export const m = new Model(S, { constants: { n: 3 } });`);
    assert.deepEqual(doc.diagnostics, []);
    assert.deepEqual(doc.models[0]?.constants, [["n", 3]]);
  });

  it("a method that changes the state without @action is reported", () => {
    refused(read(`@spec() class S { x: State<number> = 0; @action() step(): void { this.x = 1; } reset(): void { this.x = 0; } }
export const m = new Model(S);`), "unannotated-mutator");
  });

  it("a Pure getter and method are operators", () => {
    const doc = read(`@spec({ ok: invariant((s: S) => s.double >= 0 && s.plus(1) > 0) })
class S { x: State<number> = 0;
  get double(): Pure<number> { return this.x * 2; }
  plus(n: number): Pure<number> { return this.x + n; }
  @action() step(): void { this.x = 1; } }
export const m = new Model(S);`);
    assert.deepEqual(doc.diagnostics, []);
    assert.deepEqual(doc.specs[0]?.operators.map((o) => o.name), ["double", "plus"]);
  });

  it("an inherited spec keeps its base's clauses and variables", () => {
    const doc = read(`@spec({ small: invariant((s: A) => s.x < 5) })
class A { x: State<number> = 0; @action() step(): void { this.x = 1; } }
@spec() class B extends A { @action() step(): void { this.x = 2; } }
export const m = new Model(B);`);
    assert.deepEqual(doc.diagnostics, []);
    const b = doc.specs.find((s) => s.name === "B");
    assert.deepEqual(b?.clauses.map((c) => c.name), ["small"]);
  });
});

describe("models", () => {
  it("a missing domain is reported", () => {
    refused(read(`@spec() abstract class S { x: State<number> = 0; @action((s: S, n: number) => prime(s.x) === n) set!: (n: number) => void; }
export const m = new Model(S);`), "missing-domain");
  });

  it("a constant without a value is reported", () => {
    refused(read(`@spec() class S { n!: Constant<number>; x: State<number> = 0; @action() step(): void { this.x = this.n; } }
export const m = new Model(S);`), "unbound-constant");
  });

  it("a domain no parameter has is a warning", () => {
    const doc = read(`@spec() class S { x: State<number> = 0; @action() step(): void { this.x = 1; } }
export const m = new Model(S, { domains: { number: [1] } });`);
    assert.deepEqual(codes(doc), ["unused-domain"]);
    assert.equal(doc.diagnostics[0]?.severity, "warning");
  });

  it("model values are values of their sort", () => {
    const doc = read(`type P = ModelValue<"P">;
@spec() abstract class S { x: State<P | undefined> = undefined; @action((s: S, p: P) => prime(s.x) === p) set!: (p: P) => void; }
export const m = new Model(S, { domains: { P: [modelValue<P>("a"), modelValue<P>("b")] } });`);
    assert.deepEqual(doc.diagnostics, []);
    assert.deepEqual(doc.models[0]?.domains[0]?.[1], [{ model: ["P", "a"] }, { model: ["P", "b"] }]);
  });

  it("a literal union is its own domain", () => {
    const doc = read(`@spec() abstract class S { x: State<string> = ""; @action((s: S, c: "a" | "b") => prime(s.x) === c) set!: (c: "a" | "b") => void; }
export const m = new Model(S);`);
    assert.deepEqual(doc.diagnostics, []);
    assert.deepEqual(doc.models[0]?.domains[0]?.[1], ["a", "b"]);
  });

  it("a type error is a syntax-error of no unit, and refuses the file's models", () => {
    const doc = read(`@spec() class S { x: State<number> = "no"; @action() step(): void { this.x = 1; } }
export const m = new Model(S);`);
    refused(doc, "syntax-error", "TS2322");
    assert.ok((doc.models[0]?.diagnostics.length ?? 0) > 0);
  });
});

describe("contracts", () => {
  it("a contract's clauses bind its parameters by position", () => {
    const doc = read(`export const f = contract({ requires: [(a: number) => a > 0], ensures: [(r: number, a: number) => r > a] }, function f(a: number): number { return a + 1; });
export const m = new Model(f, { domains: { number: [1, 2] } });`);
    assert.deepEqual(doc.diagnostics, []);
    const f = doc.functions[0];
    assert.equal(f?.requires.length, 1);
    assert.deepEqual(doc.models[0]?.domains, [["f.a", [1, 2]]]);
  });

  it("a function a body calls is read once", () => {
    const doc = read(`function inc(n: number): number { return n + 1; }
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = inc(inc(this.x)); } }
export const m = new Model(S);`);
    assert.deepEqual(doc.diagnostics, []);
    assert.deepEqual(doc.functions.map((f) => f.name), ["inc"]);
  });

  it("a contract a body calls is applied by its qualified name", () => {
    const doc = read(`export const inc = contract({ ensures: [(r: number, n: number) => r > n] }, function inc(n: number): number { return n + 1; });
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = inc(this.x); } }
export const m = new Model(S);`);
    assert.deepEqual(written(doc), { k: "apply", function: "m.inc", args: [{ k: "var", name: "x" }] });
    assert.deepEqual(doc.functions.map((f) => f.name), ["inc"]);
  });

  it("byContract gives each contract the domains of its parameters and its result", () => {
    const doc = read(`export const inc = contract({ ensures: [(r: number, n: number) => r > n] }, function inc(n: number): number { return n + 1; });
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = inc(this.x); } }
export const m = new Model(S, { domains: { number: [0, 1] }, byContract: [inc] });`);
    assert.deepEqual(doc.diagnostics, []);
    assert.deepEqual(doc.models[0]?.by_contract, [{ function: "m.inc", domains: [["n", [0, 1]], ["return", [0, 1]]] }]);
  });

  it("byContract names contracts, each once", () => {
    const spec = `export const inc = contract({ ensures: [(r: number, n: number) => r > n] }, function inc(n: number): number { return n + 1; });
function dec(n: number): number { return n - 1; }
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = inc(this.x); } }`;
    refused(read(`${spec}\nexport const m = new Model(S, { domains: { number: [0, 1] }, byContract: [inc, inc] });`), "duplicate-clause");
    refused(read(`${spec}\nexport const m = new Model(S, { domains: { number: [0, 1] }, byContract: [dec] });`), "bad-model");
    refused(read(`${spec}\nexport const m = new Model(S, { byContract: [inc] });`), "missing-domain");
    refused(read(`${spec}\nexport const m = new Model(inc, { domains: { number: [0, 1] }, byContract: [inc] });`), "bad-model");
  });

  it("an opaque contract's body is not read, and a model of one is refused", () => {
    const doc = read(`export const roll = contract({ ensures: [(r: number) => 1 <= r && r <= 6], opaque: true }, function roll(): number { try { return Math.random(); } finally { } });
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = roll(); } }
export const m = new Model(S, { domains: { number: [1, 2] } });`);
    assert.deepEqual(doc.diagnostics, []);
    assert.equal(doc.functions[0]?.body, null);
    assert.equal(doc.functions[0]?.opaque, true);
    assert.deepEqual(doc.models[0]?.by_contract, [{ function: "m.roll", domains: [["return", [1, 2]]] }]);
    const opaque = `export const roll = contract({ ensures: [(r: number) => r > 0], opaque: true }, function roll(): number { return 1; });`;
    refused(read(`${opaque}\nexport const m = new Model(roll);`), "bad-model", "opaque");
    refused(read(`${opaque}\nexport const m = new Model(roll, { domains: { number: [1] } });`), "bad-model", "opaque");
    refused(read(`export const roll = contract({ opaque: 1 }, function roll(): number { return 1; });`), "bad-clause");
  });

  it("an opaque function is called only from an action's body", () => {
    const opaque = `export const roll = contract({ ensures: [(r: number) => r > 0], opaque: true }, function roll(): number { return 1; });`;
    refused(read(`${opaque}
@spec({ i: invariant((s: S) => s.x !== roll()) }) class S { x: State<number> = 0; @action() step(): void { this.x = 1; } }
export const m = new Model(S);`), "unsupported", "opaque");
    refused(read(`${opaque}
@spec() class S { x: State<number> = 0; get r(): Pure<number> { return roll(); } @action() step(): void { this.x = 1; } }
export const m = new Model(S);`), "unsupported", "opaque");
    refused(read(`${opaque}
function twice(): number { return roll() * 2; }
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = twice(); } }
export const m = new Model(S);`), "unsupported", "opaque");
    refused(read(`${opaque}
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = 1; } }
export const m = new Model(S, { domains: { number: [1] }, byContract: [roll] });`), "bad-model", "opaque");
  });

  it("a throw in a function is refused", () => {
    refused(read(`function f(n: number): number { if (n < 0) throw new Error(); return n; }
@spec() class S { x: State<number> = 0; @action() step(): void { this.x = f(this.x); } }
export const m = new Model(S);`), "unsupported", "action's body");
  });
});

describe("what runs when a module is imported", () => {
  /** A counter that holds `small` as the front-end reads it, with `from` replaced by `to`: code that, run, breaks it. */
  const counter = (from = "", to = ""): Document => {
    const source = `function skip(this: Counter): void { this.n += 5; }
function patch<T>(c: T, _context: unknown): T { return c; }
@spec({ small: invariant((s: Counter) => s.n <= 2) })
class Counter { n: State<number> = 0; @action() inc(): void { if (this.n < 2) this.n += 1; } }
export const m = new Model(Counter);
`;
    assert.ok(source.includes(from), from);
    return read(source.replace(from, to));
  };

  it("a definition, an import and a name bound are read", () => {
    assert.deepEqual(codes(counter("export const m", "type T = number;\nlet k: T = 0;\nk += 1;\nexport const m")), []);
  });

  it("a decorator of an action, which may replace it, is refused", () => {
    const doc = counter("@action() inc", "@patch @action() inc");
    refused(doc, "unsupported", "a decorator may replace inc");
    assert.ok((doc.models[0]?.diagnostics.length ?? 0) > 0);
  });

  it("a decorator of a class is refused", () => {
    refused(counter("@spec(", "@patch @spec("), "unsupported", "a decorator may replace Counter");
  });

  it("an assignment to the class or its prototype, as Counter.prototype.inc = f, is refused", () => {
    refused(counter("export const m", "Counter.prototype.inc = skip;\nexport const m"), "unsupported", "an assignment to what is not a name");
  });

  it("a call at the top of a module, as Object.defineProperty, is refused", () => {
    refused(counter("export const m", `Object.defineProperty(Counter.prototype, "inc", { value: skip });\nexport const m`), "unsupported", "a statement that calls");
  });

  it("a statement at the top of a module other than a definition is refused", () => {
    refused(counter("export const m", "if (Counter.name) Counter.prototype.inc = skip;\nexport const m"), "unsupported", "a statement that is not a definition");
  });

  it("a static block is refused", () => {
    refused(counter("n: State<number> = 0;", "n: State<number> = 0; static { Counter.prototype.inc = skip; }"), "unsupported", "a static block in Counter");
  });
});

describe("a value held twice", () => {
  // JavaScript shares each of these; the IR would copy it
  const cases: [string, string][] = [
    ["a local alias", "const a: number[] = []; const b = a; a.push(1); this.x = [...b];"],
    ["a variable pushed into an array", "const g: number[][] = []; g.push(this.x); this.x.push(1);"],
    ["a variable in an array literal", "const g = [this.x]; this.x.push(1);"],
    ["a local alias of a variable, stored", "const old = this.x; const g = [old]; this.x = [g.length];"],
    ["a local stored, then changed", "const a: number[] = []; const g = [a]; a.push(1); this.x = [...g[0]!];"],
    ["a local changed, then shared on a loop's later turn", "const a: number[] = []; let b: number[] = []; for (const i of [1, 2]) { a.push(i); b = a; } this.x = [...b];"],
    ["an array the loop iterates over", "for (const v of this.x) this.x.push(v);"],
    ["a local the loop iterates over", "const a = [1]; for (const v of a) a.push(v); this.x = [...a];"],
  ];
  for (const [name, statements] of cases) {
    it(`refuses ${name}`, () => refused(body("number[]", "[]", statements), "unsupported"));
  }

  it("reads a copy held twice", () => {
    stmts(body("number[]", "[]", "const g = [[...this.x]]; this.x.push(g.length);"));
    stmts(body("number[]", "[]", "for (const v of [...this.x]) this.x.push(v);"));
  });
});
