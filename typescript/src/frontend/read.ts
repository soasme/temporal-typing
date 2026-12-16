/** Specifications, contracts and models, read from a program into a document. */

import ts from "typescript";

import type * as ir from "./ir.js";
import { type Expr, type Pred, type Stmt, type Type, type Value, VERSION } from "./ir.js";
import { Lower, type Scope, type Shape } from "./lower.js";
import { type Program, Refused, refuse } from "./program.js";
import { Types, type WhereRef } from "./types.js";

/** Each clause's kind, by the library's name for it. */
const CLAUSES: Record<string, ir.ClauseKind | "init"> = {
  assume: "assume",
  init: "init",
  invariant: "invariant",
  actionInvariant: "action_invariant",
  property: "property",
  fairness: "fairness",
  cover: "cover",
};

/** The level each clause allows: 0 constant, 1 state, 2 action, 3 temporal (semantics.md §2). */
const LEVEL: Record<ir.ClauseKind | "init" | "requires" | "action" | "ensures" | "where" | "state_constraint" | "action_constraint", number> = {
  assume: 0,
  init: 1,
  invariant: 1,
  action_invariant: 2,
  property: 3,
  fairness: 3,
  cover: 1,
  requires: 1,
  action: 2,
  ensures: 2,
  where: 1,
  state_constraint: 1,
  action_constraint: 2,
};

interface ClassInfo {
  decl: ts.ClassDeclaration;
  qualname: string;
  /** The spec, once read; undefined while it is read. */
  spec?: ir.Spec | null;
  shape?: Shape;
}

export class Reader {
  private readonly types: Types;
  private readonly lower: Lower;
  private readonly classes = new Map<ts.ClassDeclaration, ClassInfo>();
  private readonly specs: ir.Spec[] = [];
  private readonly functions = new Map<ts.Node, ir.Function | null>();
  private readonly fnList: ir.Function[] = [];
  /** The units each unit reads: a spec's bases and refinement targets, the functions it calls. */
  private readonly deps = new Map<string, Set<string>>();
  /** The unit being read: what a function it calls is a dependency of. */
  private current: string | null = null;

  constructor(private readonly p: Program) {
    this.types = new Types(p);
    this.lower = new Lower(p, this.types, (decl, at) => this.fn(decl, at));
  }

  read(): ir.Document {
    for (const source of this.p.own()) this.runtime(source);
    const models: { node: ts.VariableDeclaration; call: ts.NewExpression }[] = [];
    for (const source of this.p.sources()) {
      for (const stmt of source.statements) {
        if (ts.isClassDeclaration(stmt) && this.specDecorator(stmt) !== undefined) this.classInfo(stmt);
        if (ts.isVariableStatement(stmt)) {
          for (const d of stmt.declarationList.declarations) {
            const init = d.initializer;
            if (init !== undefined && ts.isNewExpression(init) && this.p.library(init.expression) === "Model") models.push({ node: d, call: init });
            if (init !== undefined && ts.isCallExpression(init) && this.p.library(init.expression) === "contract") this.contract(d, init);
          }
        }
      }
    }
    for (const info of this.classes.values()) this.spec(info);
    const out: ir.Model[] = models.map((m) => this.model(m.node, m.call));
    // each model's diagnostics: of what it reads, and errors outside every unit of its files
    const diagnostics = this.p.diagnostics;
    for (const m of out) {
      const units = this.closure(m.name, m.spec ?? m.contract);
      const files = new Set<number>([m.at[0]]);
      for (const s of this.specs) if (units.has(s.qualname)) files.add(s.at[0]);
      for (const f of this.fnList) if (units.has(f.qualname)) files.add(f.at[0]);
      m.diagnostics = diagnostics
        .map((x, i) => ({ x, i }))
        .filter(({ x }) => (x.unit === null ? files.has(x.d.at[0]) : units.has(x.unit)))
        .map(({ i }) => i);
    }
    return {
      temporal_ir: VERSION,
      language: "typescript",
      files: this.p.files,
      specs: this.specs,
      functions: this.fnList,
      models: out,
      diagnostics: diagnostics.map((x) => x.d),
    };
  }

  /**
   * Refuses what runs when the module is imported and may change what the
   * front-end reads as declared: a statement at its top level other than a
   * definition, an import or a name bound; a decorator other than the
   * library's; and in a class, a static block.
   */
  private runtime(source: ts.SourceFile): void {
    const refused = (node: ts.Node, why: string): void => this.p.add(null, "unsupported", this.p.at(node), why);
    for (const s of source.statements) {
      const what = runs(s);
      if (what !== undefined) refused(s, `${what} runs when the module is imported, and may change what the front-end reads as declared`);
    }
    for (const c of source.statements.filter(ts.isClassDeclaration)) {
      const name = c.name?.text ?? "default";
      const decorated = (d: ts.Decorator, of: string): void => {
        if (this.p.library(ts.isCallExpression(d.expression) ? d.expression.expression : d.expression) === undefined)
          refused(d, `a decorator may replace ${of} with what the front-end does not read`);
      };
      for (const d of ts.getDecorators(c) ?? []) decorated(d, name);
      for (const m of c.members) {
        if (ts.isClassStaticBlockDeclaration(m)) refused(m, `a static block in ${name} runs as it is declared, and may change what it declares`);
        for (const d of (ts.canHaveDecorators(m) ? ts.getDecorators(m) : undefined) ?? []) decorated(d, m.name?.getText() ?? name);
      }
    }
  }

  /** A model's own unit and every unit it reads. */
  private closure(model: string, unit: string | null): Set<string> {
    const out = new Set<string>([`model:${model}`]);
    const todo = unit === null ? [] : [unit];
    while (todo.length > 0) {
      const u = todo.pop() as string;
      if (out.has(u)) continue;
      out.add(u);
      todo.push(...(this.deps.get(u) ?? []));
    }
    return out;
  }

  private depend(on: string): void {
    if (this.current === null || this.current === on) return;
    let set = this.deps.get(this.current);
    if (set === undefined) this.deps.set(this.current, (set = new Set()));
    set.add(on);
  }

  private specDecorator(c: ts.ClassDeclaration): ts.Decorator | undefined {
    return ts.getDecorators(c)?.find((d) => ts.isCallExpression(d.expression) && this.p.library(d.expression.expression) === "spec");
  }

  private classInfo(decl: ts.ClassDeclaration): ClassInfo {
    let info = this.classes.get(decl);
    if (info === undefined) {
      const name = decl.name?.text ?? "default";
      info = { decl, qualname: `${this.p.module(decl.getSourceFile())}.${name}` };
      this.classes.set(decl, info);
    }
    return info;
  }

  /** The specification a class declares, read once; null when it is refused. */
  private spec(info: ClassInfo): ir.Spec | null {
    if (info.spec !== undefined) return info.spec;
    info.spec = null;
    const outer = this.current;
    this.current = info.qualname;
    try {
      const spec = this.readSpec(info);
      info.spec = spec;
      this.specs.push(spec);
      return spec;
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      this.p.refused(info.qualname, e);
      return null;
    } finally {
      this.current = outer;
    }
  }

  private role(node: ts.TypeNode | undefined): { role: "constant" | "state" | "ghost"; type: ts.TypeNode } | undefined {
    if (node === undefined || !ts.isTypeReferenceNode(node)) return undefined;
    const lib = this.p.library(node.typeName);
    const roles: Record<string, "constant" | "state" | "ghost"> = { Constant: "constant", State: "state", Ghost: "ghost" };
    const role = lib === undefined ? undefined : roles[lib];
    const [arg] = node.typeArguments ?? [];
    if (role === undefined) return undefined;
    if (arg === undefined) refuse("missing-type", node, `${lib} takes the field's type: ${lib}<T>`);
    return { role, type: arg };
  }

