/**
 * TypeScript expressions and statements as the IR's, with JavaScript's
 * meaning: what the IR has no operator for is refused as `unsupported`.
 */

import ts from "typescript";

import type { At, Expr, Stmt } from "./ir.js";
import { type Program, refuse } from "./program.js";
import type { Types } from "./types.js";

/** JavaScript's safe integers: a `number` past them is no longer exact. */
const SAFE: [bigint, bigint] = [-(2n ** 53n - 1n), 2n ** 53n - 1n];

/** What a specification declares, as predicates and bodies read it. */
export interface Shape {
  name: string;
  variables: Map<string, { ghost: boolean }>;
  constants: Set<string>;
  /** `Pure` methods and getters. */
  operators: Map<string, { getter: boolean; params: number }>;
  actions: Map<string, { params: number }>;
}

export interface Scope {
  spec?: Shape;
  /** A predicate's state parameter. */
  state?: ts.Symbol;
  /** A body's: `this` is the state. */
  self: boolean;
  params: Map<ts.Symbol, string>;
  /** Locals and bound names, by their declaration's symbol. */
  locals: Map<ts.Symbol, string>;
  result?: ts.Symbol;
  /** Inside `enabled` or a fairness primitive: an action may be named. */
  step?: boolean;
  /** An action's body: where an opaque function may be called. */
  action?: boolean;
}

/** Calls a body or predicate makes to a function of the program, or to a contract: its qualified name. */
export type Functions = (decl: ts.FunctionDeclaration | ts.VariableDeclaration, at: ts.Node) => string;

const lit = (v: Extract<Expr, { k: "lit" }>["v"]): Expr => ({ k: "lit", v });
const op = (name: string, ...args: Expr[]): Expr => ({ k: "op", op: name, args });

export class Lower {
  private counter = 0;

  constructor(
    private readonly p: Program,
    private readonly types: Types,
    private readonly functions: Functions,
  ) {}

  private get checker(): ts.TypeChecker {
    return this.p.checker;
  }

  private typeOf(node: ts.Node): ts.Type {
    const t = this.checker.getTypeAtLocation(node);
    // in a branch TypeScript knows is dead, as `if (x !== undefined)` just
    // after `x = undefined`, a name is narrowed to never: read it as declared
    if (t.flags & ts.TypeFlags.Never) {
      const s = this.checker.getSymbolAtLocation(node);
      if (s !== undefined) return this.checker.getNonNullableType(this.checker.getTypeOfSymbol(s));
    }
    return t;
  }

  private kind(node: ts.Node): ReturnType<Types["kind"]> {
    return this.types.kind(this.typeOf(node));
  }

  /** A name no source name is: for a temporary. */
  fresh(base: string): string {
    this.counter += 1;
    return `${base}#${this.counter}`;
  }

  /** An integer operator, with `number`'s safe range. */
  private arith(name: string, node: ts.Node, ...args: Expr[]): Expr {
    const e: Expr = { k: "op", op: name, args };
    if (this.kind(node) === "int") e.range = SAFE;
    return e;
  }

  /** Whether `node` is the state: a predicate's state parameter, or `this` in a body. */
  private isState(node: ts.Expression, sc: Scope): boolean {
    node = skipParens(node);
    if (node.kind === ts.SyntaxKind.ThisKeyword) return sc.self;
    return ts.isIdentifier(node) && sc.state !== undefined && this.p.symbol(node) === sc.state;
  }

  // -------------------------------------------------------------------
  // Expressions
  // -------------------------------------------------------------------

  expr(node: ts.Expression, sc: Scope): Expr {
    if (ts.isParenthesizedExpression(node)) return this.expr(node.expression, sc);
    if (ts.isSatisfiesExpression(node)) return this.expr(node.expression, sc);
    if (ts.isAsExpression(node)) {
      if (ts.isTypeReferenceNode(node.type) && node.type.typeName.getText() === "const") return this.expr(node.expression, sc);
      // a widening, as new Set() as Set<Proc>, says nothing a checker must trust
      if (this.checker.isTypeAssignableTo(this.typeOf(node.expression), this.checker.getTypeFromTypeNode(node.type))) return this.expr(node.expression, sc);
      refuse("unsupported", node, "a type assertion that narrows is not supported: a checker reads what the value is; test it, as x !== undefined");
    }
    if (ts.isNumericLiteral(node)) {
      const n = Number(node.text);
      if (!Number.isSafeInteger(n)) refuse("unsupported", node, `${node.getText()} is not an integer a checker holds`);
      return lit(n);
    }
    if (ts.isBigIntLiteral(node)) return lit(BigInt(node.text.slice(0, -1)));
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return lit(node.text);
    if (node.kind === ts.SyntaxKind.TrueKeyword) return lit(true);
    if (node.kind === ts.SyntaxKind.FalseKeyword) return lit(false);
    if (node.kind === ts.SyntaxKind.NullKeyword) refuse("unsupported", node, "null is not supported; use undefined");
    if (ts.isIdentifier(node)) return this.name(node, sc);
    if (ts.isPropertyAccessExpression(node)) return this.property(node, sc);
    if (ts.isElementAccessExpression(node)) return this.element(node, sc);
    if (ts.isCallExpression(node)) return this.call(node, sc);
    if (ts.isNewExpression(node)) return this.construct(node, sc);
    if (ts.isBinaryExpression(node)) return this.binary(node, sc);
    if (ts.isPrefixUnaryExpression(node)) {
      switch (node.operator) {
        case ts.SyntaxKind.ExclamationToken:
          return op("not", this.truth(node.operand, sc));
        case ts.SyntaxKind.MinusToken:
          if (ts.isNumericLiteral(node.operand) || ts.isBigIntLiteral(node.operand)) {
            const v = this.expr(node.operand, sc) as { k: "lit"; v: number | bigint };
            return lit(-v.v);
          }
          return this.arith("int.neg", node, this.expr(node.operand, sc));
        default:
          refuse("unsupported", node, `the operator ${ts.tokenToString(node.operator)} is not supported`);
      }
    }
    if (ts.isConditionalExpression(node)) {
      return { k: "if", cond: this.truth(node.condition, sc), then: this.expr(node.whenTrue, sc), else: this.expr(node.whenFalse, sc) };
    }
    if (ts.isArrayLiteralExpression(node)) return this.array(node, sc);
    if (ts.isNonNullExpression(node)) {
      const inner = skipParens(node.expression);
      // m.get(k)! reads a key that must be there
      if (ts.isCallExpression(inner) && ts.isPropertyAccessExpression(inner.expression) && inner.expression.name.text === "get") {
        if (this.kind(inner.expression.expression) === "map" && inner.arguments.length === 1) {
          return op("map.get", this.expr(inner.expression.expression, sc), this.expr(inner.arguments[0] as ts.Expression, sc));
        }
      }
      const x = this.fresh("x");
      return {
        k: "let",
        name: x,
        value: this.expr(node.expression, sc),
        body: { k: "if", cond: op("eq", { k: "local", name: x }, lit(null)), then: { k: "fail", message: "a non-null assertion of undefined" }, else: { k: "local", name: x } },
      };
    }
    if (ts.isArrowFunction(node) || ts.isFunctionExpression(node))
      refuse("unsupported", node, "a function is supported only as the argument of an array method, forall, exists or choose");
    refuse("unsupported", node, `${describe(node)} is not supported here`);
  }

  private name(node: ts.Identifier, sc: Scope): Expr {
    if (node.text === "undefined") return lit(null);
    const s = this.p.symbol(node);
    if (s !== undefined) {
      const local = sc.locals.get(s);
      if (local !== undefined) return { k: "local", name: local };
      const param = sc.params.get(s);
      if (param !== undefined) return { k: "param", name: param };
      if (s === sc.result) return { k: "result" };
      if (s === sc.state) refuse("unsupported", node, "the state is read by its fields, as s.x");
    }
    // a module-level constant: its value
    const decl = this.p.declaration(node);
    if (decl !== undefined && ts.isVariableDeclaration(decl) && decl.initializer !== undefined) {
      const list = decl.parent;
      if (ts.isVariableDeclarationList(list) && list.flags & ts.NodeFlags.Const && ts.isSourceFile(list.parent.parent)) {
        return this.expr(decl.initializer, { self: false, params: new Map(), locals: new Map() });
      }
    }
    refuse("unknown-name", node, `${node.text} is not a name a checker can read here`);
  }

