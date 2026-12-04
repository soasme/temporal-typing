/**
 * The TypeScript front-end: reads Temporal Typing declarations from source,
 * never running it, and gives every checker the same Temporal IR document
 * (docs/ir.md), or the diagnostics that refuse a model.
 */

import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";

import type { Document } from "./ir.js";
import { type Env, Program } from "./program.js";
import { Reader } from "./read.js";

export * from "./ir.js";

/** The declarations' file, which every specification imports as `temporal-typing`. */
const LIBRARY = (() => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  for (const candidate of [path.join(here, "..", "index.d.ts"), path.join(here, "..", "index.ts")]) {
    if (fs.existsSync(candidate)) return candidate;
  }
  throw new Error(`temporal-typing: cannot find its own declarations next to ${here}`);
})();

/** The `.ts` files the paths name, directories searched, in a stable order. */
export function files(paths: readonly string[]): string[] {
  const out: string[] = [];
  const walk = (p: string): void => {
    const stat = fs.statSync(p, { throwIfNoEntry: false });
    if (stat === undefined) {
      out.push(p);
    } else if (stat.isDirectory()) {
      for (const name of fs.readdirSync(p).sort()) {
        if (name === "node_modules" || name.startsWith(".")) continue;
        walk(path.join(p, name));
      }
    } else if (/\.(c|m)?tsx?$/.test(p) && !/\.d\.(c|m)?ts$/.test(p)) {
      out.push(p);
    } else if (paths.includes(p)) {
      out.push(p);
    }
  };
  for (const p of paths) walk(p);
  return [...new Set(out)];
}

/** Read the files and directories given. */
export function load(paths: readonly string[]): Document {
  const env: Env = { path, cwd: process.cwd(), library: LIBRARY };
  return new Reader(new Program(files(paths), env)).read();
}