  /** Whether a method or getter returns `Pure<T>`, and `T`. */
  private pure(node: ts.MethodDeclaration | ts.GetAccessorDeclaration): ts.TypeNode | undefined {
    const t = node.type;
    if (t !== undefined && ts.isTypeReferenceNode(t) && this.p.library(t.typeName) === "Pure") {
      const [arg] = t.typeArguments ?? [];
      if (arg === undefined) refuse("missing-type", t, "Pure takes the type it returns: Pure<T>");
      return arg;
    }
    return undefined;
  }

  private decorators(node: ts.HasDecorators): { name: string; call: ts.CallExpression }[] {
    const out: { name: string; call: ts.CallExpression }[] = [];
    for (const d of ts.getDecorators(node) ?? []) {
      const e = d.expression;
      const call = ts.isCallExpression(e) ? e : undefined;
      const name = this.p.library(call?.expression ?? e);
      if (name === undefined) continue;
      if (call === undefined) refuse("misplaced-clause", d, `@${name} is called: @${name}(...)`);
      out.push({ name, call });
    }
    return out;
  }

  /** The shape of a class and its bases: what predicates and bodies may name. */
  private shapeOf(info: ClassInfo): Shape {
    if (info.shape !== undefined) return info.shape;
    const shape: Shape = { name: info.decl.name?.text ?? "default", variables: new Map(), constants: new Set(), operators: new Map(), actions: new Map() };
    for (const c of this.lineage(info.decl)) {
      for (const m of elements(c)) {
        const name = m.name !== undefined && (ts.isIdentifier(m.name) || ts.isPrivateIdentifier(m.name)) ? m.name.text : undefined;
        if (name === undefined) continue;
        if (ts.isPropertyDeclaration(m) || ts.isParameter(m)) {
          const r = this.role(m.type);
          if (r?.role === "constant") shape.constants.add(name);
          else if (r !== undefined) shape.variables.set(name, { ghost: r.role === "ghost" });
          else if (ts.isPropertyDeclaration(m) && this.decorators(m).some((d) => d.name === "action") && m.type !== undefined && ts.isFunctionTypeNode(m.type))
            shape.actions.set(name, { params: m.type.parameters.length });
        } else if ((ts.isMethodDeclaration(m) || ts.isGetAccessorDeclaration(m)) && this.pure(m) !== undefined) {
          shape.operators.set(name, { getter: ts.isGetAccessorDeclaration(m), params: m.parameters.length });
        } else if (ts.isMethodDeclaration(m) && this.decorators(m).some((d) => d.name === "action")) {
          shape.actions.set(name, { params: m.parameters.length });
        }
      }
    }
    info.shape = shape;
    return shape;
  }

  /** A class and the classes it extends, the base first. */
  private lineage(decl: ts.ClassDeclaration): ts.ClassDeclaration[] {
    const out: ts.ClassDeclaration[] = [];
    let c: ts.ClassDeclaration | undefined = decl;
    while (c !== undefined && !out.includes(c)) {
      out.unshift(c);
      const ext = c.heritageClauses?.find((h) => h.token === ts.SyntaxKind.ExtendsKeyword)?.types[0];
      if (ext === undefined) break;
      const base = this.p.declaration(ext.expression);
      if (base === undefined || !ts.isClassDeclaration(base)) refuse("unresolved-import", ext, `cannot read the class ${ext.expression.getText()} from source`);
      if (this.specDecorator(base) !== undefined) this.depend(this.classInfo(base).qualname);
      c = base;
    }
    return out;
  }

  private readSpec(info: ClassInfo): ir.Spec {
    const decl = info.decl;
    const shape = this.shapeOf(info);
    const spec: ir.Spec = {
      name: shape.name,
      qualname: info.qualname,
      at: this.p.at(decl.name ?? decl),
      constants: [],
      variables: [],
      init: [],
      clauses: [],
      operators: [],
      actions: [],
      refinements: [],
    };
    const inits: Pred[] = [];
    const initExprs: Expr[] = [];
    const defaults = new Map<string, Value>();
    const actions = new Map<string, ir.Action>();
    const operators = new Map<string, ir.Operator>();
    const refinements = new Map<string, ir.Refinement>();
    const clauseNames = new Set<string>();
    for (const c of this.lineage(decl)) {
      const dec = this.specDecorator(c);
      if (dec !== undefined) {
        for (const [name, kind, pred, node] of this.clauses(dec, shape)) {
          if (clauseNames.has(name) && c === decl) refuse("duplicate-clause", node, `two clauses are named ${name}`);
          clauseNames.add(name);
          if (kind === "init") {
            inits.push(pred);
            initExprs.push(pred.expr);
          } else {
            spec.clauses = spec.clauses.filter((x) => x.name !== name);
            spec.clauses.push({ kind, name, pred });
          }
        }
      }
      for (const m of elements(c)) this.member(m, shape, spec, defaults, actions, operators, refinements);
    }
    spec.actions = [...actions.values()];
    spec.operators = [...operators.values()];
    spec.refinements = [...refinements.values()];
    // Init: each Init clause, and each default no Init clause mentions
    for (const v of spec.variables) {
      const d = defaults.get(v.name);
      const mentioned = initExprs.some((e) => mentions(e, v.name));
      if (!mentioned && d !== undefined) spec.init.push({ expr: { k: "op", op: "eq", args: [{ k: "var", name: v.name }, { k: "lit", v: d }] }, at: v.at });
      else if (!mentioned && !hasModifier(decl, ts.SyntaxKind.AbstractKeyword))
        this.p.add(info.qualname, "no-init", v.at, `${v.name} has no initial value: give it a default, or an init clause`);
    }
    spec.init.push(...inits);
    return spec;
  }

  /** The clauses of `@spec({...})`: name, kind, predicate. */
  private clauses(dec: ts.Decorator, shape: Shape): [string, ir.ClauseKind | "init", Pred, ts.Node][] {
    const call = dec.expression as ts.CallExpression;
    const [arg] = call.arguments;
    if (arg === undefined) return [];
    if (!ts.isObjectLiteralExpression(arg)) refuse("bad-clause", arg, "@spec takes its clauses as an object: @spec({ name: invariant(...) })");
    const out: [string, ir.ClauseKind | "init", Pred, ts.Node][] = [];
    for (const prop of arg.properties) {
      if (!ts.isPropertyAssignment(prop) || !(ts.isIdentifier(prop.name) || ts.isStringLiteral(prop.name)))
        refuse("bad-clause", prop, "a clause is name: kind(predicate)");
      const name = prop.name.text;
      const value = prop.initializer;
      if (!ts.isCallExpression(value)) refuse("bad-clause", value, "a clause is a call, as invariant((s: C) => ...)");
      const lib = this.p.library(value.expression);
      const kind = lib === undefined ? undefined : CLAUSES[lib];
      if (kind === undefined) refuse("bad-clause", value, `${value.expression.getText()} is no clause`);
      const [p] = value.arguments;
      if (p === undefined || value.arguments.length !== 1) refuse("bad-clause", value, `${lib} takes one predicate`);
      out.push([name, kind, this.pred(p, shape, kind, [], undefined), prop]);
    }
    return out;
  }