  private property(node: ts.PropertyAccessExpression, sc: Scope): Expr {
    const name = node.name.text;
    if (this.isState(node.expression, sc)) {
      const spec = sc.spec;
      if (spec === undefined) refuse("unknown-name", node, "no state here");
      if (spec.variables.has(name)) return { k: "var", name };
      if (spec.constants.has(name)) return { k: "const", name };
      const o = spec.operators.get(name);
      if (o?.getter) return { k: "apply", operator: name, args: [] };
      if (o !== undefined || spec.actions.has(name)) refuse("unsupported", node, `${name} is a method: call it`);
      refuse("unknown-name", node, `${spec.name} declares no ${name}`);
    }
    // an enum's member
    const decl = this.p.declaration(node);
    if (decl !== undefined && ts.isEnumMember(decl)) {
      const v = this.checker.getConstantValue(decl);
      if (v === undefined) refuse("unsupported", node, "an enum member whose value is computed is not supported");
      return lit(v);
    }
    const base = node.expression;
    const k = this.kind(base);
    if (name === "length" && (k === "seq" || k === "tuple")) return op("seq.len", this.expr(base, sc));
    if (name === "size" && k === "set") return op("set.card", this.expr(base, sc));
    if (name === "size" && k === "map") return op("map.len", this.expr(base, sc));
    refuse("unsupported", node, `.${name} is not supported here`);
  }

  private element(node: ts.ElementAccessExpression, sc: Scope): Expr {
    const k = this.kind(node.expression);
    const base = this.expr(node.expression, sc);
    const index = node.argumentExpression;
    if (k === "tuple") {
      if (!ts.isNumericLiteral(index)) refuse("unsupported", node, "a tuple is indexed by a literal");
      return op("tuple.get", base, lit(Number(index.text)));
    }
    if (k === "seq") return op("seq.at", base, this.expr(index, sc));
    refuse("unsupported", node, "only arrays and tuples are indexed; a Map is read with get");
  }

  /** A function argument: the IR `fn` of an arrow with an expression body. */
  lambda(node: ts.Expression, sc: Scope, arity: number): { fn: Expr; scope: Scope } {
    node = skipParens(node);
    if (!ts.isArrowFunction(node) && !ts.isFunctionExpression(node)) refuse("unsupported", node, "a function literal is taken here");
    if (node.parameters.length > arity) refuse("bad-arity", node, `this function takes ${arity} parameter${arity === 1 ? "" : "s"} here`);
    const locals = new Map(sc.locals);
    const names: string[] = [];
    for (const param of node.parameters) {
      if (!ts.isIdentifier(param.name)) refuse("unsupported", param, "a destructured parameter is not supported");
      const s = this.p.symbol(param.name);
      const n = this.fresh(param.name.text);
      if (s !== undefined) locals.set(s, n);
      names.push(n);
    }
    while (names.length < arity) names.push(this.fresh("_"));
    const inner = { ...sc, locals };
    return { fn: { k: "fn", params: names, body: this.result(node.body, inner) }, scope: inner };
  }

  /** The value of a function's body: an expression, or a block of one `return`. */
  result(body: ts.ConciseBody, sc: Scope): Expr {
    if (!ts.isBlock(body)) return this.expr(body, sc);
    const [only] = body.statements;
    if (body.statements.length === 1 && only !== undefined && ts.isReturnStatement(only) && only.expression !== undefined)
      return this.expr(only.expression, sc);
    refuse("unsupported", body, "a predicate is an expression, or a block of one return");
  }

  private call(node: ts.CallExpression, sc: Scope): Expr {
    const callee = node.expression;
    const args = node.arguments;
    const arg = (i: number): Expr => this.expr(args[i] as ts.Expression, sc);
    const arity = (n: number, m = n): void => {
      if (args.length < n || args.length > m) refuse("bad-arity", node, `${callee.getText()} takes ${n === m ? n : `${n} to ${m}`} argument${m === 1 ? "" : "s"}`);
    };
    const lib = this.p.library(callee);
    if (lib !== undefined) {
      switch (lib) {
        case "prime":
          arity(1);
          if (ts.isPropertyAccessExpression(args[0] as ts.Expression)) {
            const inner = arg(0);
            if (inner.k === "var") return { k: "var", name: inner.name, primed: true };
          }
          return { k: "prime", arg: arg(0) };
        case "unchanged":
          return { k: "unchanged", args: args.map((a) => this.expr(a, sc)) };
        case "implies":
          arity(2);
          return op("implies", this.truth(args[0] as ts.Expression, sc), this.truth(args[1] as ts.Expression, sc));
        case "always":
        case "eventually":
          arity(1);
          return { k: lib, arg: this.truth(args[0] as ts.Expression, sc) };
        case "leadsTo":
          arity(2);
          return { k: "leads_to", args: [this.truth(args[0] as ts.Expression, sc), this.truth(args[1] as ts.Expression, sc)] };
        case "enabled":
        case "weakFairness":
        case "strongFairness": {
          arity(1);
          const step = this.step(args[0] as ts.Expression, { ...sc, step: true });
          if (lib === "enabled") return { k: "enabled", ...step };
          return { k: "fair", strong: lib === "strongFairness", ...step };
        }
        case "forall":
        case "exists": {
          arity(2);
          const set = this.kind(args[0] as ts.Expression) === "set";
          const name = set ? (lib === "forall" ? "set.all" : "set.any") : lib === "forall" ? "seq.all" : "seq.any";
          return op(name, this.iterable(args[0] as ts.Expression, sc), this.lambda(args[1] as ts.Expression, sc, 1).fn);
        }
        case "choose": {
          arity(1, 2);
          const pred = args.length === 2 ? this.lambda(args[1] as ts.Expression, sc, 1).fn : { k: "fn" as const, params: ["_"], body: lit(true) };
          return op("set.choose", this.asSet(args[0] as ts.Expression, sc), pred);
        }
        case "range":
          arity(2);
          return op("seq.range", arg(0), arg(1));
        case "equal":
          arity(2);
          return op("eq", arg(0), arg(1));
        case "symmetry":
          return { k: "set", items: args.map((a) => this.expr(a, sc)) };
        case "modelValue": {
          arity(1);
          const sort = this.types.sort(this.typeOf(node));
          const name = args[0] as ts.Expression;
          if (sort === undefined || !ts.isStringLiteral(name)) refuse("bad-domain", node, "a model value is modelValue<Sort>(\"name\")");
          return lit({ model: [sort, name.text] });
        }
        default:
          refuse("misplaced-clause", node, `${lib} does not belong in an expression`);
      }
    }
    if (ts.isPropertyAccessExpression(callee)) {
      const method = callee.name.text;
      const base = callee.expression;
      // Math's functions of integers
      if (ts.isIdentifier(base) && base.text === "Math" && this.p.global(base)) return this.math(node, method, sc);
      if (this.isState(base, sc)) return this.selfCall(node, method, sc);
      return this.method(node, method, base, sc);
    }
    if (ts.isIdentifier(callee)) {
      const decl = this.p.declaration(callee);
      const target = decl !== undefined && (ts.isFunctionDeclaration(decl) || ts.isVariableDeclaration(decl)) ? decl : undefined;
      const fn = target === undefined || ts.isFunctionDeclaration(target) ? target : this.contractOf(target);
      if (target !== undefined && fn !== undefined) {
        if (fn.parameters.length !== args.length) refuse("bad-arity", node, `${callee.text} takes ${fn.parameters.length} arguments`);
        if (ts.isVariableDeclaration(target) && this.isOpaque(target) && sc.action !== true)
          refuse("unsupported", node, `${callee.text} is opaque: an opaque function is called only from an action's body`);
        return { k: "apply", function: this.functions(target, node), args: args.map((a) => this.expr(a, sc)) };
      }
    }
    refuse("unsupported", node, `calling ${callee.getText()} is not supported`);
  }

