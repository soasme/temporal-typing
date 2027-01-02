/** Source files as one TypeScript program, the library's names in it, and diagnostics. */

import type * as nodePath from "node:path";
import ts from "typescript";

import { type At, type Code, type Diagnostic, WARNINGS } from "./ir.js";

/** Where a program is read: Node's files, or files in memory in a browser. */
export interface Env {
  /** Path arithmetic of the paths given. */
  readonly path: Pick<typeof nodePath, "resolve" | "relative" | "dirname" | "basename" | "sep">;
  /** The directory relative paths are of. */
  readonly cwd: string;
  /** The declarations' file, which every specification imports as `temporal-typing`. */
  readonly library: string;
  /** How the compiler reads files; TypeScript's own of Node's files when absent. */
  readonly host?: ts.CompilerHost;
}

/** What refuses a unit: a diagnostic at a node. */
export class Refused extends Error {
  constructor(
    readonly code: Code,
    readonly node: ts.Node,
    message: string,
  ) {
    super(message);
  }
}

export function refuse(code: Code, node: ts.Node, message: string): never {
  throw new Refused(code, node, message);
}

/** The TypeScript the front-end reads with is the installed one, and it needs the compiler API, which TypeScript 7 has not. */
export function requireCompilerApi(api: { version?: string; ScriptTarget?: unknown } = ts): void {
  if (api.ScriptTarget === undefined) {
    throw new Error(
      `temporal-typing reads TypeScript through its compiler API, which the installed typescript${api.version ? ` ${api.version}` : ""} does not have: use TypeScript 5.9 to 6 (package.json's peer dependency)`,
    );
  }
}

export class Program {
  readonly program: ts.Program;
  readonly checker: ts.TypeChecker;
  readonly files: string[];
  readonly diagnostics: { d: Diagnostic; unit: string | null }[] = [];
  /** The module name of each file: its path from the files' common directory, without extension. */
  private readonly modules = new Map<string, string>();

  constructor(
    files: readonly string[],
    private readonly env: Env,
  ) {
    requireCompilerApi();
    const path = env.path;
    this.files = [...files];
    const options: ts.CompilerOptions = {
      target: ts.ScriptTarget.ES2024,
      lib: ["lib.es2024.d.ts", "lib.esnext.collection.d.ts"],
      module: ts.ModuleKind.ESNext,
      moduleResolution: ts.ModuleResolutionKind.Bundler,
      strict: true,
      noEmit: true,
      skipLibCheck: true,
      types: [],
      paths: { "temporal-typing": [env.library] },
    };
    this.program = ts.createProgram(this.files, options, env.host);
    this.checker = this.program.getTypeChecker();
    const common = commonDirectory(env, this.files.map((f) => path.resolve(env.cwd, f)));
    for (const f of this.files) {
      const rel = path.relative(common, path.resolve(env.cwd, f)).replace(/\.(c|m)?tsx?$/, "");
      this.modules.set(path.resolve(env.cwd, f), rel.split(path.sep).join("."));
    }
    for (const f of this.files) {
      const source = this.program.getSourceFile(f);
      if (source === undefined) {
        this.add(null, "syntax-error", [this.fileIndex(f), 1, 1], `cannot read ${f}`);
        continue;
      }
      const found = [...this.program.getSyntacticDiagnostics(source), ...this.program.getSemanticDiagnostics(source)];
      for (const d of found) {
        const { line, character } = source.getLineAndCharacterOfPosition(d.start ?? 0);
        const message = ts.flattenDiagnosticMessageText(d.messageText, " ");
        this.add(null, "syntax-error", [this.fileIndex(f), line + 1, character + 1], `TS${d.code}: ${message}`);
      }
    }
  }

  sources(): ts.SourceFile[] {
    return this.files.map((f) => this.program.getSourceFile(f)).filter((s): s is ts.SourceFile => s !== undefined);
  }

  /** Each file the program reads: those given and those they import, not a declaration file or the library. */
  own(): ts.SourceFile[] {
    const library = this.resolve(this.env.library);
    return this.program.getSourceFiles().filter((s) => !s.isDeclarationFile && !this.program.isSourceFileFromExternalLibrary(s) && this.resolve(s.fileName) !== library);
  }

  /** A path as one of the program's files. */
  private resolve(file: string): string {
    return this.env.path.resolve(this.env.cwd, file);
  }

  fileIndex(file: string): number {
    const resolved = this.resolve(file);
    const i = this.files.findIndex((f) => this.resolve(f) === resolved);
    if (i >= 0) return i;
    this.files.push(this.env.path.relative(this.env.cwd, resolved));
    return this.files.length - 1;
  }

  at(node: ts.Node): At {
    const source = node.getSourceFile();
    const { line, character } = source.getLineAndCharacterOfPosition(node.getStart());
    return [this.fileIndex(source.fileName), line + 1, character + 1];
  }

  /** The dotted module name of a file. */
  module(source: ts.SourceFile): string {
    const resolved = this.resolve(source.fileName);
    return this.modules.get(resolved) ?? this.env.path.basename(resolved).replace(/\.(c|m)?tsx?$/, "");
  }

  add(unit: string | null, code: Code, at: At, message: string): void {
    const severity = WARNINGS.has(code) ? "warning" : "error";
    if (this.diagnostics.some((x) => x.unit === unit && x.d.code === code && x.d.message === message && x.d.at.join() === at.join()))
      return;
    this.diagnostics.push({ d: { code, severity, at, message }, unit });
  }

  refused(unit: string | null, e: Refused): void {
    this.add(unit, e.code, this.at(e.node), e.message);
  }

  /** The symbol a name stands for, through imports and aliases. */
  symbol(node: ts.Node): ts.Symbol | undefined {
    let s = this.checker.getSymbolAtLocation(node);
    while (s !== undefined && s.flags & ts.SymbolFlags.Alias) s = this.checker.getAliasedSymbol(s);
    return s;
  }

  /** The library's name an expression or type name stands for, if it is one. */
  library(node: ts.Node): string | undefined {
    const s = this.symbol(ts.isPropertyAccessExpression(node) ? node.name : ts.isQualifiedName(node) ? node.right : node);
    const decl = s?.declarations?.[0];
    if (s === undefined || decl === undefined) return undefined;
    return this.resolve(decl.getSourceFile().fileName) === this.resolve(this.env.library) ? s.name : undefined;
  }

  /** Whether a name stands for one of JavaScript's globals, as `Math`. */
  global(node: ts.Node): boolean {
    const decl = this.symbol(node)?.declarations?.[0];
    return decl !== undefined && this.program.isSourceFileDefaultLibrary(decl.getSourceFile());
  }

  /** The declaration a name stands for, in the program's own files. */
  declaration(node: ts.Node): ts.Declaration | undefined {
    const decl = this.symbol(node)?.declarations?.[0];
    if (decl === undefined || this.resolve(decl.getSourceFile().fileName) === this.resolve(this.env.library)) return undefined;
    if (this.program.isSourceFileDefaultLibrary(decl.getSourceFile())) return undefined;
    return decl;
  }
}

function commonDirectory(env: Env, paths: string[]): string {
  const path = env.path;
  if (paths.length === 0) return env.cwd;
  let common = path.dirname(paths[0] as string);
  for (const p of paths) {
    while (!(p + path.sep).startsWith(common + path.sep) && common !== path.dirname(common)) common = path.dirname(common);
  }
  return common;
}