  /**
   * A predicate: an arrow function whose first parameter is the state and
   * whose others bind `params` by position, then `result` where one is given.
   */
  private pred(
    node: ts.Expression,
    shape: Shape | undefined,
    clause: keyof typeof LEVEL,
    params: { name: string; symbol?: ts.Symbol }[],
    result: "first" | undefined,
    stateless = false,
  ): Pred {
    const fn = node;
    if (!ts.isArrowFunction(fn) && !ts.isFunctionExpression(fn)) refuse("bad-clause", node, "a predicate is an arrow function, as (s: C) => ...");
    const sc: Scope = { spec: shape, self: false, params: new Map(), locals: new Map() };
    const ps = [...fn.parameters];
    if (!stateless) {
      const s = ps.shift();
      if (s !== undefined) {
        if (!ts.isIdentifier(s.name)) refuse("bad-binding", s, "the state parameter is a name");
        sc.state = this.p.symbol(s.name);
      }
    }
    if (result === "first") {
      const r = ps.shift();
      if (r !== undefined) sc.result = this.p.symbol(r.name);
    }
    if (ps.length > params.length) refuse("bad-binding", ps[params.length] as ts.Node, `the predicate takes ${ps.length} parameters where ${params.length} are given`);
    ps.forEach((p, i) => {
      const s = this.p.symbol(p.name);
      if (s !== undefined) sc.params.set(s, (params[i] as { name: string }).name);
    });
    const expr = this.lower.result(fn.body, sc);
    const [level, what] = levelOf(expr);
    if (level > LEVEL[clause]) refuse("level-error", fn, `${what} is above the level of ${clauseName(clause)}`);
    if (clause !== "fairness" && containsFair(expr)) refuse("misplaced-clause", fn, "weakFairness and strongFairness belong in a fairness clause");
    return { expr, at: this.p.at(fn) };
  }

  private member(
    m: ts.ClassElement | ts.ParameterDeclaration,
    shape: Shape,
    spec: ir.Spec,
    defaults: Map<string, Value>,
    actions: Map<string, ir.Action>,
    operators: Map<string, ir.Operator>,
    refinements: Map<string, ir.Refinement>,
  ): void {
    const name = m.name !== undefined && ts.isIdentifier(m.name) ? m.name.text : undefined;
    if (name === undefined) return;
    if (ts.isPropertyDeclaration(m) && this.decorators(m).length > 0 && this.role(m.type) === undefined) {
      if (m.type === undefined || !ts.isFunctionTypeNode(m.type))
        refuse("misplaced-clause", m, `@action on a field declares an action with no body: give the field a function type, as ${name}!: () => void`);
      this.action(m, m.type.parameters, m.type.type, null, shape, actions);
      return;
    }
    if (ts.isPropertyDeclaration(m) || ts.isParameter(m)) {
      const r = this.role(m.type);
      if (r === undefined) return;
      const tsType = this.p.checker.getTypeFromTypeNode(r.type);
      let type = this.types.of(tsType, r.type);
      if (m.questionToken !== undefined) type = { t: "union", of: [type, { t: "none" }] };
      const field: ir.Field = { name, type, wheres: this.wheres(tsType, r.type, shape), at: this.p.at(m.name) };
      if (r.role === "ghost") field.ghost = true;
      if (m.initializer !== undefined) {
        const v = this.value(m.initializer, type);
        if (r.role === "constant") field.default = v;
        else defaults.set(name, v);
      }
      const list = r.role === "constant" ? spec.constants : spec.variables;
      const i = list.findIndex((f) => f.name === name);
      if (i >= 0) list.splice(i, 1);
      list.push(field);
      return;
    }
    if (!ts.isMethodDeclaration(m) && !ts.isGetAccessorDeclaration(m)) return;
    const pureType = this.pure(m);
    const decs = ts.isMethodDeclaration(m) ? this.decorators(m) : [];
    const params = m.parameters.map((p) => this.param(p, shape));
    if (pureType !== undefined) {
      if (decs.some((d) => d.name === "action")) refuse("role-conflict", m, `${name} is both an action and Pure`);
      if (m.body === undefined) refuse("no-transition", m, `the operator ${name} has no body`);
      const sc = this.bodyScope(shape, m.parameters, params);
      operators.set(name, { name, params, returns: this.types.of(this.p.checker.getTypeFromTypeNode(pureType), pureType), body: this.lower.body(m.body, sc, false), at: this.p.at(m.name) });
      return;
    }
    const refine = decs.find((d) => d.name === "refines");
    if (refine !== undefined && ts.isMethodDeclaration(m)) {
      refinements.set(name, this.refinement(m, refine.call, shape));
      return;
    }
    const act = decs.find((d) => d.name === "action");
    if (act === undefined) {
      for (const d of decs) refuse("misplaced-clause", d.call, `@${d.name} belongs on an action`);
      if (ts.isMethodDeclaration(m) && m.body !== undefined && !hasModifier(m, ts.SyntaxKind.PrivateKeyword) && writesState(m.body))
        this.p.add(spec.qualname, "unannotated-mutator", this.p.at(m.name), `${name} changes the state but is no action: a checker does not check it`);
      return;
    }
    if (!ts.isMethodDeclaration(m)) return;
    this.action(m, m.parameters, m.type, m.body ?? null, shape, actions);
  }

  /** An action: a method, or a field of function type, which has no body. */
  private action(
    m: ts.MethodDeclaration | ts.PropertyDeclaration,
    parameters: readonly ts.ParameterDeclaration[],
    returnType: ts.TypeNode | undefined,
    block: ts.Block | null,
    shape: Shape,
    actions: Map<string, ir.Action>,
  ): void {
    const name = m.name.getText();
    const decs = this.decorators(m);
    const act = decs.find((d) => d.name === "action") as { name: string; call: ts.CallExpression };
    for (const p of parameters) if (p.type === undefined) refuse("missing-type", p, `the parameter ${p.name.getText()} has no type`);
    const params = parameters.map((p) => this.param(p, shape));
    const base = actions.get(name);
    const own = { name, params, symbols: parameters.map((p) => this.p.symbol(p.name)) };
    const bound = own.params.map((p, i) => ({ name: p.name, symbol: own.symbols[i] }));
    const one = (d: { name: string; call: ts.CallExpression }): ts.Expression | undefined => {
      if (d.call.arguments.length > 1) refuse("bad-clause", d.call, `@${d.name} takes one predicate`);
      return d.call.arguments[0];
    };
    const actionArg = one(act);
    const pred = actionArg === undefined ? null : this.pred(actionArg, shape, "action", bound, undefined);
    const requires = decs.filter((d) => d.name === "requires").map((d) => this.pred(one(d) ?? d.call, shape, "requires", bound, undefined));
    const ensures = decs.filter((d) => d.name === "ensures").map((d) => this.pred(one(d) ?? d.call, shape, "ensures", bound, "first"));
    const mods = decs.filter((d) => d.name === "modifies");
    if (mods.length > 1) refuse("duplicate-clause", mods[1]?.call as ts.Node, `${name} has two @modifies`);
    let modifies: string[] | undefined;
    if (mods[0] !== undefined) {
      modifies = mods[0].call.arguments.map((a) => {
        if (!ts.isStringLiteral(a)) refuse("bad-clause", a, "@modifies takes variable names, as strings");
        if (shape.constants.has(a.text)) refuse("bad-write", a, `${a.text} is a constant`);
        if (!shape.variables.has(a.text)) refuse("unknown-name", a, `${shape.name} declares no variable ${a.text}`);
        return a.text;
      });
      if (new Set(modifies).size !== modifies.length) refuse("duplicate-clause", mods[0].call, "@modifies names a variable twice");
    }
    const returns = this.returnType(returnType);
    const body = block === null ? null : this.lower.body(block, { ...this.bodyScope(shape, parameters, params), action: true }, true);
    // an override keeps its base's clauses
    if (base !== undefined) {
      if (base.params.length !== params.length) refuse("bad-binding", m, `${name} overrides an action with other parameters`);
      if (pred === null && requires.length === 0 && ensures.length === 0) {
        actions.set(name, { ...base, body, at: this.p.at(m.name), frame: frameOf(modifies, body, base.pred, shape) });
        return;
      }
    }
    if (body === null && pred === null) refuse("no-transition", m, `${name} has neither a body nor a predicate`);
    actions.set(name, {
      name,
      params,
      returns: returns.type,
      return_wheres: returns.wheres,
      requires,
      pred,
      ensures,
      frame: frameOf(modifies, body, pred, shape),
      body,
      at: this.p.at(m.name),
    });
  }

