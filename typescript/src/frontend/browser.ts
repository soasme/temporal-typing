/**
 * The TypeScript front-end on files in memory, where there is no file
 * system: a browser. scripts/bundle.mjs bundles it with TypeScript's
 * compiler, the compiler's standard library and the declarations.
 */

import ts from "typescript";

import type { Document } from "./ir.js";
import { type Env, Program } from "./program.js";
import { Reader } from "./read.js";

export * from "./ir.js";

const LIB = "/lib";
const LIBRARY = "/node_modules/temporal-typing/index.d.ts";

/** POSIX paths, all of them under "/". */
const path: Env["path"] = {
  sep: "/",
  resolve: (...parts: string[]): string => {
    const out: string[] = [];
    for (const part of parts) {
      if (part.startsWith("/")) out.length = 0;
      for (const seg of part.split("/")) {
        if (seg === "..") out.pop();
        else if (seg !== "" && seg !== ".") out.push(seg);
      }
    }
    return `/${out.join("/")}`;
  },
  relative: (from: string, to: string): string => {
    const a = path.resolve(from).split("/").filter(Boolean);
    const b = path.resolve(to).split("/").filter(Boolean);
    let i = 0;
    while (i < a.length && i < b.length && a[i] === b[i]) i++;
    return [...a.slice(i).map(() => ".."), ...b.slice(i)].join("/");
  },
  dirname: (p: string): string => {
    const i = p.lastIndexOf("/");
    return i <= 0 ? "/" : p.slice(0, i);
  },
  basename: (p: string, ext?: string): string => {
    const base = p.slice(p.lastIndexOf("/") + 1);
    return ext !== undefined && base.endsWith(ext) ? base.slice(0, -ext.length) : base;
  },
} as Env["path"];

/**
 * Read `sources` ({path: text}, paths relative to "/") as `load` reads files.
 * `libs` is the compiler's standard library, {"lib.es5.d.ts": text, ...};
 * `library` the declarations every specification imports.
 */
export function loadSources(sources: Record<string, string>, libs: Record<string, string>, library: string): Document {
  const files = new Map<string, string>();
  for (const [name, text] of Object.entries(sources)) files.set(path.resolve("/", name), text);
  for (const [name, text] of Object.entries(libs)) files.set(`${LIB}/${name}`, text);
  files.set(LIBRARY, library);
  const host: ts.CompilerHost = {
    getSourceFile: (name, language) => {
      const text = files.get(path.resolve("/", name));
      return text === undefined ? undefined : ts.createSourceFile(name, text, language);
    },
    getDefaultLibFileName: () => `${LIB}/lib.d.ts`,
    getDefaultLibLocation: () => LIB,
    writeFile: () => {},
    getCurrentDirectory: () => "/",
    getCanonicalFileName: (name) => name,
    useCaseSensitiveFileNames: () => true,
    getNewLine: () => "\n",
    fileExists: (name) => files.has(path.resolve("/", name)),
    readFile: (name) => files.get(path.resolve("/", name)),
    directoryExists: (dir) => {
      const prefix = `${path.resolve("/", dir)}/`;
      return [...files.keys()].some((f) => f.startsWith(prefix));
    },
    getDirectories: () => [],
  };
  const names = Object.keys(sources).sort();
  return new Reader(new Program(names, { path, cwd: "/", library: LIBRARY, host })).read();
}
