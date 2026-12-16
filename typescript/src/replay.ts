/**
 * Replay a counterexample a checker found on the code itself: TypeScript's
 * `python -m temporal_typing replay` (src/temporal_typing/replay.py), with
 * the same steps, statuses and kinds confirmed.
 *
 * `tanny check --json` gives each FAIL's steps as Temporal IR values
 * (docs/ir.md §2). `replay` reads the model's file with the front-end, for
 * the specification's fields, parameters and domains, and loads it as Node
 * runs it, compiled by TypeScript, with `temporal-typing` this package. It
 * makes the class's object in the first state, calls each action's method
 * with the step's arguments, and compares the object with the checker's state
 * after each step. Then it confirms the failure where JavaScript can:
 *
 * - `invariant`: the invariant, or the `Where` of the variable it names, is
 *   false in the last state.
 * - `assertion`: the failing action's `assert` throws in the last state with
 *   some argument of its domain whose guard holds.
 * - `runtime`: the failing action throws there, not by a `throw` statement,
 *   which is a refusal, the step not taken. JavaScript gives `undefined` for
 *   an index out of range and goes past the safe integers without throwing,
 *   so where no call throws, the failure is NOT CONFIRMED.
 * - `deadlock`: no action, with any argument of its domain, can take a step
 *   in the last state: its guard is false or its body throws.
 * - `property`: some action takes the last state back to the state the
 *   lasso's loop starts from.
 *
 * Every other kind is replayed and NOT CONFIRMED. `fromItf` makes a verdict
 * of an ITF trace, as `tanny check --itf` writes it, which names no failure:
 * its steps are taken and compared, and nothing is confirmed. A guard is the action's
 * `@requires`, kept in the class's decorator metadata (runtime.ts), and its
 * parameters' `Where`, of which the front-end's IR is evaluated. The object is
 * made with `Object.create`, never the constructor. A ghost variable is the
 * specification's: set to the checker's value before each step, not compared.
 */

import * as fs from "node:fs";
import * as nodeModule from "node:module";
import * as nodePath from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { inspect } from "node:util";

import ts from "typescript";

import { type Action, type Document, type Expr, type Field, load, type Model as ModelIR, type Spec, type Type, type Value } from "./frontend/index.js";
import { equal, Model } from "./index.js";
import { AssertionError, CLAUSES, PrimitiveError, REQUIRES } from "./runtime.js";

export type Status = "REPRODUCED" | "DIVERGED" | "NOT CONFIRMED";

/** The version of the trace (docs/ir.md §10) replay reads. */
const TRACE = 0;

/** What replaying one FAIL gave: its status, and what was seen. */
export interface Outcome {
  file: string;
  model: string;
  status: Status;
  detail: string;
}

export function show(o: Outcome): string {
  return `${o.status} ${o.file}::${o.model}  ${o.detail}`;
}

/** A step of a counterexample: its action and arguments, none for the first, and the state after it. */
export interface Step {
  action: string | null;
  args: Record<string, Value>;
  state: Record<string, Value>;
}

/** A FAIL as `tanny check --json` writes it, or a trace, whose kind is null. */
export interface Verdict {
  file: string;
  model: string;
  kind: string | null;
  name: string | null;
  trace?: string[];
  temporal_trace?: number;
  steps?: Step[];
}

class Stop extends Error {
  constructor(
    readonly status: Status,
    message: string,
  ) {
    super(message);
  }
}
const diverged = (message: string): Stop => new Stop("DIVERGED", message);
const notConfirmed = (message: string): Stop => new Stop("NOT CONFIRMED", message);

/** Replay `verdict` on the model in `path`, the verdict's `file` when omitted. */
export async function replay(verdict: Verdict, path: string = verdict.file): Promise<Outcome> {
  const { file, model: name } = verdict;
  try {
    const version = verdict.temporal_trace ?? TRACE;
    if (version !== TRACE) throw notConfirmed(`its trace is of version ${version}, and replay reads version ${TRACE}`);
    const [model, spec] = read(path, name);
    hook();
    const module = (await import(pathToFileURL(nodePath.resolve(path)).href).catch((e: unknown) => {
      throw notConfirmed(`${path} throws ${thrown(e)} when imported`);
    })) as Record<string, unknown>;
    const runtime = module[name];
    if (!(runtime instanceof Model)) throw notConfirmed(`${name} is not a Model when its module runs`);
    return { file, model: name, status: "REPRODUCED", detail: new Replay(model, spec, runtime).run(verdict) };
  } catch (e) {
    if (e instanceof Stop) return { file, model: name, status: e.status, detail: e.message };
    throw e;
  }
}