  private returnType(node: ts.TypeNode | undefined): { type: Type; wheres: ir.Where[] } {
    if (node === undefined || node.kind === ts.SyntaxKind.VoidKeyword) return { type: { t: "none" }, wheres: [] };
    const t = this.p.checker.getTypeFromTypeNode(node);
    return { type: this.types.of(t, node), wheres: this.wheres(t, node, undefined) };
  }

  private bodyScope(shape: Shape, nodes: readonly ts.ParameterDeclaration[], params: ir.Param[]): Scope {
    const sc: Scope = { spec: shape, self: true, params: new Map(), locals: new Map() };
    nodes.forEach((p, i) => {
      const s = this.p.symbol(p.name);
      if (s !== undefined) sc.params.set(s, (params[i] as ir.Param).name);
    });
    return sc;
  }

  private param(p: ts.ParameterDeclaration, shape: Shape | undefined): ir.Param {
    if (!ts.isIdentifier(p.name)) refuse("unsupported", p, "a destructured parameter is not supported");
    if (p.type === undefined) refuse("missing-type", p, `the parameter ${p.name.text} has no type`);
    if (p.questionToken !== undefined || p.initializer !== undefined || p.dotDotDotToken !== undefined)
      refuse("unsupported", p, "an optional, default or rest parameter is not supported");
    const t = this.p.checker.getTypeFromTypeNode(p.type);
    return { name: p.name.text, type: this.types.of(t, p.type), wheres: this.wheres(t, p.type, shape) };
  }

  /** The `Where` predicates of a type: each a function of one value. */
  private wheres(t: ts.Type, at: ts.TypeNode, shape: Shape | undefined): ir.Where[] {
    const types = t.isUnion() ? t.types : [t];
    const out: ir.Where[] = [];
    const narrowed = types.filter((m) => this.types.wheres(m, at).wheres.length > 0);
    const others = types.filter((m) => !narrowed.includes(m));
    if (narrowed.length > 1 || (narrowed.length === 1 && others.some((m) => !this.types.isNone(m))))
      refuse("unsupported", at, "a Where in a union is supported beside undefined only, as Where<number, typeof p> | undefined");
    for (const m of narrowed) {
      for (const w of this.types.wheres(m, at).wheres) {
        const where = this.where(w, shape);
        // of a union with undefined, the predicate holds of the defined values only
        if (others.length > 0) {
          const x: Expr = { k: "local", name: where.bind };
          where.expr = { k: "op", op: "or", args: [{ k: "op", op: "eq", args: [x, { k: "lit", v: null }] }, where.expr] };
        }
        out.push(where);
      }
    }
    return out;
  }

  private where(w: WhereRef, shape: Shape | undefined): ir.Where {
    let fn: ts.Node | undefined = w.decl;
    if (ts.isVariableDeclaration(fn)) fn = fn.initializer;
    if (fn === undefined || !(ts.isFunctionDeclaration(fn) || ts.isArrowFunction(fn) || ts.isFunctionExpression(fn)) || fn.body === undefined)
      refuse("bad-clause", w.at, "a Where's predicate is a function of one value");
    const [x] = fn.parameters;
    if (x === undefined || fn.parameters.length !== 1 || !ts.isIdentifier(x.name)) refuse("bad-clause", fn, "a Where's predicate takes one value");
    const s = this.p.symbol(x.name);
    const bind = x.name.text;
    const sc: Scope = { spec: shape, self: false, params: new Map(), locals: new Map() };
    if (s !== undefined) sc.locals.set(s, bind);
    const expr = this.lower.result(fn.body, sc);
    const [level, what] = levelOf(expr);
    if (level > 1) refuse("level-error", fn, `${what} is above the level of a Where`);
    return { bind, expr, at: this.p.at(fn) };
  }

  private refinement(m: ts.MethodDeclaration, call: ts.CallExpression, shape: Shape): ir.Refinement {
    const [target] = call.arguments;
    const decl = target === undefined ? undefined : this.p.declaration(target);
    if (target === undefined || decl === undefined || !ts.isClassDeclaration(decl) || this.specDecorator(decl) === undefined)
      refuse("unresolved-import", call, "@refines takes a specification class read from source");
    const abs = this.classInfo(decl);
    this.depend(abs.qualname);
    const absShape = this.shapeOf(abs);
    const body = m.body?.statements;
    const ret = body?.length === 1 ? body[0] : undefined;
    if (ret === undefined || !ts.isReturnStatement(ret) || ret.expression === undefined || !ts.isObjectLiteralExpression(ret.expression))
      refuse("bad-clause", m, "a refinement returns an object literal: return { items: ... }");
    const sc: Scope = { spec: shape, self: true, params: new Map(), locals: new Map() };
    const mapping: [string, Expr][] = [];
    for (const prop of ret.expression.properties) {
      if (!ts.isPropertyAssignment(prop) && !ts.isShorthandPropertyAssignment(prop)) refuse("bad-clause", prop, "a mapping is name: expression");
      const name = prop.name.getText();
      if (!absShape.variables.has(name) && !absShape.constants.has(name)) refuse("unknown-name", prop, `${absShape.name} declares no ${name}`);
      const e = ts.isPropertyAssignment(prop) ? prop.initializer : prop.name;
      mapping.push([name, this.lower.expr(e, sc)]);
    }
    for (const v of absShape.variables.keys()) {
      if (!mapping.some(([n]) => n === v)) refuse("missing-mapping", m, `the refinement of ${absShape.name} does not say what ${v} is`);
    }
    for (const c of absShape.constants) {
      if (!mapping.some(([n]) => n === c) && !shape.constants.has(c)) refuse("missing-mapping", m, `the refinement of ${absShape.name} does not say what ${c} is`);
    }
    return { name: m.name.getText(), target: abs.qualname, mapping, at: this.p.at(m.name) };
  }

