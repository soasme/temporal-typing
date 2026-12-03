/**
 * The TypeScript front-end: reads Temporal Typing declarations from source,
 * never running it, and gives every checker the same Temporal IR document
 * (docs/ir.md), or the diagnostics that refuse a model.
 */

import type { Document } from "./ir.js";
import { Program } from "./program.js";
import { Reader } from "./read.js";

export * from "./ir.js";

/** Read the files and directories given. */
export function load(paths: readonly string[]): Document {
  return new Reader(new Program(paths)).read();
}
