/** The Temporal IR, as docs/ir.md defines it. */

export const VERSION = 0;

/** `[file, line, column]`. */
export type At = [number, number, number];

export type Value =
  | null
  | boolean
  | number
  | bigint
  | string
  | { tuple: Value[] }
  | { seq: Value[] }
  | { set: Value[] }
  | { map: [Value, Value][] }
  | { model: [string, string] }
  | { variant: [string, Value[]] };

export type Type =
  | { t: "int"; name?: string }
  | { t: "bool"; name?: string }
  | { t: "str"; name?: string }
  | { t: "none"; name?: string }
  | { t: "seq"; of: Type; name?: string }
  | { t: "tuple"; of: Type[]; name?: string }
  | { t: "set"; of: Type; name?: string }
  | { t: "map"; key: Type; value: Type; name?: string }
  | { t: "union"; of: Type[]; name?: string }
  | { t: "literal"; of: Value[]; name?: string }
  | { t: "sort"; name: string }
  | { t: "variants"; name: string; cases: { tag: string; of: Type[] }[] }
  | { t: "var"; name: string };

export type Expr =
  | { k: "lit"; v: Value }
  | { k: "var"; name: string; primed?: boolean }
  | { k: "const"; name: string }
  | { k: "param"; name: string }
  | { k: "local"; name: string }
  | { k: "result" }
  | { k: "op"; op: string; args: Expr[]; range?: [bigint, bigint] }
  | { k: "if"; cond: Expr; then: Expr; else: Expr }
  | { k: "let"; name: string; value: Expr; body: Expr }
  | { k: "fn"; params: string[]; body: Expr }
  | { k: "apply"; operator?: string; function?: string; args: Expr[] }
  | { k: "tuple"; items: Expr[] }
  | { k: "seq"; items: Expr[] }
  | { k: "set"; items: Expr[] }
  | { k: "map"; entries: [Expr, Expr][] }
  | { k: "variant"; tag: string; of: Expr[] }
  | { k: "case"; of: Expr; arms: { tag: string; binds: string[]; body: Expr }[]; else?: Expr }
  | { k: "fail"; message: string }
  | { k: "prime"; arg: Expr }
  | { k: "unchanged"; args: Expr[] }
  | { k: "enabled"; action: string; args: Expr[] }
  | { k: "always"; arg: Expr }
  | { k: "eventually"; arg: Expr }
  | { k: "leads_to"; args: [Expr, Expr] }
  | { k: "fair"; strong: boolean; action: string; args: Expr[]; on?: Expr };

export type Stmt =
  | { k: "assign"; var: string; value: Expr }
  | { k: "assign"; local: string; value: Expr }
  | { k: "if"; cond: Expr; then: Stmt[]; else: Stmt[] }
  | { k: "while"; cond: Expr; body: Stmt[]; at: At }
  | { k: "for"; var: string; over: Expr; body: Stmt[] }
  | { k: "break" }
  | { k: "continue" }
  | { k: "return"; value?: Expr }
  | { k: "assert"; cond: Expr; at: At }
  | { k: "refuse"; at: At }
  | { k: "fail"; message: string; at: At };

export interface Pred {
  expr: Expr;
  at: At;
  description?: string;
}

export interface Where {
  bind: string;
  expr: Expr;
  at: At;
  description?: string;
}

export interface Field {
  name: string;
  type: Type;
  ghost?: boolean;
  default?: Value;
  wheres: Where[];
  at: At;
}

export interface Param {
  name: string;
  type: Type;
  wheres: Where[];
}

export type ClauseKind = "assume" | "invariant" | "action_invariant" | "property" | "fairness" | "cover";

export interface Clause {
  kind: ClauseKind;
  name: string;
  pred: Pred;
}

export interface Action {
  name: string;
  params: Param[];
  returns: Type;
  return_wheres: Where[];
  requires: Pred[];
  pred: Pred | null;
  ensures: Pred[];
  frame: string[];
  body: Stmt[] | null;
  at: At;
}

export interface Operator {
  name: string;
  params: Param[];
  returns: Type;
  body: Stmt[];
  at: At;
}

export interface Refinement {
  name: string;
  target: string;
  mapping: [string, Expr][];
  at: At;
}

export interface Spec {
  name: string;
  qualname: string;
  at: At;
  constants: Field[];
  variables: Field[];
  init: Pred[];
  clauses: Clause[];
  operators: Operator[];
  actions: Action[];
  refinements: Refinement[];
}

export interface Function {
  name: string;
  qualname: string;
  params: Param[];
  returns: Type;
  return_wheres: Where[];
  requires: Pred[];
  ensures: Pred[];
  /** null for an opaque function, whose body is not read */
  body: Stmt[] | null;
  /** an opaque function's: its contract is trusted; absent otherwise */
  opaque?: true;
  at: At;
}

export interface Model {
  name: string;
  at: At;
  spec: string | null;
  contract: string | null;
  constants: [string, Value][];
  domains: [string, Value[]][];
  actions: string[];
  invariants: string[];
  properties: string[];
  symmetry: string[];
  state_constraint: Pred | null;
  action_constraint: Pred | null;
  check_deadlock: boolean;
  /** The functions whose calls in action bodies their contract stands for; absent when none. */
  by_contract?: ContractCall[];
  diagnostics: number[];
}

/** A function a model takes by its contract, with the values of its parameters and its result, `return`. */
export interface ContractCall {
  function: string;
  domains: [string, Value[]][];
}

export type Code =
  | "syntax-error"
  | "unresolved-import"
  | "duplicate-module"
  | "unknown-name"
  | "bad-binding"
  | "bad-clause"
  | "role-conflict"
  | "level-error"
  | "misplaced-clause"
  | "duplicate-clause"
  | "no-init"
  | "no-actions"
  | "no-transition"
  | "missing-type"
  | "missing-domain"
  | "unbound-constant"
  | "vacuous"
  | "bad-domain"
  | "bad-model"
  | "unsupported"
  | "bad-write"
  | "missing-mapping"
  | "bad-arity"
  | "unannotated-mutator"
  | "symmetry-dropped"
  | "unused-domain";

export const WARNINGS: ReadonlySet<Code> = new Set(["unannotated-mutator", "symmetry-dropped", "unused-domain"]);

export interface Diagnostic {
  code: Code;
  severity: "error" | "warning";
  at: At;
  message: string;
}

export interface Document {
  temporal_ir: typeof VERSION;
  language: "typescript";
  files: string[];
  specs: Spec[];
  functions: Function[];
  models: Model[];
  diagnostics: Diagnostic[];
}

/** The document as JSON: integers exactly, whatever their size. */
export function toJson(doc: Document): string {
  return JSON.stringify(doc, (_, v: unknown) => (typeof v === "bigint" ? `#bigint:${v}` : v), 1).replace(
    /"#bigint:(-?\d+)"/g,
    "$1",
  );
}
