/**
 * Temporal Typing for TypeScript: behavioural specifications written as
 * decorators and types, with the semantics of TLA⁺ (docs/semantics.md).
 *
 * Declarations are passive. Decorating a class, constructing a clause or a
 * `Model`, and calling a specified method never run a predicate. The
 * expression primitives (`prime`, `always`, ...) throw if they are called.
 * Where the runtime keeps decorator metadata, `@spec` and `@requires` keep
 * their predicates in it, for a replay to run (runtime.ts).
 */

import { AssertionError, CLAUSES, PrimitiveError, REQUIRES } from "./runtime.js";

// ---------------------------------------------------------------------------
// Roles: what a field or method is. Each is its type, so a specified class
// type-checks and runs as it did.
// ---------------------------------------------------------------------------

/** A constant: `CONSTANT c`. */
export type Constant<T> = T;
/** A state variable: `VARIABLE v`. */
export type State<T> = T;
/** A variable the specification keeps and the implementation need not. */
export type Ghost<T> = T;
/** The return type of a method or getter a predicate may use: an operator. */
export type Pure<T> = T;
/** `T`, narrowed to the values `P` holds of: `type Positive = Where<number, typeof positive>`. */
export type Where<T, P extends (x: T) => boolean> = T & { readonly [where]?: P };
declare const where: unique symbol;

/** A model value of the sort `S`: an atom equal only to itself. */
export type ModelValue<S extends string> = string & { readonly [sort]: S };
declare const sort: unique symbol;

// ---------------------------------------------------------------------------
// Clauses
// ---------------------------------------------------------------------------

export type ClauseKind = "assume" | "init" | "invariant" | "actionInvariant" | "property" | "fairness" | "cover";

/** A named clause of `@spec`, over the state `S`. */
export interface Clause<S> {
  readonly kind: ClauseKind;
  readonly pred: (s: S) => boolean;
}

const clause =
  (kind: ClauseKind) =>
  <S>(pred: (s: S) => boolean): Clause<S> => ({ kind, pred });

/** `ASSUME p`, of the constants. */
export const assume = clause("assume");
/** `p` holds in the initial state. */
export const init = clause("init");
/** `[]p`. */
export const invariant = clause("invariant");
/** `[][p]_vars`: every step satisfies `p`, over `s.x` and `prime(s.x)`. */
export const actionInvariant = clause("actionInvariant");
/** The temporal formula `p` holds of every behaviour. */
export const property = clause("property");
/** `p`, of `weakFairness` and `strongFairness`, is assumed. */
export const fairness = clause("fairness");
/** Some state the model reaches satisfies `p`: a model where none does fails. */
export const cover = clause("cover");

type ClassDecorator<S> = (value: abstract new (...args: never[]) => S, context: ClassDecoratorContext) => void;
/**
 * A decorator of an action: a method, or a field of function type for an
 * action that has no body, whose predicate is its transition.
 */
type MethodDecorator<S, A extends unknown[]> = (
  value: ((this: S, ...args: A) => unknown) | undefined,
  context: ClassMethodDecoratorContext<S> | ClassFieldDecoratorContext<S, (...args: A) => unknown>,
) => void;

/** Declare a class a specification, with its clauses by name. */
export function spec<S>(clauses: { readonly [name: string]: Clause<S> } = {}): ClassDecorator<S> {
  return (_, context) => {
    const metadata = context.metadata as DecoratorMetadataObject | undefined;
    if (metadata !== undefined) metadata[CLAUSES] = clauses;
  };
}

/**
 * Declare a method an action. With a body, the body is the transition and
 * must conform to `pred`; with no predicate, the body alone is. On a field
 * of function type, `@action(p) tick!: () => void`, the action has no body
 * and `pred` is its transition.
 */
export function action<S, A extends unknown[]>(pred?: (s: S, ...args: A) => boolean): MethodDecorator<S, A> {
  void pred;
  return () => {};
}

/** The action's guard: it is enabled only where `pred` holds. */
export function requires<S, A extends unknown[]>(pred: (s: S, ...args: A) => boolean): MethodDecorator<S, A> {
  return (_, context) => {
    const metadata = context.metadata as DecoratorMetadataObject | undefined;
    if (metadata === undefined) return;
    if (!Object.hasOwn(metadata, REQUIRES)) metadata[REQUIRES] = {};
    const own = metadata[REQUIRES] as Record<string, unknown[]>;
    (own[String(context.name)] ??= []).push(pred);
  };
}

/** Every step of the action satisfies `pred`, of the state, its result and its arguments. */
export function ensures<S, R, A extends unknown[]>(pred: (s: S, result: R, ...args: A) => boolean): MethodDecorator<S, A> {
  void pred;
  return () => {};
}

/** The action changes no variable but these. */
export function modifies<S>(...names: (keyof S & string)[]): MethodDecorator<S, never[]> {
  void names;
  return () => {};
}

/**
 * Declare a method a refinement mapping: the object it returns gives each of
 * the target's variables and constants as an expression of this state.
 */
export function refines<A>(target: abstract new (...args: never[]) => A): <S>(
  value: (this: S) => { readonly [K in keyof A]?: A[K] },
  context: ClassMethodDecoratorContext<S>,
) => void {
  void target;
  return () => {};
}

/**
 * A function, with its contract: checked on its own for every argument a model gives.
 * With `opaque: true`, a checker does not read its body and trusts the contract,
 * which stands for each call from an action's body.
 */
