/** TypeScript types as the IR's, and the values a model gives. */

import ts from "typescript";

import type { Type, Value } from "./ir.js";
import { type Program, refuse } from "./program.js";

/** A `Where<T, typeof p>`: the predicate's declaration. */
export interface WhereRef {
  decl: ts.Declaration;
  at: ts.Node;
}

const INT: Type = { t: "int", name: "number" };

export class Types {
  constructor(private readonly p: Program) {}

  private get checker(): ts.TypeChecker {
    return this.p.checker;
  }

  /** The library brand a type carries: `ModelValue`'s sort or `Where`'s predicate. */
  private brand(t: ts.Type, name: "sort" | "where"): ts.Type | undefined {
    for (const prop of this.checker.getPropertiesOfType(t)) {
      const decl = prop.declarations?.[0];
      if (decl === undefined || !ts.isPropertySignature(decl) || !ts.isComputedPropertyName(decl.name)) continue;
      if (this.p.library(decl.name.expression) === name) return this.checker.getTypeOfSymbol(prop);
    }
    return undefined;
  }

  /** The `Where` predicates of a type, outermost first, and the type under them. */
  wheres(t: ts.Type, at: ts.Node): { base: ts.Type; wheres: WhereRef[] } {
    if (!t.isIntersection()) return { base: t, wheres: [] };
    const p = this.brand(t, "where");
    if (p === undefined) return { base: t, wheres: [] };
    const rest = t.types.filter((m) => this.brand(m, "where") === undefined);
    const fn = this.checker.getNonNullableType(p);
    const decl = fn.getSymbol()?.declarations?.[0];
    if (decl === undefined) refuse("bad-clause", at, "a Where's predicate is a function: Where<T, typeof f>");
    if (rest.length !== 1) refuse("unsupported", at, "a Where of an intersection is not supported");
    const inner = this.wheres(rest[0] as ts.Type, at);
    return { base: inner.base, wheres: [{ decl, at }, ...inner.wheres] };
  }

  /** The sort of a model value's type, if it is one. */
  sort(t: ts.Type): string | undefined {
    if (!t.isIntersection()) return undefined;
    const s = this.brand(t, "sort");
    return s !== undefined && s.isStringLiteral() ? s.value : undefined;
  }

  isNone(t: ts.Type): boolean {
    return (t.flags & (ts.TypeFlags.Undefined | ts.TypeFlags.Void)) !== 0;
  }

  /** Whether `===` compares values of the type by value: not an array, set or map. */
  byValue(t: ts.Type): boolean {
    t = this.bare(t);
    if (t.isUnion()) return t.types.every((m) => this.byValue(m));
    if (this.sort(t) !== undefined) return true;
    const f = t.flags;
    return (
      (f &
        (ts.TypeFlags.NumberLike |
          ts.TypeFlags.BigIntLike |
          ts.TypeFlags.StringLike |
          ts.TypeFlags.BooleanLike |
          ts.TypeFlags.Undefined |
          ts.TypeFlags.Void |
          ts.TypeFlags.EnumLike)) !==
      0
    );
  }

  /** The type under its `Where`s, refusing nothing. */
  private bare(t: ts.Type): ts.Type {
    while (t.isIntersection() && this.brand(t, "where") !== undefined) {
      const rest = t.types.filter((m) => this.brand(m, "where") === undefined);
      if (rest.length !== 1) break;
      t = rest[0] as ts.Type;
    }
    return t;
  }

  /** What a value of the type is, for the operators that differ by it. */
  kind(t: ts.Type): "int" | "bigint" | "bool" | "str" | "none" | "seq" | "tuple" | "set" | "map" | "sort" | "other" {
    t = this.bare(t);
    if (this.sort(t) !== undefined) return "sort";
    const f = t.flags;
    if (f & ts.TypeFlags.BigIntLike) return "bigint";
    if (f & ts.TypeFlags.NumberLike) return "int";
    if (f & ts.TypeFlags.BooleanLike) return "bool";
    if (f & ts.TypeFlags.StringLike) return "str";
    if (this.isNone(t)) return "none";
    if (t.isUnion()) {
      const kinds = new Set(t.types.map((m) => this.kind(m)));
      return kinds.size === 1 ? ([...kinds][0] as ReturnType<Types["kind"]>) : "other";
    }
    if (this.checker.isTupleType(t)) return "tuple";
    if (this.checker.isArrayType(t)) return "seq";
    const name = t.getSymbol()?.name;
    if (name === "Set" || name === "ReadonlySet") return "set";
    if (name === "Map" || name === "ReadonlyMap") return "map";
    return "other";
  }

