// The front-end for a browser: dist/browser/frontend.js, one ES module with
// TypeScript's compiler, the standard library it reads, and the declarations.
// It exports read({path: text}), the IR document of the files, and toJson.

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const here = join(dirname(fileURLToPath(import.meta.url)), "..");
const libDir = join(here, "node_modules", "typescript", "lib");

/** The standard library files the front-end's options name, and every file they reference. */
function libs(roots) {
  const out = {};
  const todo = [...roots];
  while (todo.length > 0) {
    const name = todo.pop();
    if (name in out) continue;
    out[name] = readFileSync(join(libDir, name), "utf8");
    for (const m of out[name].matchAll(/\/\/\/\s*<reference lib="([^"]+)"/g)) todo.push(`lib.${m[1].toLowerCase()}.d.ts`);
  }
  return out;
}

const LIBS = libs(["lib.es2024.d.ts", "lib.esnext.collection.d.ts"]);
const LIBRARY = readFileSync(join(here, "dist", "src", "index.d.ts"), "utf8");

await build({
  stdin: {
    contents: [
      'import { loadSources, toJson } from "./dist/src/frontend/browser.js";',
      `const LIBS = ${JSON.stringify(LIBS)};`,
      `const LIBRARY = ${JSON.stringify(LIBRARY)};`,
      "export function read(sources) { return loadSources(sources, LIBS, LIBRARY); }",
      "export { toJson };",
    ].join("\n"),
    resolveDir: here,
    loader: "js",
  },
  bundle: true,
  format: "esm",
  platform: "browser",
  minify: true,
  // TypeScript's compiler takes a process for Node's, and Node's file system with it, unless it is a browser's.
  define: { "process.browser": "true" },
  outfile: join(here, "dist", "browser", "frontend.js"),
  logLevel: "warning",
});
console.log(`dist/browser/frontend.js: ${Object.keys(LIBS).length} library files`);