  /** The function `const f = contract({...}, function f(...) {...})` declares. */
  contractOf(decl: ts.VariableDeclaration): ts.FunctionExpression | ts.ArrowFunction | undefined {
    const init = decl.initializer;
    if (init === undefined || !ts.isCallExpression(init) || this.p.library(init.expression) !== "contract") return undefined;
    const fn = init.arguments[1];
    return fn !== undefined && (ts.isFunctionExpression(fn) || ts.isArrowFunction(fn)) ? fn : undefined;
  }

  /** Whether a contract's clauses say `opaque: true`. */
  isOpaque(decl: ts.VariableDeclaration): boolean {
    const clauses = decl.initializer !== undefined && ts.isCallExpression(decl.initializer) ? decl.initializer.arguments[0] : undefined;
    if (clauses === undefined || !ts.isObjectLiteralExpression(clauses)) return false;
    return clauses.properties.some((p) => ts.isPropertyAssignment(p) && p.name.getText() === "opaque" && p.initializer.kind === ts.SyntaxKind.TrueKeyword);
  }

  /** `s.a(args)` in `enabled` or a fairness primitive: the action and its arguments. */
  private step(node: ts.Expression, sc: Scope): { action: string; args: Expr[] } {
    node = skipParens(node);
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression) && this.isState(node.expression.expression, sc)) {
      const name = node.expression.name.text;
      const a = sc.spec?.actions.get(name);
      if (a === undefined) refuse("unknown-name", node, `${sc.spec?.name ?? "the state"} has no action ${name}`);
      if (a.params !== node.arguments.length) refuse("bad-arity", node, `${name} takes ${a.params} arguments`);
      return { action: name, args: node.arguments.map((x) => this.expr(x, sc)) };
    }
    refuse("bad-clause", node, "this takes an action of the state, called: s.tick()");
  }

  /** A call of a method of the state: a `Pure` operator. */
  private selfCall(node: ts.CallExpression, method: string, sc: Scope): Expr {
    const spec = sc.spec;
    const o = spec?.operators.get(method);
    if (o !== undefined && !o.getter) {
      if (o.params !== node.arguments.length) refuse("bad-arity", node, `${method} takes ${o.params} arguments`);
      return { k: "apply", operator: method, args: node.arguments.map((a) => this.expr(a, sc)) };
    }
    if (spec?.actions.has(method)) {
      if (sc.self) refuse("unsupported", node, `calling ${method} from a body is not supported yet`);
      refuse("misplaced-clause", node, `an action is named only in enabled, weakFairness and strongFairness: ${method}`);
    }
    refuse("unknown-name", node, `${spec?.name ?? "the state"} has no operator ${method}`);
  }

  private math(node: ts.CallExpression, method: string, sc: Scope): Expr {
    const args = node.arguments.map((a) => a);
    const arg = (i: number): Expr => this.expr(args[i] as ts.Expression, sc);
    switch (method) {
      case "min":
      case "max": {
        if (args.length < 1) refuse("bad-arity", node, `Math.${method} of nothing is not an integer`);
        let out = arg(0);
        for (let i = 1; i < args.length; i++) out = op(`int.${method}`, out, arg(i));
        return out;
      }
      case "abs":
        if (args.length !== 1) refuse("bad-arity", node, "Math.abs takes 1 argument");
        return op("int.abs", arg(0));
      case "floor":
      case "trunc": {
        const inner = args.length === 1 ? skipParens(args[0] as ts.Expression) : undefined;
        if (inner !== undefined && ts.isBinaryExpression(inner) && inner.operatorToken.kind === ts.SyntaxKind.SlashToken) {
          const name = method === "floor" ? "int.div_floor" : "int.div_trunc";
          return this.arith(name, inner.left, this.expr(inner.left, sc), this.expr(inner.right, sc));
        }
        refuse("unsupported", node, `Math.${method} is supported of a division only: Math.${method}(a / b)`);
      }
      default:
        refuse("unsupported", node, `Math.${method} is not supported`);
    }
  }

  /** Values a quantifier ranges over: an array, a set, or `range`. */
  private iterable(node: ts.Expression, sc: Scope): Expr {
    const k = this.kind(node);
    if (k === "seq" || k === "set" || k === "tuple") return this.expr(node, sc);
    refuse("unsupported", node, "this ranges over an array or a set");
  }

  private asSet(node: ts.Expression, sc: Scope): Expr {
    const k = this.kind(node);
    if (k === "set") return this.expr(node, sc);
    if (k === "seq" || k === "tuple") return op("seq.elems", this.expr(node, sc));
    refuse("unsupported", node, "this takes an array or a set");
  }

  /** A method of an array, a set or a map. */
  private method(node: ts.CallExpression, method: string, base: ts.Expression, sc: Scope): Expr {
    const k = this.kind(base);
    const args = node.arguments;
    const arity = (n: number, m = n): void => {
      if (args.length < n || args.length > m) refuse("bad-arity", node, `${method} takes ${n === m ? n : `${n} to ${m}`} argument${m === 1 ? "" : "s"} here`);
    };
    const arg = (i: number): Expr => this.expr(args[i] as ts.Expression, sc);
    const fn = (i: number, n = 1): Expr => this.lambda(args[i] as ts.Expression, sc, n).fn;
    // a callback of the element and its index: over the sequence's enumeration
    const indexed = (i: number): boolean => {
      const f = skipParens(args[i] as ts.Expression);
      return (ts.isArrowFunction(f) || ts.isFunctionExpression(f)) && f.parameters.length === 2;
    };
    const pair = (i: number): Expr => {
      const f = this.lambda(args[i] as ts.Expression, sc, 2).fn as { k: "fn"; params: string[]; body: Expr };
      const t = this.fresh("t");
      const [x, j] = f.params as [string, string];
      const get = (n: number): Expr => op("tuple.get", { k: "local", name: t }, lit(n));
      return { k: "fn", params: [t], body: { k: "let", name: j, value: get(0), body: { k: "let", name: x, value: get(1), body: f.body } } };
    };
    const over = (name: string): Expr => {
      if (!indexed(0)) return op(name, self(), fn(0));
      const e = op(name, op("seq.enumerate", self()), pair(0));
      if (name !== "seq.filter") return e;
      const t = this.fresh("t");
      return op("seq.map", e, { k: "fn", params: [t], body: op("tuple.get", { k: "local", name: t }, lit(1)) });
    };
    const self = (): Expr => this.expr(base, sc);
    if (k === "seq" || k === "tuple") {
      switch (method) {
        case "includes":
          arity(1);
          return op("seq.contains", self(), arg(0));
        case "indexOf":
          arity(1);
          return op("seq.index_of", self(), arg(0));
        case "slice":
          arity(0, 2);
          return op("seq.slice_py", self(), args.length > 0 ? arg(0) : lit(null), args.length > 1 ? arg(1) : lit(null));
        case "concat": {
          let out = self();
          for (let i = 0; i < args.length; i++) out = op("seq.concat", out, arg(i));
          return out;
        }
        case "map":
          arity(1);
          return over("seq.map");
        case "filter":
          arity(1);
          return over("seq.filter");
        case "flatMap":
          arity(1);
          return over("seq.flat_map");
        case "every":
          arity(1);
          return over("seq.all");
        case "some":
          arity(1);
          return over("seq.any");
        case "reduce":
          arity(2);
          return op("seq.fold", self(), arg(1), fn(0, 2));
        case "at": {
          arity(1);
          const s = this.fresh("s");
          const i = this.fresh("i");
          const len = op("seq.len", { k: "local", name: s });
          const inRange = op("and", op("int.le", op("int.neg", len), { k: "local", name: i }), op("int.lt", { k: "local", name: i }, len));
          return {
            k: "let",
            name: s,
            value: self(),
            body: { k: "let", name: i, value: arg(0), body: { k: "if", cond: inRange, then: op("seq.at_py", { k: "local", name: s }, { k: "local", name: i }), else: lit(null) } },
          };
        }
        case "with":
          arity(2);
          return op("seq.set_py", self(), arg(0), arg(1));
        case "toReversed":
          arity(0);
          return op("seq.reverse", self());
        case "toSorted":
          if (args.length === 1 && isAscending(args[0] as ts.Expression)) return op("seq.sort", self());
          refuse("unsupported", node, "toSorted sorts integers here, as toSorted((a, b) => a - b); without a comparator JavaScript sorts them as strings");
      }
    }
    if (k === "set") {
      switch (method) {
        case "has":
          arity(1);
          return op("set.contains", self(), arg(0));
        case "union":
          arity(1);
          return op("set.union", self(), arg(0));
        case "intersection":
          arity(1);
          return op("set.inter", self(), arg(0));
        case "difference":
          arity(1);
          return op("set.diff", self(), arg(0));
        case "symmetricDifference":
          arity(1);
          return op("set.symdiff", self(), arg(0));
        case "isSubsetOf":
          arity(1);
          return op("set.subset", self(), arg(0));
        case "isSupersetOf":
          arity(1);
          return op("set.subset", arg(0), self());
        case "isDisjointFrom":
          arity(1);
          return op("eq", op("set.card", op("set.inter", self(), arg(0))), lit(0));
      }
    }
    // new Map(m).set(k, v) and new Set(s).add(v): a copy, changed
    if (isNew(base) && k === "map" && method === "set") {
      arity(2);
      return op("map.put", self(), arg(0), arg(1));
    }
    if (isNew(base) && k === "set" && method === "add") {
      arity(1);
      return op("set.insert", self(), arg(0));
    }
    if (k === "map") {
      switch (method) {
        case "has":
          arity(1);
          return op("map.has", self(), arg(0));
        case "get":
          arity(1);
          return op("map.get_or", self(), arg(0), lit(null));
      }
    }
    if (["push", "pop", "shift", "unshift", "add", "delete", "set", "clear", "sort", "reverse", "splice", "fill"].includes(method))
      refuse("unsupported", node, `${method} changes its value in place: it is a statement of a body, not part of an expression`);
    refuse("unsupported", node, `${method} is not supported here`);
  }

  private construct(node: ts.NewExpression, sc: Scope): Expr {
    const name = node.expression.getText();
    const args = node.arguments ?? [];
    if (name === "Set") {
      if (args.length === 0) return { k: "set", items: [] };
      const src = skipParens(args[0] as ts.Expression);
      if (ts.isArrayLiteralExpression(src) && !src.elements.some(ts.isSpreadElement)) return { k: "set", items: src.elements.map((e) => this.expr(e, sc)) };
      if (ts.isCallExpression(src) && ts.isPropertyAccessExpression(src.expression) && src.expression.name.text === "keys" && this.kind(src.expression.expression) === "map")
        return op("map.keys", this.expr(src.expression.expression, sc));
      return this.asSet(src, sc);
    }
    if (name === "Map") {
      if (args.length === 0) return { k: "map", entries: [] };
      const src = skipParens(args[0] as ts.Expression);
      const fromSet = this.fromSet(src, sc);
      if (fromSet !== undefined) return fromSet;
      if (ts.isArrayLiteralExpression(src)) {
        return {
          k: "map",
          entries: src.elements.map((e) => {
            e = skipParens(e);
            if (!ts.isArrayLiteralExpression(e) || e.elements.length !== 2) refuse("unsupported", e, "a Map is made of [key, value] pairs here");
            return [this.expr(e.elements[0] as ts.Expression, sc), this.expr(e.elements[1] as ts.Expression, sc)] as [Expr, Expr];
          }),
        };
      }
      if (this.kind(src) === "map") return this.expr(src, sc);
      refuse("unsupported", node, "a Map is made of [key, value] pairs, or copied from a Map");
    }
    refuse("unsupported", node, `new ${name} is not supported`);
  }

  /**
   * `new Map([...S].map((k) => [k, v]))` or `new Map(Array.from(S, (k) => [k, v]))`
   * of a set `S`: the order the set's spread shows does not reach the map.
   */
  private fromSet(src: ts.Expression, sc: Scope): Expr | undefined {
    let set: ts.Expression | undefined;
    let fn: ts.Expression | undefined;
    if (ts.isCallExpression(src) && ts.isPropertyAccessExpression(src.expression) && src.expression.name.text === "map" && src.arguments.length === 1) {
      const arr = skipParens(src.expression.expression);
      const [only] = ts.isArrayLiteralExpression(arr) ? arr.elements : [];
      if (ts.isArrayLiteralExpression(arr) && arr.elements.length === 1 && only !== undefined && ts.isSpreadElement(only)) {
        set = only.expression;
        fn = src.arguments[0];
      }
    }
    if (ts.isCallExpression(src) && ts.isPropertyAccessExpression(src.expression) && src.expression.getText() === "Array.from" && src.arguments.length === 2) {
      set = src.arguments[0];
      fn = src.arguments[1];
    }
    if (set === undefined || fn === undefined || this.kind(set) !== "set") return undefined;
    const f = skipParens(fn);
    if (!(ts.isArrowFunction(f) || ts.isFunctionExpression(f)) || f.parameters.length !== 1) return undefined;
    const body = ts.isBlock(f.body) ? undefined : skipParens(f.body);
    const [param] = f.parameters;
    if (body === undefined || !ts.isArrayLiteralExpression(body) || body.elements.length !== 2 || param === undefined) return undefined;
    const [key, value] = body.elements as unknown as [ts.Expression, ts.Expression];
    if (!ts.isIdentifier(key) || this.p.symbol(key) !== this.p.symbol(param.name))
      refuse("unsupported", f, "a Map of a set's spread maps each element to a value, as [k, v] of k; its keys are the elements");
    const { fn: lam } = this.lambda(f, sc, 1);
    const l = lam as { k: "fn"; params: string[]; body: Expr };
    const v = l.body as { k: "seq" | "tuple"; items: Expr[] };
    void value;
    return op("map.from_set", this.expr(set, sc), { k: "fn", params: l.params, body: v.items[1] as Expr });
  }

  private array(node: ts.ArrayLiteralExpression, sc: Scope): Expr {
    const tuple = this.kind(node) === "tuple";
    const parts: Expr[] = [];
    let run: Expr[] = [];
    for (const e of node.elements) {
      if (ts.isSpreadElement(e)) {
        if (tuple) refuse("unsupported", e, "a spread in a tuple is not supported");
        const k = this.kind(e.expression);
        if (k !== "seq" && k !== "tuple") refuse("unsupported", e, "a spread of a Set or Map shows the order of its insertions, which a checker does not keep");
        if (run.length > 0) parts.push({ k: "seq", items: run });
        run = [];
        parts.push(this.expr(e.expression, sc));
      } else if (ts.isOmittedExpression(e)) {
        refuse("unsupported", e, "an array with holes is not supported");
      } else {
        run.push(this.expr(e, sc));
      }
    }
    if (tuple) return { k: "tuple", items: run };
    if (run.length > 0 || parts.length === 0) parts.push({ k: "seq", items: run });
    return parts.reduce((a, b) => op("seq.concat", a, b));
  }

  private binary(node: ts.BinaryExpression, sc: Scope): Expr {
    const t = node.operatorToken.kind;
    const l = (): Expr => this.expr(node.left, sc);
    const r = (): Expr => this.expr(node.right, sc);
    // a side TypeScript knows is never evaluated, in a branch it knows is dead
    const dead = (e: ts.Expression): boolean => (this.typeOf(e).flags & ts.TypeFlags.Never) !== 0;
    const ints = (): void => {
      for (const side of [node.left, node.right]) {
        if (dead(side)) continue;
        const k = this.kind(side);
        if (k !== "int" && k !== "bigint") refuse("unsupported", side, `${ts.tokenToString(t)} is supported of integers only`);
      }
    };
    switch (t) {
      case ts.SyntaxKind.PlusToken:
        ints();
        return this.arith("int.add", node, l(), r());
      case ts.SyntaxKind.MinusToken:
        ints();
        return this.arith("int.sub", node, l(), r());
      case ts.SyntaxKind.AsteriskToken:
        ints();
        return this.arith("int.mul", node, l(), r());
      case ts.SyntaxKind.AsteriskAsteriskToken:
        ints();
        return this.arith("int.pow", node, l(), r());
      case ts.SyntaxKind.PercentToken:
        ints();
        return op("int.rem_trunc", l(), r());
      case ts.SyntaxKind.SlashToken:
        ints();
        if (this.kind(node) === "bigint") return op("int.div_trunc", l(), r());
        refuse("unsupported", node, "/ of numbers gives a fraction: write Math.floor(a / b) or Math.trunc(a / b)");
      case ts.SyntaxKind.LessThanToken:
        ints();
        return op("int.lt", l(), r());
      case ts.SyntaxKind.LessThanEqualsToken:
        ints();
        return op("int.le", l(), r());
      case ts.SyntaxKind.GreaterThanToken:
        ints();
        return op("int.gt", l(), r());
      case ts.SyntaxKind.GreaterThanEqualsToken:
        ints();
        return op("int.ge", l(), r());
      case ts.SyntaxKind.EqualsEqualsEqualsToken:
      case ts.SyntaxKind.ExclamationEqualsEqualsToken: {
        const none = (e: ts.Expression): boolean => this.types.isNone(this.typeOf(e));
        // a comparison with undefined is one of identity whatever the other side is
        for (const side of none(node.left) || none(node.right) ? [] : [node.left, node.right]) {
          if (!dead(side) && !this.types.byValue(this.typeOf(side)))
            refuse("unsupported", side, "=== compares arrays, sets and maps by reference; compare them with equal(a, b)");
        }
        return op(t === ts.SyntaxKind.EqualsEqualsEqualsToken ? "eq" : "ne", l(), r());
      }
      case ts.SyntaxKind.EqualsEqualsToken:
      case ts.SyntaxKind.ExclamationEqualsToken:
        refuse("unsupported", node, `${ts.tokenToString(t)} converts its operands; use ${t === ts.SyntaxKind.EqualsEqualsToken ? "===" : "!=="}`);
      case ts.SyntaxKind.AmpersandAmpersandToken:
      case ts.SyntaxKind.BarBarToken:
        for (const side of [node.left, node.right]) {
          if (this.kind(side) !== "bool") refuse("unsupported", side, `${ts.tokenToString(t)} of a value that is not a boolean gives one of its operands; write a conditional`);
        }
        return op(t === ts.SyntaxKind.AmpersandAmpersandToken ? "and" : "or", l(), r());
      case ts.SyntaxKind.QuestionQuestionToken: {
        const x = this.fresh("x");
        return { k: "let", name: x, value: l(), body: { k: "if", cond: op("eq", { k: "local", name: x }, lit(null)), then: r(), else: { k: "local", name: x } } };
      }
      default:
        refuse("unsupported", node, `the operator ${ts.tokenToString(t)} is not supported`);
    }
  }

  /** A condition, with JavaScript's truthiness of integers and strings. */
  truth(node: ts.Expression, sc: Scope): Expr {
    const t = this.typeOf(node);
    // never evaluated, in a branch TypeScript knows is dead: a body cannot
    // call a method or share the state, so its narrowing is sound
    if (t.flags & ts.TypeFlags.Never) return lit(false);
    const k = this.types.kind(t);
    if (k === "bool") return this.expr(node, sc);
    if (k === "int") return op("ne", this.expr(node, sc), lit(0));
    if (k === "bigint") return op("ne", this.expr(node, sc), lit(0n));
    if (k === "str") return op("ne", this.expr(node, sc), lit(""));
    if (t.isUnion() && t.types.some((m) => this.types.isNone(m))) {
      const rest = t.types.filter((m) => !this.types.isNone(m));
      const inner = rest.map((m) => this.types.kind(m));
      if (inner.every((x) => x === "seq" || x === "tuple" || x === "set" || x === "map" || x === "sort"))
        return op("ne", this.expr(node, sc), lit(null));
    }
    refuse("unsupported", node, `${this.checker.typeToString(t)} as a condition: an array, set or map is always true; test its length or size`);
  }

  // -------------------------------------------------------------------
  // Bodies
  // -------------------------------------------------------------------

  /**
   * A method's or function's body. `refuses` is whether `throw` may stand
   * in it: an action's body, where it means the step is not taken.
   */
  body(node: ts.Block, sc: Scope, refuses: boolean): Stmt[] {
    const b = new Body(this, sc, refuses);
    return b.block(node.statements);
  }

  at(node: ts.Node): At {
    return this.p.at(node);
  }

  symbol(node: ts.Node): ts.Symbol | undefined {
    return this.p.symbol(node);
  }

  kindOf(node: ts.Node): ReturnType<Types["kind"]> {
    return this.kind(node);
  }

  library(node: ts.Node): string | undefined {
    return this.p.library(node);
  }

  arithOf(name: string, node: ts.Node, ...args: Expr[]): Expr {
    return this.arith(name, node, ...args);
  }

  stateOf(node: ts.Expression, sc: Scope): boolean {
    return this.isState(node, sc);
  }
}