  /** A function a predicate or body calls: read once, by its qualified name. */
  private fn(decl: ts.FunctionDeclaration | ts.VariableDeclaration, at: ts.Node): string {
    if (ts.isVariableDeclaration(decl)) {
      const qualname = this.contract(decl, decl.initializer as ts.CallExpression);
      this.depend(qualname);
      return qualname;
    }
    const qualname = `${this.p.module(decl.getSourceFile())}.${decl.name?.text ?? "default"}`;
    this.depend(qualname);
    if (this.functions.has(decl)) return qualname;
    this.functions.set(decl, null);
    const outer = this.current;
    this.current = qualname;
    try {
      if (decl.body === undefined) refuse("no-transition", decl, `${decl.name?.text} has no body`);
      if (decl.type === undefined) refuse("missing-type", decl, `${decl.name?.text} has no return type`);
      const params = decl.parameters.map((p) => this.param(p, undefined));
      const sc: Scope = { self: false, params: new Map(), locals: new Map() };
      decl.parameters.forEach((p, i) => {
        const s = this.p.symbol(p.name);
        if (s !== undefined) sc.params.set(s, (params[i] as ir.Param).name);
      });
      const t = this.p.checker.getTypeFromTypeNode(decl.type);
      const f: ir.Function = {
        name: decl.name?.text ?? "default",
        qualname,
        params,
        returns: this.types.of(t, decl.type),
        return_wheres: [],
        requires: [],
        ensures: [],
        body: this.lower.body(decl.body, sc, false),
        at: this.p.at(decl.name ?? decl),
      };
      this.functions.set(decl, f);
      this.fnList.push(f);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      this.p.refused(qualname, e);
    } finally {
      this.current = outer;
    }
    void at;
    return qualname;
  }

  /** `const f = contract({ requires, ensures }, function f(...) {...})`: read once, by its qualified name. */
  private contract(d: ts.VariableDeclaration, call: ts.CallExpression): string {
    const name = d.name.getText();
    const qualname = `${this.p.module(d.getSourceFile())}.${name}`;
    if (this.functions.has(d)) return qualname;
    this.functions.set(d, null);
    const outer = this.current;
    this.current = qualname;
    try {
      const [clauses, fn] = call.arguments;
      if (clauses === undefined || fn === undefined || !ts.isObjectLiteralExpression(clauses))
        refuse("bad-clause", call, "contract takes its clauses and a function: contract({ requires: [...] }, function f(...) {...})");
      if (!ts.isFunctionExpression(fn) && !ts.isArrowFunction(fn)) refuse("bad-clause", fn, "contract takes a function literal");
      if (fn.type === undefined) refuse("missing-type", fn, `${name} has no return type`);
      const params = fn.parameters.map((p) => this.param(p, undefined));
      const bound = params.map((p) => ({ name: p.name }));
      const list = (key: string, result: boolean): Pred[] => {
        const prop = clauses.properties.find((p) => p.name?.getText() === key);
        if (prop === undefined) return [];
        if (!ts.isPropertyAssignment(prop) || !ts.isArrayLiteralExpression(prop.initializer)) refuse("bad-clause", prop, `${key} is an array of predicates`);
        return prop.initializer.elements.map((e) => this.pred(e, undefined, result ? "ensures" : "requires", bound, result ? "first" : undefined, true));
      };
      const sc: Scope = { self: false, params: new Map(), locals: new Map() };
      fn.parameters.forEach((p, i) => {
        const s = this.p.symbol(p.name);
        if (s !== undefined) sc.params.set(s, (params[i] as ir.Param).name);
      });
      const t = this.p.checker.getTypeFromTypeNode(fn.type);
      const opaque = clauses.properties.find((p) => p.name?.getText() === "opaque");
      if (opaque !== undefined && !(ts.isPropertyAssignment(opaque) && [ts.SyntaxKind.TrueKeyword, ts.SyntaxKind.FalseKeyword].includes(opaque.initializer.kind)))
        refuse("bad-clause", opaque, "opaque is true or false");
      const isOpaque = this.lower.isOpaque(d);
      // an opaque function's body is not read
      const body = isOpaque ? null : ts.isBlock(fn.body) ? this.lower.body(fn.body, sc, false) : [{ k: "return" as const, value: this.lower.expr(fn.body, sc) }];
      const f: ir.Function = {
        name,
        qualname,
        params,
        returns: this.types.of(t, fn.type),
        return_wheres: this.wheres(t, fn.type, undefined),
        requires: list("requires", false),
        ensures: list("ensures", true),
        body,
        at: this.p.at(d.name),
      };
      if (isOpaque) f.opaque = true;
      this.functions.set(d, f);
      this.fnList.push(f);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      this.p.refused(qualname, e);
    } finally {
      this.current = outer;
    }
    return qualname;
  }

  // -------------------------------------------------------------------
  // Values and models
  // -------------------------------------------------------------------

  /** A value a model or default gives, of the type `type`. */
  private value(node: ts.Expression, type: Type | undefined, symmetric?: { yes: boolean }): Value {
    const e = this.lower.expr(node, { self: false, params: new Map(), locals: new Map() });
    const v = evaluate(e, node);
    if (type !== undefined && !holds(type, v)) refuse("bad-domain", node, `${node.getText()} is not a value of the type ${typeName(type)}`);
    if (symmetric !== undefined && ts.isCallExpression(node) && this.p.library(node.expression) === "symmetry") symmetric.yes = true;
    return v;
  }

  private model(d: ts.VariableDeclaration, call: ts.NewExpression): ir.Model {
    const name = d.name.getText();
    const unit = `model:${name}`;
    const m: ir.Model = {
      name,
      at: this.p.at(d.name),
      spec: null,
      contract: null,
      constants: [],
      domains: [],
      actions: [],
      invariants: [],
      properties: [],
      symmetry: [],
      state_constraint: null,
      action_constraint: null,
      check_deadlock: true,
      diagnostics: [],
    };
    const outer = this.current;
    this.current = unit;
    try {
      this.readModel(m, call);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      this.p.refused(unit, e);
    } finally {
      this.current = outer;
    }
    return m;
  }