/** An ITF trace (Apalache's ADR-015), as `tanny check --itf` writes it. */
export interface Itf {
  "#meta"?: { source?: string };
  vars: string[];
  states: Record<string, unknown>[];
}

/**
 * The ITF trace `trace` of `model`, as a verdict `replay` takes the steps of.
 * Each state's `mbt::actionTaken` is its step's action, `init` the first's,
 * and its `mbt::nondetPicks` that are `Some` the arguments. The verdict's file
 * is the trace's `source`; its trace is of the version replay reads
 * (docs/ir.md §10). It names no failure.
 */
export function fromItf(trace: Itf, model: string): Verdict {
  const vars = trace.vars.filter((v) => !v.startsWith("mbt::"));
  const steps = trace.states.map((state) => {
    const action = state["mbt::actionTaken"];
    const picks = Object.entries((state["mbt::nondetPicks"] ?? {}) as Record<string, { tag: string; value: unknown }>);
    return {
      action: typeof action === "string" && action !== "init" ? action : null,
      args: Object.fromEntries(picks.filter(([, p]) => p.tag === "Some").map(([k, p]) => [k, ir(p.value)])),
      state: Object.fromEntries(vars.filter((v) => v in state).map((v) => [v, ir(state[v])])),
    };
  });
  return { file: trace["#meta"]?.source ?? "", model, kind: null, name: null, temporal_trace: TRACE, steps };
}

/** An ITF value as the IR value (docs/ir.md §2) it is; a model value is its name, as JavaScript has it. */
function ir(v: unknown): Value {
  if (Array.isArray(v)) return { seq: v.map(ir) };
  if (typeof v !== "object" || v === null) return v as Value;
  const o = v as Record<string, unknown>;
  const all = (xs: unknown) => (xs as unknown[]).map(ir);
  if ("#bigint" in o) {
    const n = BigInt(o["#bigint"] as string);
    return Number.isSafeInteger(Number(n)) ? Number(n) : n;
  }
  if ("#tup" in o) return { tuple: all(o["#tup"]) };
  if ("#set" in o) return { set: all(o["#set"]) };
  if ("#map" in o) return { map: (o["#map"] as [unknown, unknown][]).map(([a, b]) => [ir(a), ir(b)]) };
  if (o["tag"] === "None") return null;
  const value = o["value"];
  const empty = typeof value === "object" && value !== null && Object.keys(value).length === 0;
  return { variant: [String(o["tag"]), empty ? [] : [ir(value)]] };
}

/** The model `name` of `path` and its specification, as the front-end reads them. */
function read(path: string, name: string): [ModelIR, Spec] {
  if (!/\.(c|m)?ts$/.test(path)) throw notConfirmed(`${path} is not a TypeScript file`);
  const doc: Document = load([path]);
  const model = doc.models.find((m) => m.name === name && nodePath.resolve(doc.files[m.at[0]] ?? "") === nodePath.resolve(path));
  if (model === undefined) throw notConfirmed(`no model ${name} in ${path}`);
  const error = model.diagnostics.map((i) => doc.diagnostics[i]).find((d) => d?.severity === "error");
  if (error !== undefined) throw notConfirmed(`the front-end refuses it: ${error.message}`);
  const spec = doc.specs.find((s) => s.qualname === model.spec);
  if (spec === undefined) throw notConfirmed("a contract's failure is not replayed");
  return [model, spec];
}

// ---------------------------------------------------------------------------
// Loading the user's TypeScript as Node runs it
// ---------------------------------------------------------------------------

const REFUSED = Symbol.for("temporal-typing.refused");
/** `Symbol.metadata`, which TypeScript's decorators fill where the runtime defines it. */
const METADATA = (Symbol as { metadata?: symbol }).metadata ?? Symbol.for("Symbol.metadata");
const refusals = new WeakSet<object>();

/** Whether a `throw` statement of the code threw `e`: the call refused, and the step is not taken. */
function refused(e: unknown): boolean {
  return (typeof e !== "object" && typeof e !== "function") || e === null || refusals.has(e);
}

let hooked = false;

/**
 * Load `.ts` files compiled by TypeScript, each `throw` statement marking what
 * it throws a refusal; `./x.js` is `./x.ts` where only that is; and
 * `temporal-typing` is this package, whose decorators keep their predicates
 * in the metadata `Symbol.metadata` now names.
 */
