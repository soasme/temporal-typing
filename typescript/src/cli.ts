#!/usr/bin/env node
/**
 * temporal-typing [--ir] [-q] PATH ...
 *
 * Read the TypeScript files and directories given, print every diagnostic and
 * a line for each model saying what a checker would check of it; with --ir,
 * print the Temporal IR document instead. Exits 1 when there is an error.
 *
 * temporal-typing replay REPORT [PATH ...]: replay each FAIL of REPORT, as
 * `tanny check --json` writes it, on the code. Prints REPRODUCED, DIVERGED or
 * NOT CONFIRMED for each. Exits 1 when one diverged, 2 when the report cannot
 * be read, 0 otherwise.
 */

import * as fs from "node:fs";
import * as path from "node:path";

import { type Document, files, load, toJson } from "./frontend/index.js";
import { replay, type Status, show, unreplayable, type Verdict } from "./replay.js";

function summary(doc: Document, quiet: boolean): string[] {
  const out: string[] = [];
  const place = (at: [number, number, number]): string => `${doc.files[at[0]] ?? "?"}:${at[1]}`;
  for (const d of doc.diagnostics) {
    if (quiet && d.severity === "warning") continue;
    out.push(`${place(d.at)}: ${d.severity}[${d.code}]: ${d.message}`);
  }
  for (const m of doc.models) {
    if (m.diagnostics.some((i) => doc.diagnostics[i]?.severity === "error")) continue;
    if (quiet) continue;
    const parts: string[] = [];
    const spec = doc.specs.find((s) => s.qualname === m.spec);
    if (spec !== undefined) {
      parts.push(spec.name);
      parts.push(`${m.actions.length} action${m.actions.length === 1 ? "" : "s"}`);
      if (m.invariants.length > 0) parts.push(`invariants ${m.invariants.join(", ")}`);
      if (m.properties.length > 0) parts.push(`properties ${m.properties.join(", ")}`);
      const covers = spec.clauses.filter((c) => c.kind === "cover").map((c) => c.name);
      if (covers.length > 0) parts.push(`covers ${covers.join(", ")}`);
    } else if (m.contract !== null) {
      parts.push(`contract ${m.contract.split(".").pop()}`);
    }
    if (m.state_constraint !== null) parts.push("state constraint");
    if (m.action_constraint !== null) parts.push("action constraint");
    if (m.symmetry.length > 0) parts.push(`symmetry of ${m.symmetry.join(", ")}`);
    const named = (opaque: boolean): string =>
      (m.by_contract ?? [])
        .filter((c) => doc.functions.some((f) => f.qualname === c.function && (f.opaque === true) === opaque))
        .map((c) => c.function.split(".").pop())
        .join(", ");
    if (named(false) !== "") parts.push(`by contract ${named(false)}`);
    if (named(true) !== "") parts.push(`trusts ${named(true)}`);
    out.push(`${place(m.at)}: ${m.name}: ${parts.join("; ")}`);
  }
  const errors = doc.diagnostics.filter((d) => d.severity === "error").length;
  const warnings = doc.diagnostics.length - errors;
  const n = (k: number, what: string): string => `${k} ${what}${k === 1 ? "" : what.endsWith("s") ? "es" : "s"}`;
  out.push(
    `${n(doc.files.length, "file")}: ${n(doc.specs.length, "specification")}, ${n(doc.functions.filter((f) => f.requires.length + f.ensures.length > 0 || f.opaque).length, "contract")}, ${n(doc.models.length, "model")}; ${n(errors, "error")}, ${n(warnings, "warning")}`,
  );
  return out;
}

/** Whether two paths name one file, one perhaps relative to where the other was written. */
function same(a: string, b: string): boolean {
  const [x, y] = [path.normalize(a).split(path.sep), path.normalize(b).split(path.sep)];
  const tail = (p: string[], q: string[]): boolean => p.slice(-q.length).join("/") === q.join("/");
  return tail(x, y) || tail(y, x);
}

async function replayMain(argv: string[]): Promise<number> {
  const [report, ...paths] = argv;
  if (report === undefined || report.startsWith("-")) {
    console.log("usage: temporal-typing replay REPORT [PATH ...]");
    return 2;
  }
  const why = unreplayable();
  if (why !== undefined) {
    console.error(why);
    return 2;
  }
  let verdicts: (Verdict & { verdict: string })[];
  try {
    // an integer past the safe ones is read whole, as a bigint
    const reviver = (_: string, v: unknown, context?: { source?: string }) =>
      typeof v === "number" && !Number.isSafeInteger(v) && /^-?\d+$/.test(context?.source ?? "") ? BigInt(context?.source as string) : v;
    verdicts = (JSON.parse(fs.readFileSync(report, "utf8"), reviver as Parameters<typeof JSON.parse>[1]) as { verdicts: typeof verdicts }).verdicts;
    if (!Array.isArray(verdicts)) throw new Error("no verdicts");
  } catch (e) {
    console.error(`${report}: not the output of tanny check --json: ${e instanceof Error ? e.message : String(e)}`);
    return 2;
  }
  const candidates = files(paths);
  const counts: Record<Status, number> = { REPRODUCED: 0, DIVERGED: 0, "NOT CONFIRMED": 0 };
  for (const v of verdicts) {
    if (v.verdict !== "FAIL") continue;
    const outcome = await replay(v, candidates.find((p) => same(p, v.file)) ?? v.file);
    console.log(show(outcome));
    counts[outcome.status]++;
  }
  const n = counts.REPRODUCED + counts.DIVERGED + counts["NOT CONFIRMED"];
  console.log(`${n} failure${n === 1 ? "" : "s"}: ${Object.entries(counts).map(([s, k]) => `${k} ${s.toLowerCase()}`).join(", ")}`);
  return counts.DIVERGED > 0 ? 1 : 0;
}

const args = process.argv.slice(2);
if (args[0] === "replay") {
  process.exitCode = await replayMain(args.slice(1));
} else {
  main();
}

function main(): void {
  const ir = args.includes("--ir");
  const quiet = args.includes("-q") || args.includes("--quiet");
  const paths = args.filter((a) => !a.startsWith("-"));
  if (paths.length === 0 || args.includes("--help") || args.includes("-h")) {
    console.log("usage: temporal-typing [--ir] [-q] PATH ...\n       temporal-typing replay REPORT [PATH ...]");
    process.exit(paths.length === 0 ? 2 : 0);
  }
  const doc = load(paths);
  if (ir) console.log(toJson(doc));
  else for (const line of summary(doc, quiet)) console.log(line);
  // not process.exit: a pipe is written asynchronously, and exiting would cut a long document short
  process.exitCode = doc.diagnostics.some((d) => d.severity === "error") ? 1 : 0;
}