/** A body: its locals named apart, and the values that may be changed in place. */
class Body {
  /** Locals holding a value nothing else holds: only these change in place. */
  private freshLocals = new Set<string>();
  /** Variables a local may share its value with: they are not changed in place. */
  private shared = new Set<string>();
  /** Locals that may be a variable's own value. */
  private aliases = new Set<string>();
  /** What the loops around here iterate over: not changed in place in them. */
  private iterating: string[] = [];
  private wrote = false;

  constructor(
    private readonly l: Lower,
    private readonly sc: Scope,
    private readonly refuses: boolean,
  ) {}

  block(statements: readonly ts.Statement[]): Stmt[] {
    return statements.flatMap((s) => this.stmt(s));
  }

  private stmt(node: ts.Statement): Stmt[] {
    const sc = this.sc;
    if (ts.isBlock(node)) return this.block(node.statements);
    if (ts.isEmptyStatement(node)) return [];
    if (ts.isExpressionStatement(node)) return this.expression(node.expression);
    if (ts.isVariableStatement(node)) {
      const out: Stmt[] = [];
      for (const d of node.declarationList.declarations) out.push(...this.declare(d));
      return out;
    }
    if (ts.isIfStatement(node)) {
      const cond = this.l.truth(node.expression, sc);
      const before = new Set(this.freshLocals);
      const then = this.stmt(node.thenStatement);
      const afterThen = this.freshLocals;
      this.freshLocals = new Set(before);
      const otherwise = node.elseStatement ? this.stmt(node.elseStatement) : [];
      this.freshLocals = new Set([...afterThen].filter((x) => this.freshLocals.has(x)));
      return [{ k: "if", cond, then, else: otherwise }];
    }
    if (ts.isWhileStatement(node)) {
      const cond = this.l.truth(node.expression, sc);
      return [{ k: "while", cond, body: this.loopBody(node.statement), at: this.l.at(node) }];
    }
    if (ts.isDoStatement(node)) {
      const body = this.loopBody(node.statement);
      if (containsJump(node.statement)) refuse("unsupported", node, "break or continue in a do ... while is not supported");
      return [...body, { k: "while", cond: this.l.truth(node.expression, sc), body, at: this.l.at(node) }];
    }
    if (ts.isForOfStatement(node)) return this.forOf(node);
    if (ts.isForStatement(node)) return this.forLoop(node);
    if (ts.isBreakStatement(node) || ts.isContinueStatement(node)) {
      if (node.label !== undefined) refuse("unsupported", node, "a labelled break or continue is not supported");
      return [{ k: ts.isBreakStatement(node) ? "break" : "continue" }];
    }
    if (ts.isReturnStatement(node)) {
      return [node.expression === undefined ? { k: "return" } : { k: "return", value: this.l.expr(node.expression, sc) }];
    }
    if (ts.isThrowStatement(node)) {
      if (!this.refuses) refuse("unsupported", node, "a throw is supported in an action's body only: nothing stands for it where a function is called");
      if (this.wrote) refuse("unsupported", node, "a throw after the state is changed leaves it changed; throw before you change it");
      return [{ k: "refuse", at: this.l.at(node) }];
    }
    refuse("unsupported", node, `${describe(node)} is not supported in a body`);
  }