  private readModel(m: ir.Model, call: ts.NewExpression): void {
    const unit = `model:${m.name}`;
    const [target, options] = call.arguments ?? [];
    if (target === undefined) refuse("bad-model", call, "a Model takes a specification or a contract");
    const decl = this.p.declaration(target);
    const opts = new Map<string, ts.Expression>();
    if (options !== undefined) {
      if (!ts.isObjectLiteralExpression(options)) refuse("bad-model", options, "a Model's options are an object literal");
      for (const prop of options.properties) {
        if (!ts.isPropertyAssignment(prop)) refuse("bad-model", prop, "a Model's option is name: value");
        opts.set(prop.name.getText(), prop.initializer);
      }
    }
    const names = (key: string): string[] | undefined => {
      const e = opts.get(key);
      if (e === undefined) return undefined;
      if (!ts.isArrayLiteralExpression(e) || !e.elements.every(ts.isStringLiteral)) refuse("bad-model", e, `${key} is an array of names`);
      const out = e.elements.map((x) => (x as ts.StringLiteral).text);
      if (new Set(out).size !== out.length) refuse("duplicate-clause", e, `${key} names one twice`);
      return out;
    };
    const checkDeadlock = opts.get("checkDeadlock");
    if (checkDeadlock !== undefined) {
      if (checkDeadlock.kind !== ts.SyntaxKind.TrueKeyword && checkDeadlock.kind !== ts.SyntaxKind.FalseKeyword) refuse("bad-model", checkDeadlock, "checkDeadlock is true or false");
      m.check_deadlock = checkDeadlock.kind === ts.SyntaxKind.TrueKeyword;
    }
    const domains = this.domainValues(opts.get("domains"));
    const used = new Set<string>();
    if (decl !== undefined && ts.isClassDeclaration(decl) && this.specDecorator(decl) !== undefined) {
      const info = this.classInfo(decl);
      m.spec = info.qualname;
      this.depend(info.qualname);
      const spec = this.spec(info);
      if (spec === null) return;
      const shape = this.shapeOf(info);
      const pick = (key: string, all: string[]): string[] => {
        const given = names(key);
        if (given === undefined) return all;
        for (const n of given) if (!all.includes(n)) refuse("unknown-name", opts.get(key) as ts.Node, `${spec.name} has no ${key.replace(/s$/, "")} ${n}`);
        return given;
      };
      m.actions = pick("actions", spec.actions.map((a) => a.name));
      m.invariants = pick("invariants", spec.clauses.filter((c) => c.kind === "invariant" || c.kind === "action_invariant").map((c) => c.name));
      m.properties = pick("properties", spec.clauses.filter((c) => c.kind === "property").map((c) => c.name));
      if (m.actions.length === 0) refuse("no-actions", call, `${spec.name} has no action to check`);
      // constants: given, or their defaults
      const given = this.constants(opts.get("constants"), spec);
      const symmetric: string[] = [];
      for (const c of spec.constants) {
        const g = given.get(c.name);
        if (g !== undefined) {
          m.constants.push([c.name, g.value]);
          if (g.symmetric) symmetric.push(c.name);
        } else if (c.default !== undefined) {
          m.constants.push([c.name, c.default]);
        } else {
          refuse("unbound-constant", call, `the constant ${c.name} has no value: give it in constants`);
        }
      }
      // domains, of the selected actions' parameters and the refined specifications'
      const quantified: [string, ir.Action, ts.ClassDeclaration][] = spec.actions.filter((a) => m.actions.includes(a.name)).map((a) => [spec.name, a, decl]);
      for (const r of spec.refinements) {
        const abs = this.specs.find((s) => s.qualname === r.target);
        const absDecl = [...this.classes.values()].find((c) => c.qualname === r.target)?.decl;
        if (abs !== undefined && absDecl !== undefined) for (const a of abs.actions) quantified.push([abs.name, a, absDecl]);
      }
      for (const [specName, a, cls] of quantified) {
        const method = this.methodNode(cls, a.name);
        a.params.forEach((p, i) => {
          const node = method?.parameters[i]?.type;
          const values = this.domain(p.type, node, domains, used, node ?? call);
          m.domains.push([`${specName}.${a.name}.${p.name}`, values]);
        });
      }
      const calls = this.byContract(opts.get("byContract")).map(({ f, fn }): ir.ContractCall => ({
        function: f.qualname,
        domains: [
          ...f.params.map((p, i): [string, Value[]] => [p.name, this.domain(p.type, fn.parameters[i]?.type, domains, used, fn.parameters[i] ?? call)]),
          ["return", this.domain(f.returns, fn.type, domains, used, fn.type ?? call)],
        ],
      }));
      // each opaque function the model's actions call, which it trusts
      for (const { f, fn } of this.opaqueCalls(spec.actions.filter((a) => m.actions.includes(a.name))))
        calls.push({ function: f.qualname, domains: [["return", this.domain(f.returns, fn.type, domains, used, fn.type ?? call)]] });
      if (calls.length > 0) m.by_contract = calls;
      const constraint = (key: "stateConstraint" | "actionConstraint", level: "state_constraint" | "action_constraint"): Pred | null => {
        const e = opts.get(key);
        return e === undefined ? null : this.pred(e, shape, level, [], undefined);
      };
      m.state_constraint = constraint("stateConstraint", "state_constraint");
      m.action_constraint = constraint("actionConstraint", "action_constraint");
      if (symmetric.length > 0) {
        if (m.properties.length > 0 || spec.refinements.length > 0) {
          this.p.add(unit, "symmetry-dropped", this.p.at(call), "a model that checks a property or a refinement does not use a symmetry");
        } else {
          m.symmetry = symmetric;
        }
      }
    } else if (decl !== undefined && ts.isVariableDeclaration(decl) && decl.initializer !== undefined && ts.isCallExpression(decl.initializer) && this.p.library(decl.initializer.expression) === "contract") {
      const qualname = `${this.p.module(decl.getSourceFile())}.${decl.name.getText()}`;
      m.contract = qualname;
      this.depend(qualname);
      const f = this.fnList.find((x) => x.qualname === qualname);
      if (f === undefined) return;
      if (f.opaque) refuse("bad-model", target, `${f.name} is opaque: its contract is trusted, so there is nothing to check`);
      const fnNode = decl.initializer.arguments[1];
      for (const key of opts.keys()) if (key !== "domains") refuse("bad-model", opts.get(key) as ts.Node, `a contract's model takes domains only, not ${key}`);
      f.params.forEach((p, i) => {
        const node = fnNode !== undefined && (ts.isFunctionExpression(fnNode) || ts.isArrowFunction(fnNode)) ? fnNode.parameters[i]?.type : undefined;
        m.domains.push([`${f.name}.${p.name}`, this.domain(p.type, node, domains, used, node ?? call)]);
      });
    } else {
      refuse("bad-model", target, `${target.getText()} is no specification or contract`);
    }
    for (const [key, { node }] of domains) {
      if (!used.has(key)) this.p.add(unit, "unused-domain", this.p.at(node), `no parameter of the model has the domain ${key}`);
    }
  }

  /** The opaque functions the actions' bodies apply, by qualified name, with the function each declares. */
  private opaqueCalls(actions: ir.Action[]): { f: ir.Function; fn: ts.FunctionExpression | ts.ArrowFunction }[] {
    const applied = new Set<string>();
    const visit = (x: unknown): void => {
      if (Array.isArray(x)) return x.forEach(visit);
      if (typeof x !== "object" || x === null) return;
      const o = x as Record<string, unknown>;
      if (o.k === "apply" && typeof o.function === "string") applied.add(o.function);
      Object.values(o).forEach(visit);
    };
    visit(actions.map((a) => a.body));
    const out: { f: ir.Function; fn: ts.FunctionExpression | ts.ArrowFunction }[] = [];
    for (const [decl, f] of this.functions) {
      const fn = ts.isVariableDeclaration(decl) ? this.lower.contractOf(decl) : undefined;
      if (f?.opaque && fn !== undefined && applied.has(f.qualname)) out.push({ f, fn });
    }
    return out.sort((a, b) => (a.f.qualname < b.f.qualname ? -1 : 1));
  }

  /** The contracts `byContract` names, each once, with the function each declares. */
  private byContract(node: ts.Expression | undefined): { f: ir.Function; fn: ts.FunctionExpression | ts.ArrowFunction }[] {
    if (node === undefined) return [];
    if (!ts.isArrayLiteralExpression(node)) refuse("bad-model", node, "byContract is an array of contracts");
    const out: { f: ir.Function; fn: ts.FunctionExpression | ts.ArrowFunction }[] = [];
    for (const e of node.elements) {
      const decl = this.p.declaration(e);
      const fn = decl !== undefined && ts.isVariableDeclaration(decl) ? this.lower.contractOf(decl) : undefined;
      if (decl === undefined || !ts.isVariableDeclaration(decl) || fn === undefined) refuse("bad-model", e, `byContract names contracts, not ${e.getText()}`);
      const qualname = this.fn(decl, e);
      const f = this.fnList.find((x) => x.qualname === qualname);
      if (f === undefined) continue; // refused, with its diagnostics
      if (f.opaque) refuse("bad-model", e, `${f.name} is opaque: its calls are by its contract already, which is trusted, not checked`);
      if (f.requires.length + f.ensures.length === 0) refuse("bad-model", e, `${f.name} has no requires or ensures, so it is no contract`);
      if (out.some((x) => x.f === f)) refuse("duplicate-clause", e, `byContract names ${f.name} twice`);
      out.push({ f, fn });
    }
    return out;
  }