/** Why replay cannot run on this Node, or undefined where it can: it
 * loads the user's code through module.registerHooks, new in Node 22.15. */
export function unreplayable(): string | undefined {
  if (typeof nodeModule.registerHooks === "function") return undefined;
  return `replay needs Node 22.15 or later, for module.registerHooks; this is Node ${process.versions.node}`;
}

function hook(): void {
  if (hooked) return;
  const why = unreplayable();
  if (why !== undefined) throw new Error(why);
  hooked = true;
  (Symbol as { metadata?: symbol }).metadata ??= METADATA;
  (globalThis as Record<symbol, unknown>)[REFUSED] = (e: unknown) => {
    if ((typeof e === "object" && e !== null) || typeof e === "function") refusals.add(e);
    return e;
  };
  const self = new URL("./index.js", import.meta.url).href;
  nodeModule.registerHooks({
    resolve(specifier, context, next) {
      if (specifier === "temporal-typing") return { url: self, shortCircuit: true };
      try {
        return next(specifier, context);
      } catch (e) {
        if (!/^\.\.?\//.test(specifier) || !/\.(c|m)?js$/.test(specifier)) throw e;
        return next(specifier.replace(/js$/, "ts"), context);
      }
    },
    load(url, context, next) {
      if (!url.startsWith("file:") || !/\.(c|m)?ts$/.test(new URL(url).pathname)) return next(url, context);
      const fileName = fileURLToPath(url);
      const out = ts.transpileModule(fs.readFileSync(fileName, "utf8"), {
        fileName,
        compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2024 },
        transformers: { before: [markThrows] },
      });
      return { format: "module", source: out.outputText, shortCircuit: true };
    },
  });
}

/** `throw e` as `throw globalThis[Symbol.for("temporal-typing.refused")](e)`, which marks `e` a refusal. */
const markThrows: ts.TransformerFactory<ts.SourceFile> = (context) => (file) => {
  const f = context.factory;
  const mark = f.createElementAccessExpression(
    f.createIdentifier("globalThis"),
    f.createCallExpression(f.createPropertyAccessExpression(f.createIdentifier("Symbol"), "for"), undefined, [f.createStringLiteral(REFUSED.description as string)]),
  );
  const visit = (node: ts.Node): ts.Node => {
    const visited = ts.visitEachChild(node, visit, context);
    return ts.isThrowStatement(visited) ? f.updateThrowStatement(visited, f.createCallExpression(mark, undefined, [visited.expression])) : visited;
  };
  return ts.visitNode(file, visit) as ts.SourceFile;
};

// ---------------------------------------------------------------------------
// The replay
// ---------------------------------------------------------------------------

type State = Record<string, unknown>;
type Args = unknown[];

class Replay {
  private readonly cls: { prototype: object };
  private readonly fields: Map<string, Field>;

  constructor(
    private readonly model: ModelIR,
    private readonly spec: Spec,
    private readonly runtime: Model,
  ) {
    this.cls = runtime.spec as { prototype: object };
    this.fields = new Map([...spec.constants, ...spec.variables].map((f) => [f.name, f]));
  }

  // -- the steps ------------------------------------------------------------

  run(verdict: Verdict): string {
    const steps = verdict.steps ?? [];
    const first = steps[0];
    if (first === undefined) throw notConfirmed("no counterexample's steps");
    const s = this.first(first.state);
    for (let n = 1; n < steps.length; n++) this.take(s, n + 1, (steps[n - 1] as Step).state, steps[n] as Step);
    const name = verdict.name ?? "";
    const last = steps.length;
    switch (verdict.kind) {
      case "invariant":
        return this.invariant(s, name, last);
      case "runtime":
      case "assertion":
        return this.failure(s, name, verdict.kind, last);
      case "deadlock":
        return this.deadlock(s, last);
      case "property":
        return this.lasso(s, verdict, steps.map((step) => step.state));
      case null:
        return `its ${last} steps are taken`;
      default:
        throw notConfirmed(`the ${verdict.kind} failure is the checker's to confirm: its ${last} steps are replayed`);
    }
  }

  first(state: Record<string, Value>): State {
    const s = Object.create(this.cls.prototype) as State;
    const given = this.runtime.options.constants ?? {};
    for (const c of this.spec.constants) {
      if (c.name in given) s[c.name] = given[c.name];
      else if (c.default !== undefined) s[c.name] = decode(c.default, c.type);
      else throw notConfirmed(`the constant ${c.name} has no value`);
    }
    for (const [v, value] of Object.entries(state)) s[v] = decode(value, this.fields.get(v)?.type);
    return s;
  }