  private loopBody(node: ts.Statement): Stmt[] {
    const before = new Set(this.freshLocals);
    // a value fresh before the loop may be shared after a turn of it
    this.stmt(node);
    // and before it is changed, on a later turn: read the body again
    this.freshLocals = new Set([...before].filter((x) => this.freshLocals.has(x)));
    const body = this.stmt(node);
    this.freshLocals = new Set([...before].filter((x) => this.freshLocals.has(x)));
    return body;
  }

  private local(name: ts.Identifier): string {
    const s = this.l.symbol(name);
    if (s === undefined) refuse("unknown-name", name, `${name.text} is not bound`);
    let n = this.sc.locals.get(s);
    if (n === undefined) {
      const taken = new Set(this.sc.locals.values());
      n = name.text;
      for (let i = 2; taken.has(n); i++) n = `${name.text}_${i}`;
      this.sc.locals.set(s, n);
    }
    return n;
  }

  private declare(d: ts.VariableDeclaration): Stmt[] {
    if (d.initializer === undefined) {
      if (ts.isIdentifier(d.name)) this.local(d.name);
      return [];
    }
    if (ts.isIdentifier(d.name)) {
      const value = this.l.expr(d.initializer, this.sc);
      this.keep(d.initializer);
      const name = this.local(d.name);
      this.holdAlias(name, d.initializer);
      this.setFresh(name, d.initializer);
      const k = this.l.kindOf(d.initializer);
      if ((k === "seq" || k === "tuple" || k === "set" || k === "map") && !isFresh(d.initializer, this.l)) this.share(value);
      return [{ k: "assign", local: name, value }];
    }
    if (ts.isArrayBindingPattern(d.name)) {
      this.keep(d.initializer);
      const tmp = this.l.fresh("t");
      const tuple = this.l.kindOf(d.initializer) === "tuple";
      const out: Stmt[] = [{ k: "assign", local: tmp, value: this.l.expr(d.initializer, this.sc) }];
      d.name.elements.forEach((e, i) => {
        if (ts.isOmittedExpression(e)) return;
        if (e.dotDotDotToken !== undefined || e.initializer !== undefined || !ts.isIdentifier(e.name))
          refuse("unsupported", e, "this destructuring is not supported");
        const name = this.local(e.name);
        this.freshLocals.delete(name);
        const get = tuple ? op("tuple.get", { k: "local", name: tmp }, lit(i)) : op("seq.at", { k: "local", name: tmp }, lit(i));
        out.push({ k: "assign", local: name, value: get });
      });
      return out;
    }
    refuse("unsupported", d, "object destructuring is not supported");
  }