  /** The parameters of an action, as a method or a field of function type declares them. */
  private methodNode(cls: ts.ClassDeclaration, name: string): { parameters: readonly ts.ParameterDeclaration[] } | undefined {
    for (const c of this.lineage(cls).reverse()) {
      for (const x of c.members) {
        if (x.name?.getText() !== name) continue;
        if (ts.isMethodDeclaration(x)) return x;
        if (ts.isPropertyDeclaration(x) && x.type !== undefined && ts.isFunctionTypeNode(x.type)) return x.type;
      }
    }
    return undefined;
  }

  private constants(node: ts.Expression | undefined, spec: ir.Spec): Map<string, { value: Value; symmetric: boolean }> {
    const out = new Map<string, { value: Value; symmetric: boolean }>();
    if (node === undefined) return out;
    if (!ts.isObjectLiteralExpression(node)) refuse("bad-model", node, "constants is an object literal");
    for (const prop of node.properties) {
      if (!ts.isPropertyAssignment(prop)) refuse("bad-model", prop, "a constant is name: value");
      const name = prop.name.getText();
      const c = spec.constants.find((x) => x.name === name);
      if (c === undefined) refuse("unknown-name", prop, `${spec.name} declares no constant ${name}`);
      const sym = { yes: false };
      out.set(name, { value: this.value(prop.initializer, c.type, sym), symmetric: sym.yes });
    }
    return out;
  }