  /** The element type of an array or set, the key and value of a map, the fields of a tuple. */
  args(t: ts.Type): ts.Type[] {
    t = this.bare(t);
    if (t.isUnion()) {
      const m = t.types.find((x) => !this.isNone(x));
      return m === undefined ? [] : this.args(m);
    }
    return this.checker.getTypeArguments(t as ts.TypeReference) as ts.Type[];
  }

  /** The IR type of a TypeScript type; one no checker can give values is refused at `at`. */
  of(t: ts.Type, at: ts.Node): Type {
    t = this.wheres(t, at).base;
    const sort = this.sort(t);
    if (sort !== undefined) return { t: "sort", name: sort };
    const f = t.flags;
    if (f & ts.TypeFlags.Null) refuse("unsupported", at, "null is not supported; use undefined");
    if (t.isUnion() && !(f & ts.TypeFlags.Boolean) && !(f & ts.TypeFlags.EnumLike && !t.types.some((m) => this.isNone(m)))) {
      const members = t.types;
      const none = members.filter((m) => this.isNone(m));
      let rest = members.filter((m) => !this.isNone(m));
      const out: Type[] = [];
      // true | false, as TypeScript reads boolean
      const bools = rest.filter((m) => m.flags & ts.TypeFlags.BooleanLiteral);
      if (bools.length === 2) {
        out.push({ t: "bool" });
        rest = rest.filter((m) => !(m.flags & ts.TypeFlags.BooleanLiteral));
      }
      const literals = rest.filter((m) => m.isLiteral());
      if (literals.length > 0 && literals.length === rest.length) {
        out.push({ t: "literal", of: literals.map((m) => literalValue(m)) });
      } else {
        out.push(...rest.map((m) => this.of(m, at)));
      }
      if (none.length > 0) out.push({ t: "none" });
      return out.length === 1 ? (out[0] as Type) : { t: "union", of: out };
    }
    if (f & ts.TypeFlags.EnumLike && t.isUnion()) return { t: "literal", of: t.types.map((m) => literalValue(m)), name: t.symbol?.name };
    if (t.isLiteral() && f & (ts.TypeFlags.StringLiteral | ts.TypeFlags.NumberLiteral | ts.TypeFlags.BigIntLiteral))
      return { t: "literal", of: [literalValue(t)] };
    if (f & ts.TypeFlags.BooleanLike) return { t: "bool" };
    if (f & ts.TypeFlags.BigIntLike) return { t: "int", name: "bigint" };
    if (f & ts.TypeFlags.NumberLike) return INT;
    if (f & ts.TypeFlags.StringLike) return { t: "str" };
    if (this.isNone(t)) return { t: "none" };
    if (f & ts.TypeFlags.TypeParameter) return { t: "var", name: t.symbol.name };
    if (this.checker.isTupleType(t)) {
      const target = (t as ts.TypeReference).target as ts.TupleType;
      if (target.elementFlags.some((e) => !(e & ts.ElementFlags.Required)))
        refuse("unsupported", at, "a tuple with optional or rest elements is not supported");
      return { t: "tuple", of: this.args(t).map((m) => this.of(m, at)) };
    }
    if (this.checker.isArrayType(t)) {
      const [elem] = this.args(t);
      if (elem === undefined) refuse("missing-type", at, "an array says nothing of what it holds");
      return { t: "seq", of: this.of(elem, at), name: "Array" };
    }
    const name = t.getSymbol()?.name;
    if (name === "Set" || name === "ReadonlySet") {
      const [elem] = this.args(t);
      if (elem === undefined) refuse("missing-type", at, "a Set says nothing of what it holds");
      if (!this.byValue(elem)) refuse("unsupported", at, "a Set compares arrays, sets and maps by reference: it may hold primitives and model values only");
      return { t: "set", of: this.of(elem, at), name };
    }
    if (name === "Map" || name === "ReadonlyMap") {
      const [key, value] = this.args(t);
      if (key === undefined || value === undefined) refuse("missing-type", at, "a Map says nothing of what it holds");
      if (!this.byValue(key)) refuse("unsupported", at, "a Map compares keys that are arrays, sets or maps by reference: its keys may be primitives and model values only");
      return { t: "map", key: this.of(key, at), value: this.of(value, at), name };
    }
    refuse("unsupported", at, `${this.checker.typeToString(t)} has no values a checker can give it`);
  }
}

function literalValue(t: ts.Type): Value {
  if (t.isStringLiteral() || t.isNumberLiteral()) return t.value;
  if (t.flags & ts.TypeFlags.BigIntLiteral) {
    const v = (t as ts.BigIntLiteralType).value;
    return BigInt(`${v.negative ? "-" : ""}${v.base10Value}`);
  }
  if (t.flags & ts.TypeFlags.BooleanLiteral) return (t as unknown as { intrinsicName: string }).intrinsicName === "true";
  return null;
}
