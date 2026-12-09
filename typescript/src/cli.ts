#!/usr/bin/env node
/**
 * temporal-typing [--ir] [-q] PATH ...
 *
 * Read the TypeScript files and directories given, print every diagnostic and
 * a line for each model saying what a checker would check of it; with --ir,
 * print the Temporal IR document instead. Exits 1 when there is an error.
 */

import { type Document, load, toJson } from "./frontend/index.js";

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

const args = process.argv.slice(2);
const ir = args.includes("--ir");
const quiet = args.includes("-q") || args.includes("--quiet");
const paths = args.filter((a) => !a.startsWith("-"));
if (paths.length === 0 || args.includes("--help") || args.includes("-h")) {
  console.log("usage: temporal-typing [--ir] [-q] PATH ...");
  process.exit(paths.length === 0 ? 2 : 0);
}
const doc = load(paths);
if (ir) console.log(toJson(doc));
else for (const line of summary(doc, quiet)) console.log(line);
// not process.exit: a pipe is written asynchronously, and exiting would cut a long document short
process.exitCode = doc.diagnostics.some((d) => d.severity === "error") ? 1 : 0;