  take(s: State, n: number, before: Record<string, Value>, step: Step): void {
    const action = this.action(step.action ?? "");
    for (const v of this.spec.variables) if (v.ghost === true && v.name in before) s[v.name] = decode(before[v.name] as Value, v.type);
    const args = action.params.map((p) => decode(step.args[p.name] as Value, p.type));
    const shown = call(action, args);
    if (this.guard(s, action, args) === false) throw diverged(`at step ${n}, ${shown}: its guard is false, where the checker takes the step`);
    try {
      (s[action.name] as (...a: Args) => unknown).apply(s, args);
    } catch (e) {
      throw diverged(`at step ${n}, ${shown}: throws ${thrown(e)}, where the checker takes the step`);
    }
    const diff = this.differs(s, step.state);
    if (diff !== null) throw diverged(`at step ${n}, ${shown}: ${diff}`);
  }

  /** How `s` differs from the checker's `state`, its ghosts aside; null when it does not. */
  differs(s: State, state: Record<string, Value>): string | null {
    for (const [v, value] of Object.entries(state)) {
      const field = this.fields.get(v);
      if (field?.ghost === true) continue;
      const want = decode(value, field?.type);
      if (!equal(s[v], want)) return `${v} is ${inspect(s[v])} where the checker has ${inspect(want)}`;
    }
    return null;
  }

  // -- the failure ------------------------------------------------------------

  invariant(s: State, name: string, last: number): string {
    const clause = this.recorded<Record<string, { kind: string; pred: (s: State) => boolean }>>(CLAUSES, (c) => c[name]?.kind === "invariant")?.[name];
    const field = this.fields.get(name);
    if (clause === undefined && field === undefined) throw notConfirmed(`no invariant ${name}: its ${last} steps are replayed`);
    let holds: boolean | null;
    try {
      holds = clause !== undefined ? clause.pred(clone(s)) : wheres(field?.wheres ?? [], s[name]);
    } catch (e) {
      if (e instanceof PrimitiveError) throw notConfirmed(`the invariant ${name} uses a checker's primitive: its ${last} steps are replayed`);
      throw notConfirmed(`the invariant ${name} throws ${thrown(e)}: its ${last} steps are replayed`);
    }
    if (holds === null) throw notConfirmed(`the Where of ${name} is not one replay evaluates: its ${last} steps are replayed`);
    if (holds) throw diverged(`the invariant ${name} holds after step ${last}, where the checker says it fails`);
    return `invariant ${name} is false after step ${last}`;
  }

  failure(s: State, name: string, kind: string, last: number): string {
    const action = this.action(name);
    for (const args of this.calls(s, action)) {
      const [, e] = attempt(s, action, args);
      if (e !== undefined && e instanceof AssertionError === (kind === "assertion")) return `${call(action, args)} throws ${thrown(e)} after step ${last}`;
    }
    if (kind === "runtime")
      throw notConfirmed(`no call of ${name} throws after step ${last}: JavaScript gives undefined for an index out of range and goes past the safe integers without throwing`);
    throw diverged(`no call of ${name} fails after step ${last}, where the checker says one does`);
  }

  deadlock(s: State, last: number): string {
    for (const name of this.model.actions) {
      const action = this.action(name);
      for (const args of this.calls(s, action)) {
        const [after, e] = attempt(s, action, args);
        if (after !== undefined) throw diverged(`${call(action, args)} takes a step after step ${last}, where the checker says none can`);
        if (e !== undefined) throw diverged(`${call(action, args)} throws ${thrown(e)} after step ${last}, where the checker says it is not enabled`);
      }
    }
    return `no action is enabled after step ${last}`;
  }

  lasso(s: State, verdict: Verdict, states: Record<string, Value>[]): string {
    const back = (verdict.trace ?? []).map((line) => /^\s*back to state (\d+)$/.exec(line)).find((m) => m !== null);
    if (back === undefined) throw notConfirmed(`the trace gives no loop: its ${states.length} steps are replayed`);
    const k = Number(back[1]);
    const target = states[k - 1] as Record<string, Value>;
    for (const name of this.model.actions) {
      const action = this.action(name);
      for (const args of this.calls(s, action)) {
        const [after] = attempt(s, action, args);
        if (after !== undefined && this.differs(after, target) === null) return `the loop from state ${k} is taken once, ${call(action, args)} closing it`;
      }
    }
    if (k === states.length) return `the steps, then stuttering in state ${k}`;
    throw diverged(`no action takes the state after step ${states.length} back to state ${k}, where the checker loops`);
  }