  /** The fresh local an expression names, if it names one. */
  private freshLocal(node: ts.Expression): string | undefined {
    node = skipParens(node);
    if (!ts.isIdentifier(node)) return undefined;
    const s = this.l.symbol(node);
    const name = s === undefined ? undefined : this.sc.locals.get(s);
    return name !== undefined && this.freshLocals.has(name) ? name : undefined;
  }

  /** A local holds `value`, which is not new: the variables it reads may share with it. */
  private share(value: Expr): void {
    const visit = (x: unknown): void => {
      if (Array.isArray(x)) return x.forEach(visit);
      if (typeof x !== "object" || x === null) return;
      const o = x as Record<string, unknown>;
      if (o.k === "var") this.shared.add(String(o.name));
      // an operator may give a variable's own value
      if (o.k === "apply") for (const v of this.sc.spec?.variables.keys() ?? []) this.shared.add(v);
      Object.values(o).forEach(visit);
    };
    visit(value);
  }

  /** Whether a local made from `value` holds a value nothing else holds. */
  private setFresh(name: string, value: ts.Expression): void {
    if (isFresh(value, this.l)) this.freshLocals.add(name);
    else this.freshLocals.delete(name);
  }

  /** What an assignment or a change in place writes: a variable, or a local. */
  private place(node: ts.Expression): { var: string } | { local: string } {
    node = skipParens(node);
    if (ts.isPropertyAccessExpression(node) && this.l.stateOf(node.expression, this.sc)) {
      const name = node.name.text;
      const spec = this.sc.spec;
      if (spec?.constants.has(name)) refuse("bad-write", node, `${name} is a constant`);
      if (spec?.operators.has(name) || spec?.actions.has(name)) refuse("bad-write", node, `${name} is not a variable; it cannot be assigned`);
      if (!spec?.variables.has(name)) refuse("unknown-name", node, `${spec?.name ?? "the state"} declares no variable ${name}`);
      return { var: name };
    }
    if (ts.isIdentifier(node)) {
      const s = this.l.symbol(node);
      const name = s !== undefined ? this.sc.locals.get(s) : undefined;
      if (name === undefined) refuse("unsupported", node, `${node.text} is not a local of this body`);
      return { local: name };
    }
    refuse("unsupported", node, "this assignment target is not supported");
  }

  private read(place: { var: string } | { local: string }): Expr {
    return "var" in place ? { k: "var", name: place.var } : { k: "local", name: place.local };
  }

  private write(place: { var: string } | { local: string }, value: Expr): Stmt {
    if ("var" in place) {
      this.wrote = true;
      return { k: "assign", var: place.var, value };
    }
    return { k: "assign", local: place.local, value };
  }

  private expression(node: ts.Expression): Stmt[] {
    const sc = this.sc;
    node = skipParens(node);
    if (!(ts.isCallExpression(node) && this.l.library(node.expression) === "assert")) this.keep(node);
    if (ts.isBinaryExpression(node)) {
      const t = node.operatorToken.kind;
      if (t === ts.SyntaxKind.EqualsToken) {
        const target = skipParens(node.left);
        if (ts.isElementAccessExpression(target)) {
          if (this.l.kindOf(target.expression) !== "seq") refuse("unsupported", target, "only an array's element is assigned; a tuple is assigned whole");
          const place = this.place(target.expression);
          this.mutable(place, target);
          const index = this.l.expr(target.argumentExpression, sc);
          return [this.write(place, op("seq.set", this.read(place), index, this.l.expr(node.right, sc)))];
        }
        const place = this.place(target);
        const value = this.l.expr(node.right, sc);
        const k = this.l.kindOf(node.right);
        const reference = k === "seq" || k === "tuple" || k === "set" || k === "map";
        if ("var" in place && reference && !isFresh(node.right, this.l)) {
          const from = this.freshLocal(node.right);
          if (from === undefined)
            refuse("unsupported", node, `${place.var} would share its value with what it is assigned, and a change of one would change the other; assign a copy, as [...xs]`);
          // the local and the variable now share one value
          this.freshLocals.delete(from);
          this.shared.add(place.var);
        }
        if ("local" in place) {
          this.holdAlias(place.local, node.right);
          this.setFresh(place.local, node.right);
          if (reference && !isFresh(node.right, this.l)) this.share(value);
        }
        return [this.write(place, value)];
      }
      const compound: Partial<Record<ts.SyntaxKind, string>> = {
        [ts.SyntaxKind.PlusEqualsToken]: "int.add",
        [ts.SyntaxKind.MinusEqualsToken]: "int.sub",
        [ts.SyntaxKind.AsteriskEqualsToken]: "int.mul",
        [ts.SyntaxKind.AsteriskAsteriskEqualsToken]: "int.pow",
      };
      const name = compound[t];
      if (name !== undefined) {
        const place = this.place(node.left);
        const k = this.l.kindOf(node.left);
        if (k !== "int" && k !== "bigint") refuse("unsupported", node, `${ts.tokenToString(t)} is supported of integers only`);
        return [this.write(place, this.l.arithOf(name, node.left, this.read(place), this.l.expr(node.right, sc)))];
      }
      if (t === ts.SyntaxKind.PercentEqualsToken) {
        const place = this.place(node.left);
        return [this.write(place, op("int.rem_trunc", this.read(place), this.l.expr(node.right, sc)))];
      }
    }
    if ((ts.isPrefixUnaryExpression(node) || ts.isPostfixUnaryExpression(node)) && [ts.SyntaxKind.PlusPlusToken, ts.SyntaxKind.MinusMinusToken].includes(node.operator)) {
      const place = this.place(node.operand);
      const one = this.l.kindOf(node.operand) === "bigint" ? lit(1n) : lit(1);
      const name = node.operator === ts.SyntaxKind.PlusPlusToken ? "int.add" : "int.sub";
      return [this.write(place, this.l.arithOf(name, node.operand, this.read(place), one))];
    }
    if (ts.isCallExpression(node)) {
      if (this.l.library(node.expression) === "assert") {
        const [c] = node.arguments;
        if (c === undefined) refuse("bad-arity", node, "assert takes a condition");
        return [{ k: "assert", cond: this.l.truth(c, sc), at: this.l.at(node) }];
      }
      if (ts.isPropertyAccessExpression(node.expression)) return this.mutation(node, node.expression);
    }
    refuse("unsupported", node, "a value computed and thrown away is not supported");
  }

