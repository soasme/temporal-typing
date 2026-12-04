import {
  action,
  assume,
  type Constant,
  enabled,
  equal,
  exists,
  implies,
  init,
  invariant,
  Model,
  type ModelValue,
  modelValue,
  prime,
  requires,
  spec,
  type State,
} from "temporal-typing";

/** A process identity. */
type Proc = ModelValue<"Proc">;

@spec({
  nonEmpty: assume((s: MutexSafety) => s.procs.size > 0),
  init: init((s: MutexSafety) => s.holder === undefined && equal(s.waiting, new Set())),
  typeOk: invariant(
    (s: MutexSafety) =>
      (s.holder === undefined || s.procs.has(s.holder)) &&
      s.waiting.isSubsetOf(s.procs) &&
      implies(s.holder !== undefined, !s.waiting.has(s.holder!)),
  ),
  neverStuck: invariant((s: MutexSafety) => exists(s.procs, (p) => enabled(s.request(p)) || enabled(s.acquire(p)) || enabled(s.release(p)))),
})
export abstract class MutexSafety {
  procs!: Constant<ReadonlySet<Proc>>;
  holder!: State<Proc | undefined>;
  waiting!: State<ReadonlySet<Proc>>;

  @requires((s: MutexSafety, p: Proc) => !s.waiting.has(p) && s.holder !== p)
  @action((s: MutexSafety, p: Proc) => equal(prime(s.waiting), s.waiting.union(new Set([p]))))
  request!: (p: Proc) => void;

  @requires((s: MutexSafety, p: Proc) => s.waiting.has(p) && s.holder === undefined)
  @action((s: MutexSafety, p: Proc) => prime(s.holder) === p && equal(prime(s.waiting), s.waiting.difference(new Set([p]))))
  acquire!: (p: Proc) => void;

  @requires((s: MutexSafety, p: Proc) => s.holder === p)
  @action((s: MutexSafety, _p: Proc) => prime(s.holder) === undefined)
  release!: (p: Proc) => void;
}

const PROCS = new Set([modelValue<Proc>("p1"), modelValue<Proc>("p2")]);

export const mutexSafetyModel = new Model(MutexSafety, { constants: { procs: PROCS }, domains: { Proc: PROCS } });