  // -- actions, their arguments and guards --------------------------------------

  action(name: string): Action {
    const action = this.spec.actions.find((a) => a.name === name);
    if (action === undefined || action.body === null) throw notConfirmed(`${name} is not an action with a body: its step is not replayed`);
    return action;
  }

  /** Each argument list of the action's domains whose guard holds in `s`. */
  *calls(s: State, action: Action): Generator<Args> {
    const domains = action.params.map((p) => {
      const values = this.model.domains.find(([key]) => key === `${this.spec.name}.${action.name}.${p.name}`)?.[1];
      if (values === undefined) throw notConfirmed(`no domain of ${action.name}.${p.name}`);
      return values.map((v) => decode(v, p.type));
    });
    for (const args of product(domains)) {
      const guard = this.guard(s, action, args);
      if (guard === null) throw notConfirmed(`the guard of ${action.name} is not one replay evaluates`);
      if (guard) yield args;
    }
  }

  /** Whether the action's parameters' `Where` and its `@requires` hold; null when replay cannot tell. */
  guard(s: State, action: Action, args: Args): boolean | null {
    let holds: boolean | null = true;
    for (const [i, p] of action.params.entries()) {
      holds = and(holds, wheres(p.wheres, args[i]));
      if (holds === false) return false;
    }
    const preds = this.recorded<Record<string, ((s: State, ...a: Args) => boolean)[]>>(REQUIRES, (r) => action.name in r)?.[action.name] ?? [];
    if (preds.length < action.requires.length) return null;
    try {
      for (const pred of preds) if (!pred(clone(s), ...args)) return false;
    } catch {
      return null;
    }
    return holds;
  }

  /** The record `key` of the nearest class, the object's own or a superclass's, whose record `has` holds of. */
  recorded<T>(key: symbol, has: (record: T) => boolean): T | undefined {
    const metadata = (this.cls as Record<symbol, unknown>)[METADATA];
    for (let m = metadata as object | null; m !== null && m !== undefined; m = Object.getPrototypeOf(m) as object | null) {
      const record = Object.hasOwn(m, key) ? ((m as Record<symbol, unknown>)[key] as T) : undefined;
      if (record !== undefined && has(record)) return record;
    }
    return undefined;
  }
}

/** The call on a copy of `s`: the copy after the step, or the failure, neither for a refusal. */
function attempt(s: State, action: Action, args: Args): [State | undefined, unknown] {
  const t = clone(s);
  try {
    (t[action.name] as (...a: Args) => unknown).apply(t, args);
  } catch (e) {
    return [undefined, refused(e) ? undefined : e];
  }
  return [t, undefined];
}

function clone(s: State): State {
  const t = Object.create(Object.getPrototypeOf(s) as object) as State;
  for (const [k, v] of Object.entries(s)) t[k] = structuredClone(v);
  return t;
}

function* product(domains: unknown[][]): Generator<Args> {
  const [head, ...rest] = domains;
  if (head === undefined) {
    yield [];
    return;
  }
  for (const v of head) for (const args of product(rest)) yield [v, ...args];
}

function call(action: Action, args: Args): string {
  return `${action.name}(${action.params.map((p, i) => `${p.name}=${inspect(args[i])}`).join(", ")})`;
}

function thrown(e: unknown): string {
  return e instanceof Error ? (e.message !== "" ? `${e.name}: ${e.message}` : e.name) : inspect(e);
}

// ---------------------------------------------------------------------------
// Values
// ---------------------------------------------------------------------------

/** An IR value (docs/ir.md §2) as the JavaScript value of type `type`. */
function decode(v: Value, type?: Type): unknown {
  if (v === null) return undefined;
  if (typeof v === "number" || typeof v === "bigint") {
    if (bigints(type)) return BigInt(v);
    if (typeof v === "bigint") throw notConfirmed(`${v} is past JavaScript's safe integers`);
    return v;
  }
  if (typeof v !== "object") return v;
  if ("model" in v) return v.model[1];
  // TLA⁺'s <<>> is the empty sequence and the empty function: a checker may write an empty map so
  if ("seq" in v && v.seq.length === 0 && member(type, "map") !== undefined && member(type, "seq") === undefined) return new Map();
  if ("seq" in v) return v.seq.map((x) => decode(x, member(type, "seq")?.of));
  if ("tuple" in v) {
    const of = member(type, "tuple")?.of ?? [];
    return v.tuple.map((x, i) => decode(x, of[i]));
  }
  if ("set" in v) return new Set(v.set.map((x) => decode(x, member(type, "set")?.of)));
  if ("map" in v) {
    const t = member(type, "map");
    return new Map(v.map.map(([k, x]) => [decode(k, t?.key), decode(x, t?.value)]));
  }
  throw notConfirmed(`the value ${JSON.stringify(v)} has no JavaScript form`);
}