  /**
   * What the value of `node` may itself be or hold: variables of the state,
   * and locals. A copy holds neither, and nor does an element, which nothing
   * changes in place through what holds it.
   */
  private holds(node: ts.Expression, out: Held = { vars: [], locals: [] }): Held {
    node = skipParens(node);
    if (ts.isAsExpression(node) || ts.isNonNullExpression(node) || ts.isSatisfiesExpression(node)) return this.holds(node.expression, out);
    if (ts.isArrowFunction(node)) return ts.isBlock(node.body) ? out : this.holds(node.body, out);
    const k = this.l.kindOf(node);
    if (k === "int" || k === "bigint" || k === "bool" || k === "str") return out;
    if (ts.isIdentifier(node)) {
      const s = this.l.symbol(node);
      const name = s === undefined ? undefined : this.sc.locals.get(s);
      if (name !== undefined) out.locals.push(name);
    } else if (ts.isPropertyAccessExpression(node) && this.l.stateOf(node.expression, this.sc)) {
      const name = node.name.text;
      if (this.sc.spec?.variables.has(name)) out.vars.push(name);
      // a getter may give any variable's own value
      else if (!this.sc.spec?.constants.has(name)) out.vars.push(...(this.sc.spec?.variables.keys() ?? []));
    } else if (ts.isConditionalExpression(node)) {
      this.holds(node.whenTrue, out);
      this.holds(node.whenFalse, out);
    } else if (ts.isBinaryExpression(node)) {
      this.holds(node.left, out);
      this.holds(node.right, out);
    } else if (ts.isArrayLiteralExpression(node)) {
      for (const e of node.elements) if (!ts.isSpreadElement(e)) this.holds(e, out);
    } else if (ts.isObjectLiteralExpression(node)) {
      for (const e of node.properties) {
        if (ts.isPropertyAssignment(e)) this.holds(e.initializer, out);
        else if (ts.isShorthandPropertyAssignment(e)) this.holds(e.name, out);
      }
    } else if (ts.isCallExpression(node) || ts.isNewExpression(node)) {
      const callee = skipParens(node.expression);
      const method = ts.isPropertyAccessExpression(callee) ? callee.name.text : "";
      const args = [...(node.arguments ?? [])];
      // these give a copy, holding what is written into it here
      if (COPIES.has(method) || ts.isNewExpression(node)) {
        for (const a of args) if (ts.isArrayLiteralExpression(a) || ts.isArrowFunction(a)) this.holds(a, out);
        if (method === "with") for (const a of args.slice(1)) this.holds(a, out);
      } else {
        for (const a of args) this.holds(a, out);
        if (ts.isPropertyAccessExpression(callee)) {
          // a method of the state may give any variable's own value
          if (this.l.stateOf(callee.expression, this.sc)) out.vars.push(...(this.sc.spec?.variables.keys() ?? []));
          else this.holds(callee.expression, out);
        }
      }
    }
    return out;
  }

  /** `name` is assigned `value`, which may be a variable's own. */
  private holdAlias(name: string, value: ts.Expression): void {
    const held = this.holds(value);
    if (held.vars.length > 0 || held.locals.some((x) => this.aliases.has(x))) this.aliases.add(name);
    if (!isFresh(value, this.l)) for (const x of held.locals) this.freshLocals.delete(x);
  }

