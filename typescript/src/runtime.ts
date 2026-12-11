/**
 * What the declarations leave for a replay (replay.ts) to run: the clauses
 * and guards, kept in a class's decorator metadata, and the errors a run
 * tells apart. A runtime with no `Symbol.metadata` keeps no metadata, and the
 * decorators record nothing; a replay defines it before it loads a file.
 */

/** `@spec`'s clauses, by name, in a class's metadata. */
export const CLAUSES = Symbol.for("temporal-typing.clauses");
/** Each action's `@requires` predicates, by the action's name, in a class's metadata. */
export const REQUIRES = Symbol.for("temporal-typing.requires");

/** What `assert` throws where its condition does not hold. */
export class AssertionError extends Error {
  override name = "AssertionError";
}

/** What a primitive (`prime`, `always`, ...) throws: only a checker gives it a meaning. */
export class PrimitiveError extends Error {
  override name = "PrimitiveError";
}