/** The member of `type`, itself or one of its union, of kind `t`. */
function member<K extends Type["t"]>(type: Type | undefined, t: K): Extract<Type, { t: K }> | undefined {
  if (type === undefined) return undefined;
  if (type.t === t) return type as Extract<Type, { t: K }>;
  if (type.t === "union") for (const m of type.of) if (m.t === t) return m as Extract<Type, { t: K }>;
  return undefined;
}

function bigints(type: Type | undefined): boolean {
  const int = member(type, "int");
  return int !== undefined && int.name === "bigint";
}

/** Whether each `Where` holds of `x`; null when one is not an expression replay evaluates. */
function wheres(ws: readonly { bind: string; expr: Expr }[], x: unknown): boolean | null {
  let holds: boolean | null = true;
  for (const w of ws) {
    holds = and(holds, truth(evaluate(w.expr, { [w.bind]: x })));
    if (holds === false) return false;
  }
  return holds;
}

function and(a: boolean | null, b: boolean | null): boolean | null {
  return a === false || b === false ? false : a === null || b === null ? null : true;
}

function truth(v: unknown): boolean | null {
  return v === UNKNOWN ? null : Boolean(v);
}

const UNKNOWN = Symbol("unknown");

const INT: Record<string, (a: never, b: never) => unknown> = {
  "int.add": (a: number, b: number) => a + b,
  "int.sub": (a: number, b: number) => a - b,
  "int.mul": (a: number, b: number) => a * b,
  "int.neg": (a: number) => -a,
  "int.abs": (a: number) => (a < 0 ? -a : a),
  "int.lt": (a: number, b: number) => a < b,
  "int.le": (a: number, b: number) => a <= b,
  "int.gt": (a: number, b: number) => a > b,
  "int.ge": (a: number, b: number) => a >= b,
  "int.min": (a: number, b: number) => (a < b ? a : b),
  "int.max": (a: number, b: number) => (a > b ? a : b),
  eq: (a: unknown, b: unknown) => equal(a, b),
  ne: (a: unknown, b: unknown) => !equal(a, b),
  not: (a: unknown) => !a,
  "seq.len": (s: unknown[]) => s.length,
  "seq.contains": (s: unknown[], v: unknown) => s.some((x) => equal(x, v)),
  "set.card": (s: Set<unknown>) => s.size,
  "set.contains": (s: Set<unknown>, v: unknown) => [...s].some((x) => equal(x, v)),
};

/**
 * A `Where`'s expression, of its bound value and literals, with logic,
 * comparison, integer arithmetic and lengths: what a type's refinement is
 * written with. Anything else, an operator or a function it calls, is UNKNOWN.
 */
function evaluate(e: Expr, locals: Record<string, unknown>): unknown {
  switch (e.k) {
    case "lit":
      return decode(e.v);
    case "local":
      return e.name in locals ? locals[e.name] : UNKNOWN;
    case "if": {
      const c = evaluate(e.cond, locals);
      return c === UNKNOWN ? UNKNOWN : evaluate(c ? e.then : e.else, locals);
    }
    case "op": {
      if (e.op === "and" || e.op === "or" || e.op === "implies") {
        const a = evaluate(e.args[0] as Expr, locals);
        if (a === UNKNOWN) return UNKNOWN;
        if (e.op === "and" ? !a : e.op === "or" ? a : !a) return e.op !== "and";
        return evaluate(e.args[1] as Expr, locals);
      }
      const f = INT[e.op];
      if (f === undefined) return UNKNOWN;
      const args = e.args.map((a) => evaluate(a, locals));
      if (args.includes(UNKNOWN)) return UNKNOWN;
      const big = args.some((a) => typeof a === "bigint");
      return (f as (...a: unknown[]) => unknown)(...args.map((a) => (big && typeof a === "number" ? BigInt(a) : a)));
    }
    default:
      return UNKNOWN;
  }
}