  /**
   * Refuses storing in an array, set, map or object a value that a change in
   * place would show through; a local stored there changes no more.
   */
  private keep(node: ts.Node): void {
    const items: ts.Expression[] = [];
    if (ts.isArrayLiteralExpression(node)) items.push(...node.elements.filter((e) => !ts.isSpreadElement(e)));
    else if (ts.isPropertyAssignment(node)) items.push(node.initializer);
    else if (ts.isShorthandPropertyAssignment(node)) items.push(node.name);
    else if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsToken) {
      if (ts.isElementAccessExpression(skipParens(node.left))) items.push(node.right);
    } else if (ts.isArrowFunction(node) && !ts.isBlock(node.body)) items.push(node.body);
    else if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      const method = node.expression.name.text;
      if (["push", "unshift", "add", "fill"].includes(method)) items.push(...node.arguments);
      else if (method === "set" || method === "with") items.push(...node.arguments.slice(1));
    }
    for (const item of items) {
      const held = this.holds(item);
      const shared = held.vars[0] ?? held.locals.find((x) => this.aliases.has(x));
      if (shared !== undefined)
        refuse("unsupported", item, `this would share ${shared}'s value, and a change of one would change the other; hold a copy, as [...xs]`);
      for (const x of held.locals) this.freshLocals.delete(x);
    }
    ts.forEachChild(node, (child) => this.keep(child));
  }

  /** `place` changes in place: refused for a local that may share its value. */
  private mutable(place: { var: string } | { local: string }, node: ts.Node): void {
    const name = "var" in place ? place.var : place.local;
    if (this.iterating.includes(name)) refuse("unsupported", node, `${name} is changed by the loop that iterates over it; iterate over a copy, as [...xs]`);
    if ("var" in place && this.shared.has(place.var))
      refuse("unsupported", node, `a local shares its value with ${place.var}, and would change with it; assign ${place.var} a new value instead`);
    if ("local" in place && !this.freshLocals.has(place.local))
      refuse("unsupported", node, `${place.local} may share its value with the state or a caller; change a copy, as const xs = [...ys]`);
  }

  /** `xs.push(v)` and the other changes in place of an array, a set or a map. */
  private mutation(node: ts.CallExpression, callee: ts.PropertyAccessExpression): Stmt[] {
    const method = callee.name.text;
    if (this.l.stateOf(callee.expression, this.sc)) {
      refuse("unsupported", node, `calling ${method} from a body is not supported yet`);
    }
    const k = this.l.kindOf(callee.expression);
    const place = this.place(callee.expression);
    this.mutable(place, node);
    const self = this.read(place);
    const sorting = (method === "sort" || method === "toSorted") && k === "seq";
    const args = sorting ? [] : node.arguments.map((a) => this.l.expr(a, this.sc));
    const arity = (n: number): void => {
      if (args.length !== n) refuse("bad-arity", node, `${method} takes ${n} argument${n === 1 ? "" : "s"} here`);
    };
    let value: Expr | undefined;
    if (k === "seq") {
      switch (method) {
        case "push":
          value = args.reduce((s, a) => op("seq.append", s, a), self);
          break;
        case "unshift":
          value = op("seq.concat", { k: "seq", items: args }, self);
          break;
        case "pop":
        case "shift":
          arity(0);
          // JavaScript's pop of an empty array gives undefined and changes nothing
          value = { k: "if", cond: op("eq", op("seq.len", self), lit(0)), then: self, else: op(method === "pop" ? "seq.drop_last" : "seq.drop_first", self) };
          break;
        case "reverse":
          arity(0);
          value = op("seq.reverse", self);
          break;
        case "sort":
          if (node.arguments.length === 1 && isAscending(node.arguments[0] as ts.Expression)) value = op("seq.sort", self);
          else refuse("unsupported", node, "sort sorts integers here, as sort((a, b) => a - b); without a comparator JavaScript sorts them as strings");
          break;
      }
    } else if (k === "set") {
      switch (method) {
        case "add":
          arity(1);
          value = op("set.insert", self, args[0] as Expr);
          break;
        case "delete":
          arity(1);
          value = op("set.discard", self, args[0] as Expr);
          break;
        case "clear":
          arity(0);
          value = { k: "set", items: [] };
          break;
      }
    } else if (k === "map") {
      switch (method) {
        case "set":
          arity(2);
          value = op("map.put", self, args[0] as Expr, args[1] as Expr);
          break;
        case "delete":
          arity(1);
          value = op("map.remove", self, args[0] as Expr);
          break;
        case "clear":
          arity(0);
          value = { k: "map", entries: [] };
          break;
      }
    }
    if (value === undefined) refuse("unsupported", node, `${method} is not supported in a body`);
    return [this.write(place, value)];
  }

  private forOf(node: ts.ForOfStatement): Stmt[] {
    const init = node.initializer;
    if (!ts.isVariableDeclarationList(init) || init.declarations.length !== 1) refuse("unsupported", node, "for ... of declares one name");
    const decl = init.declarations[0] as ts.VariableDeclaration;
    let over: Expr;
    const src = skipParens(node.expression);
    const k = this.l.kindOf(src);
    // for (const [i, x] of xs.entries())
    if (ts.isCallExpression(src) && ts.isPropertyAccessExpression(src.expression) && src.expression.name.text === "entries" && this.l.kindOf(src.expression.expression) === "seq") {
      over = op("seq.enumerate", this.l.expr(src.expression.expression, this.sc));
    } else if (k === "seq" || k === "tuple") {
      over = this.l.expr(src, this.sc);
    } else if (k === "set" || k === "map") {
      refuse("unsupported", node, "a for ... of over a Set or Map shows the order of its insertions, which a checker does not keep; loop over a sorted array");
    } else {
      refuse("unsupported", node, "for ... of over this is not supported");
    }
    const v = this.l.fresh("v");
    const head: Stmt[] = [];
    if (ts.isIdentifier(decl.name)) {
      const name = this.local(decl.name);
      this.freshLocals.delete(name);
      head.push({ k: "assign", local: name, value: { k: "local", name: v } });
    } else if (ts.isArrayBindingPattern(decl.name)) {
      decl.name.elements.forEach((e, i) => {
        if (ts.isOmittedExpression(e)) return;
        if (!ts.isIdentifier(e.name) || e.dotDotDotToken !== undefined) refuse("unsupported", e, "this destructuring is not supported");
        const name = this.local(e.name);
        this.freshLocals.delete(name);
        head.push({ k: "assign", local: name, value: op("tuple.get", { k: "local", name: v }, lit(i)) });
      });
    } else {
      refuse("unsupported", decl, "object destructuring is not supported");
    }
    const entries = ts.isCallExpression(src) && ts.isPropertyAccessExpression(src.expression) && src.expression.name.text === "entries";
    const live = this.holds(entries ? ((src as ts.CallExpression).expression as ts.PropertyAccessExpression).expression : src);
    const outer = this.iterating;
    this.iterating = [...outer, ...live.vars, ...live.locals];
    const body = this.loopBody(node.statement);
    this.iterating = outer;
    return [{ k: "for", var: v, over, body: [...head, ...body] }];
  }

  /** `for (init; cond; update)`, as a while loop. */
  private forLoop(node: ts.ForStatement): Stmt[] {
    if (containsContinue(node.statement)) refuse("unsupported", node, "continue in a for (;;) loop is not supported; use for ... of");
    const out: Stmt[] = [];
    if (node.initializer !== undefined) {
      if (ts.isVariableDeclarationList(node.initializer)) {
        for (const d of node.initializer.declarations) out.push(...this.declare(d));
      } else {
        out.push(...this.expression(node.initializer));
      }
    }
    const cond = node.condition === undefined ? lit(true) : this.l.truth(node.condition, this.sc);
    const body = this.loopBody(node.statement);
    const update = node.incrementor === undefined ? [] : this.expression(node.incrementor);
    out.push({ k: "while", cond, body: [...body, ...update], at: this.l.at(node) });
    return out;
  }
}

interface Held {
  vars: string[];
  locals: string[];
}

/** Methods of an array, set or map that give a new one. */
const COPIES = new Set(["slice", "concat", "map", "filter", "flatMap", "toReversed", "toSorted", "with", "union", "intersection", "difference", "symmetricDifference"]);

function skipParens(node: ts.Expression): ts.Expression {
  while (ts.isParenthesizedExpression(node)) node = node.expression;
  return node;
}

/** Whether a value is made new where it is written: nothing else holds it. */
function isFresh(value: ts.Expression, l: Lower): boolean {
  value = skipParens(value);
  if (ts.isArrayLiteralExpression(value) || isNew(value)) return true;
  if (ts.isCallExpression(value) && ts.isPropertyAccessExpression(value.expression)) {
    const m = value.expression.name.text;
    const k = l.kindOf(value.expression.expression);
    if ((k === "seq" || k === "tuple") && ["slice", "concat", "map", "filter", "flatMap", "toReversed", "toSorted", "with"].includes(m)) return true;
    if (k === "set" && ["union", "intersection", "difference", "symmetricDifference"].includes(m)) return true;
  }
  if (ts.isCallExpression(value) && l.library(value.expression) === "range") return true;
  const k = l.kindOf(value);
  return !(k === "seq" || k === "tuple" || k === "set" || k === "map");
}

/** Whether a comparator is `(a, b) => a - b`. */
function isAscending(node: ts.Expression): boolean {
  node = skipParens(node);
  if (!ts.isArrowFunction(node) || node.parameters.length !== 2) return false;
  const [a, b] = node.parameters.map((p) => p.name.getText());
  const body = node.body;
  return ts.isBinaryExpression(body) && body.operatorToken.kind === ts.SyntaxKind.MinusToken && body.left.getText() === a && body.right.getText() === b;
}

function containsContinue(node: ts.Node): boolean {
  let found = false;
  const visit = (n: ts.Node): void => {
    if (found || ts.isFunctionLike(n) || ts.isIterationStatement(n, false)) return;
    if (ts.isContinueStatement(n)) found = true;
    ts.forEachChild(n, visit);
  };
  ts.forEachChild(node, visit);
  return found || ts.isContinueStatement(node);
}

function containsJump(node: ts.Node): boolean {
  let found = false;
  const visit = (n: ts.Node): void => {
    if (found || ts.isFunctionLike(n) || ts.isIterationStatement(n, false)) return;
    if (ts.isContinueStatement(n) || ts.isBreakStatement(n)) found = true;
    ts.forEachChild(n, visit);
  };
  ts.forEachChild(node, visit);
  return found;
}

function describe(node: ts.Node): string {
  const kind = ts.SyntaxKind[node.kind]
    .replace(/(Statement|Expression|Declaration|Keyword)$/, "")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .toLowerCase();
  return `${kind === "" ? "this" : kind}`;
}

/** Whether an expression is `new Map(...)` or `new Set(...)`, or a change of one. */
function isNew(node: ts.Expression): boolean {
  node = skipParens(node);
  if (ts.isNewExpression(node)) return true;
  return ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression) && ["set", "add"].includes(node.expression.name.text) && isNew(node.expression.expression);
}