export function contract<A extends unknown[], R>(
  clauses: {
    readonly requires?: readonly ((...args: A) => boolean)[];
    readonly ensures?: readonly ((result: R, ...args: A) => boolean)[];
    readonly opaque?: boolean;
  },
  fn: (...args: A) => R,
): (...args: A) => R {
  void clauses;
  return fn;
}

// ---------------------------------------------------------------------------
// Expression primitives: meaningful only to a checker.
// ---------------------------------------------------------------------------

function primitive(name: string): never {
  throw new PrimitiveError(`${name} is a Temporal Typing primitive: only a checker gives it a meaning`);
}

/** `e'`: the value of `e` after the step. */
export function prime<T>(e: T): T {
  void e;
  return primitive("prime");
}
/** `UNCHANGED <<e, ...>>`. */
export function unchanged(...e: unknown[]): boolean {
  void e;
  return primitive("unchanged");
}
/** `ENABLED a(args)`: write `enabled(s.withdraw(1))`. */
export function enabled(step: unknown): boolean {
  void step;
  return primitive("enabled");
}
/** `p => q`. */
export function implies(p: boolean, q: boolean): boolean {
  return !p || q;
}
/** `[]p`. */
export function always(p: boolean): boolean {
  void p;
  return primitive("always");
}
/** `<>p`. */
export function eventually(p: boolean): boolean {
  void p;
  return primitive("eventually");
}
/** `p ~> q`. */
export function leadsTo(p: boolean, q: boolean): boolean {
  void [p, q];
  return primitive("leadsTo");
}
/** `WF_vars(a(args))`: write `weakFairness(s.tick())`. */
export function weakFairness(step: unknown): boolean {
  void step;
  return primitive("weakFairness");
}
/** `SF_vars(a(args))`. */
export function strongFairness(step: unknown): boolean {
  void step;
  return primitive("strongFairness");
}

// ---------------------------------------------------------------------------
// Helpers with the same meaning when run and when checked.
// ---------------------------------------------------------------------------

/** The integers `lo, lo + 1, ..., hi - 1`. */
export function range(lo: number, hi: number): number[] {
  const out: number[] = [];
  for (let i = lo; i < hi; i++) out.push(i);
  return out;
}

/** Whether `p` holds of every element: `\A x \in xs : p(x)`. */
export function forall<T>(xs: Iterable<T>, p: (x: T) => boolean): boolean {
  for (const x of xs) if (!p(x)) return false;
  return true;
}

/** Whether `p` holds of some element: `\E x \in xs : p(x)`. */
export function exists<T>(xs: Iterable<T>, p: (x: T) => boolean): boolean {
  for (const x of xs) if (p(x)) return true;
  return false;
}

/** `CHOOSE x \in xs : p(x)`: an element `p` holds of, the same each time. */
export function choose<T>(xs: Iterable<T>, p: (x: T) => boolean = () => true): T {
  const found = [...xs].filter(p).sort((a, b) => (String(a) < String(b) ? -1 : String(a) > String(b) ? 1 : 0));
  if (found.length === 0) throw new Error("choose: no element holds");
  return found[0] as T;
}

/** Equality of values, element by element, as a checker compares them; `===` compares arrays by reference. */
export function equal(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => equal(x, b[i]));
  if (a instanceof Set && b instanceof Set) return a.size === b.size && [...a].every((x) => [...b].some((y) => equal(x, y)));
  if (a instanceof Map && b instanceof Map)
    return a.size === b.size && [...a].every(([k, v]) => [...b].some(([j, w]) => equal(k, j) && equal(v, w)));
  return false;
}

/** An obligation of the body: a FAIL of kind `assertion` where it does not hold. */
export function assert(condition: boolean, message?: string): asserts condition {
  if (!condition) throw new AssertionError(message ?? "assertion failed");
}

/** The model value `name` of its sort. */
export function modelValue<V extends ModelValue<string>>(name: string): V {
  return name as V;
}

/** A set of model values the check may permute: TLC's `SYMMETRY`. */
export function symmetry<V extends ModelValue<string>>(...values: V[]): ReadonlySet<V> {
  return new Set(values);
}

// ---------------------------------------------------------------------------
// Models
// ---------------------------------------------------------------------------

export interface ModelOptions<S> {
  /** A value for each constant, by name; a constant's default is used where none is given. */
  readonly constants?: { readonly [name: string]: unknown };
  /** The values of each type the check quantifies over, by the type's name as written. */
  readonly domains?: { readonly [type: string]: Iterable<unknown> };
  /** The actions in `Next`, by name; all when absent. */
  readonly actions?: readonly string[];
  /** The invariants and action invariants checked, by name; all when absent. */
  readonly invariants?: readonly string[];
  /** The properties checked, by name; all when absent. */
  readonly properties?: readonly string[];
  /** The search does not go past a state where it is false. */
  readonly stateConstraint?: (s: S) => boolean;
  /** The search does not take a step where it is false. */
  readonly actionConstraint?: (s: S) => boolean;
  /** Whether a reachable state with no next state is a failure; true when absent. */
  readonly checkDeadlock?: boolean;
  /** Contracts whose calls in the action bodies the check takes by their contract, which it checks first. */
  readonly byContract?: readonly ((...args: never[]) => unknown)[];
}

/** A finite model of a specification or contract: what a checker checks. */
export class Model<S = unknown> {
  constructor(
    readonly spec: (abstract new (...args: never[]) => S) | ((...args: never[]) => unknown),
    readonly options: ModelOptions<S> = {},
  ) {}
}