  private domainValues(node: ts.Expression | undefined): Map<string, { values: Value[]; node: ts.Node }> {
    const out = new Map<string, { values: Value[]; node: ts.Node }>();
    if (node === undefined) return out;
    if (!ts.isObjectLiteralExpression(node)) refuse("bad-model", node, "domains is an object literal, keyed by type names");
    for (const prop of node.properties) {
      if (!ts.isPropertyAssignment(prop)) refuse("bad-model", prop, "a domain is TypeName: values");
      const key = prop.name.getText().replace(/^["']|["']$/g, "");
      const v = this.value(prop.initializer, undefined);
      if (typeof v !== "object" || v === null || !("seq" in v || "set" in v || "tuple" in v))
        refuse("bad-domain", prop.initializer, "a domain is an array or a set of values");
      const values = "seq" in v ? v.seq : "set" in v ? v.set : v.tuple;
      if (values.length === 0) refuse("vacuous", prop.initializer, `the domain of ${key} is empty`);
      out.set(key, { values, node: prop });
    }
    return out;
  }

  /** The values a parameter of the type takes (checker.md §6). */
  private domain(type: Type, node: ts.TypeNode | undefined, domains: Map<string, { values: Value[]; node: ts.Node }>, used: Set<string>, at: ts.Node): Value[] {
    const written = node?.getText();
    const entry = (key: string | undefined): Value[] | undefined => {
      if (key === undefined) return undefined;
      const d = domains.get(key);
      if (d === undefined) return undefined;
      used.add(key);
      for (const v of d.values) if (!holds(type, v)) refuse("bad-domain", d.node, `the domain of ${key} holds a value not of the type ${typeName(type)}`);
      return d.values;
    };
    const asWritten = entry(written);
    if (asWritten !== undefined) return asWritten;
    if (node !== undefined && ts.isUnionTypeNode(node)) {
      const out: Value[] = [];
      for (const part of node.types) {
        const t = this.types.of(this.p.checker.getTypeFromTypeNode(part), part);
        out.push(...this.domain(t, part, domains, used, at));
      }
      return out;
    }
    switch (type.t) {
      case "bool":
        return [false, true];
      case "none":
        return [null];
      case "literal":
        return type.of;
      case "union": {
        const out: Value[] = [];
        for (const part of type.of) out.push(...this.domain(part, undefined, domains, used, at));
        return out;
      }
    }
    const under = entry(typeName(type));
    if (under !== undefined) return under;
    refuse("missing-domain", at, `no domain for ${written ?? typeName(type)}: give one in domains`);
  }
}

/** A type as `domains` names it. */
function typeName(t: Type): string {
  switch (t.t) {
    case "int":
      return t.name ?? "number";
    case "bool":
      return "boolean";
    case "str":
      return "string";
    case "none":
      return "undefined";
    case "sort":
    case "var":
    case "variants":
      return t.name;
    default:
      return t.name ?? t.t;
  }
}

/** Whether a value is of a type, element by element. */
function holds(t: Type, v: Value): boolean {
  switch (t.t) {
    case "int":
      return typeof v === "number" || typeof v === "bigint";
    case "bool":
      return typeof v === "boolean";
    case "str":
      return typeof v === "string";
    case "none":
      return v === null;
    case "literal":
      return t.of.some((x) => x === v);
    case "union":
      return t.of.some((x) => holds(x, v));
    case "sort":
      return typeof v === "object" && v !== null && "model" in v && v.model[0] === t.name;
    case "seq":
      return typeof v === "object" && v !== null && "seq" in v && v.seq.every((x) => holds(t.of, x));
    case "tuple":
      return typeof v === "object" && v !== null && "tuple" in v && v.tuple.length === t.of.length && v.tuple.every((x, i) => holds(t.of[i] as Type, x));
    case "set":
      return typeof v === "object" && v !== null && "set" in v && v.set.every((x) => holds(t.of, x));
    case "map":
      return typeof v === "object" && v !== null && "map" in v && v.map.every(([k, x]) => holds(t.key, k) && holds(t.value, x));
    case "var":
      return true;
    case "variants":
      return typeof v === "object" && v !== null && "variant" in v;
  }
}

/** A constant expression's value. */
function evaluate(e: Expr, at: ts.Node): Value {
  const go = (e: Expr): Value => evaluate(e, at);
  const items = (es: Expr[]): Value[] => es.map(go);
  switch (e.k) {
    case "lit":
      return e.v;
    case "seq":
      return { seq: items(e.items) };
    case "tuple":
      return { tuple: items(e.items) };
    case "set":
      return { set: dedupe(items(e.items)) };
    case "map": {
      const out: [Value, Value][] = [];
      for (const [k, v] of e.entries) {
        const key = go(k);
        const i = out.findIndex(([x]) => same(x, key));
        if (i >= 0) out.splice(i, 1);
        out.push([key, go(v)]);
      }
      return { map: out };
    }
    case "op": {
      const args = e.args.map(go);
      if (e.op === "int.neg" && typeof args[0] === "number") return -args[0];
      if (e.op === "int.neg" && typeof args[0] === "bigint") return -args[0];
      if (e.op === "seq.range" && typeof args[0] === "number" && typeof args[1] === "number") {
        const out: Value[] = [];
        if (args[1] - args[0] > 1_000_000) refuse("unsupported", at, "a range of more than a million values is not supported");
        for (let i = args[0]; i < args[1]; i++) out.push(i);
        return { seq: out };
      }
      if (e.op === "seq.concat") {
        const [a, b] = args as [{ seq: Value[] }, { seq: Value[] }];
        return { seq: [...a.seq, ...b.seq] };
      }
      if (e.op === "seq.elems") {
        const [a] = args as [{ seq: Value[] }];
        return { set: dedupe(a.seq) };
      }
      break;
    }
  }
  refuse("bad-domain", at, `${at.getText()} is not a value a model can give: write it as a literal`);
}

function same(a: Value, b: Value): boolean {
  return JSON.stringify(a, (_, v: unknown) => (typeof v === "bigint" ? v.toString() : v)) === JSON.stringify(b, (_, v: unknown) => (typeof v === "bigint" ? v.toString() : v));
}

function dedupe(xs: Value[]): Value[] {
  const out: Value[] = [];
  for (const x of xs) if (!out.some((y) => same(x, y))) out.push(x);
  return out;
}

/** Whether `var name` occurs in an expression. */
function mentions(e: unknown, name: string): boolean {
  if (Array.isArray(e)) return e.some((x) => mentions(x, name));
  if (typeof e !== "object" || e === null) return false;
  const o = e as Record<string, unknown>;
  if (o.k === "var" && o.name === name) return true;
  return Object.values(o).some((x) => mentions(x, name));
}

/** The highest level of an expression, and what has it. */
function levelOf(e: unknown): [number, string] {
  let best: [number, string] = [0, ""];
  const visit = (x: unknown): void => {
    if (Array.isArray(x)) return x.forEach(visit);
    if (typeof x !== "object" || x === null) return;
    const o = x as Record<string, unknown>;
    const here: [number, string] | undefined =
      o.k === "var" && o.primed
        ? [2, `prime(s.${String(o.name)})`]
        : o.k === "var" || (o.k === "apply" && o.operator !== undefined) || o.k === "param"
          ? [1, o.k === "var" ? `s.${String(o.name)}` : o.k === "param" ? "a parameter" : `s.${String(o.operator)}`]
          : o.k === "prime" || o.k === "unchanged" || o.k === "result"
            ? [2, o.k]
            : o.k === "always" || o.k === "eventually" || o.k === "leads_to" || o.k === "fair"
              ? [3, o.k === "fair" ? (o.strong ? "strongFairness" : "weakFairness") : o.k === "leads_to" ? "leadsTo" : String(o.k)]
              : undefined;
    if (here !== undefined && here[0] > best[0]) best = here;
    Object.values(o).forEach(visit);
  };
  visit(e);
  return best;
}

function containsFair(e: unknown): boolean {
  if (Array.isArray(e)) return e.some(containsFair);
  if (typeof e !== "object" || e === null) return false;
  const o = e as Record<string, unknown>;
  return o.k === "fair" || Object.values(o).some(containsFair);
}

function clauseName(c: string): string {
  return c === "state_constraint" ? "a state constraint" : c === "action_constraint" ? "an action constraint" : c === "action_invariant" ? "an action invariant" : `a ${c}`;
}

/** The variables an action may change (checker.md §3). */
function frameOf(modifies: string[] | undefined, body: Stmt[] | null, pred: Pred | null, shape: Shape): string[] {
  if (modifies !== undefined) return modifies;
  const primed = new Set<string>();
  const visit = (x: unknown): void => {
    if (Array.isArray(x)) return x.forEach(visit);
    if (typeof x !== "object" || x === null) return;
    const o = x as Record<string, unknown>;
    if (o.k === "var" && o.primed) primed.add(String(o.name));
    if (o.k === "prime") collectVars(o.arg, primed);
    Object.values(o).forEach(visit);
  };
  if (pred !== null) visit(pred.expr);
  if (body === null) return [...shape.variables.keys()].filter((v) => primed.has(v));
  const written = new Set<string>();
  const walk = (x: unknown): void => {
    if (Array.isArray(x)) return x.forEach(walk);
    if (typeof x !== "object" || x === null) return;
    const o = x as Record<string, unknown>;
    if (o.k === "assign" && typeof o.var === "string") written.add(o.var);
    Object.values(o).forEach(walk);
  };
  walk(body);
  return [...shape.variables.keys()].filter((v) => written.has(v) || (shape.variables.get(v)?.ghost === true && primed.has(v)));
}

function collectVars(e: unknown, out: Set<string>): void {
  if (Array.isArray(e)) return e.forEach((x) => collectVars(x, out));
  if (typeof e !== "object" || e === null) return;
  const o = e as Record<string, unknown>;
  if (o.k === "var") out.add(String(o.name));
  Object.values(o).forEach((x) => collectVars(x, out));
}

/** What a top-level statement runs that may change a declaration; undefined if it only imports, defines, binds a name or is a directive. */
function runs(s: ts.Statement): string | undefined {
  if (ts.isExpressionStatement(s)) {
    const e = s.expression;
    if (ts.isStringLiteral(e)) return undefined;
    if (!ts.isBinaryExpression(e) || !isAssignment(e.operatorToken.kind)) return "a statement that calls";
    return ts.isIdentifier(e.left) ? undefined : "an assignment to what is not a name";
  }
  if (ts.isVariableStatement(s)) return s.declarationList.declarations.every((d) => ts.isIdentifier(d.name)) ? undefined : "an assignment to what is not a name";
  const declares =
    ts.isImportDeclaration(s) ||
    ts.isImportEqualsDeclaration(s) ||
    ts.isExportDeclaration(s) ||
    (ts.isExportAssignment(s) && ts.isIdentifier(s.expression)) ||
    (ts.isModuleDeclaration(s) && hasModifier(s, ts.SyntaxKind.DeclareKeyword)) ||
    ts.isFunctionDeclaration(s) ||
    ts.isClassDeclaration(s) ||
    ts.isInterfaceDeclaration(s) ||
    ts.isTypeAliasDeclaration(s) ||
    ts.isEnumDeclaration(s) ||
    ts.isEmptyStatement(s);
  return declares ? undefined : "a statement that is not a definition";
}

function isAssignment(kind: ts.SyntaxKind): boolean {
  return kind >= ts.SyntaxKind.FirstAssignment && kind <= ts.SyntaxKind.LastAssignment;
}

function hasModifier(node: ts.Node, kind: ts.SyntaxKind): boolean {
  return ts.canHaveModifiers(node) && (ts.getModifiers(node)?.some((m) => m.kind === kind) ?? false);
}

/** Whether a method's body writes the state: `this.x = ...`, `this.x.push(...)`. */
function writesState(body: ts.Block): boolean {
  let found = false;
  const isThisField = (e: ts.Expression): boolean =>
    ts.isPropertyAccessExpression(e) && e.expression.kind === ts.SyntaxKind.ThisKeyword;
  const visit = (n: ts.Node): void => {
    if (found) return;
    if (ts.isBinaryExpression(n) && n.operatorToken.kind >= ts.SyntaxKind.FirstAssignment && n.operatorToken.kind <= ts.SyntaxKind.LastAssignment && isThisField(n.left)) found = true;
    if ((ts.isPrefixUnaryExpression(n) || ts.isPostfixUnaryExpression(n)) && isThisField(n.operand)) found = true;
    if (ts.isCallExpression(n) && ts.isPropertyAccessExpression(n.expression) && isThisField(n.expression.expression) && ["push", "pop", "shift", "unshift", "add", "delete", "set", "clear", "sort", "reverse", "splice"].includes(n.expression.name.text))
      found = true;
    ts.forEachChild(n, visit);
  };
  visit(body);
  return found;
}

/** A class's members, and the fields its constructor's parameters declare: `constructor(readonly n: Constant<number>)`. */
function elements(c: ts.ClassDeclaration): (ts.ClassElement | ts.ParameterDeclaration)[] {
  const out: (ts.ClassElement | ts.ParameterDeclaration)[] = [];
  for (const m of c.members) {
    if (ts.isConstructorDeclaration(m)) out.push(...m.parameters.filter((p) => ts.isParameterPropertyDeclaration(p, m)));
    else out.push(m);
  }
  return out;
}
