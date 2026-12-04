import {
  action,
  assume,
  type Constant,
  equal,
  fairness,
  forall,
  implies,
  init,
  invariant,
  leadsTo,
  Model,
  type ModelValue,
  modelValue,
  prime,
  property,
  requires,
  spec,
  type State,
  strongFairness,
  weakFairness,
} from "temporal-typing";

/** A process identity. */
type Proc = ModelValue<"Proc">;

@spec({
  nonEmptyProcs: assume((s: Mutex) => s.procs.size > 0),
  init: init((s: Mutex) => s.holder === undefined && equal(s.waiting, new Set())),
  typeOk: invariant(
    (s: Mutex) =>
      (s.holder === undefined || s.procs.has(s.holder)) &&
      s.waiting.isSubsetOf(s.procs) &&
      implies(s.holder !== undefined, !s.waiting.has(s.holder!)),
  ),
  fair: fairness((s: Mutex) => forall(s.procs, (p) => strongFairness(s.acquire(p)) && weakFairness(s.release(p)))),
  starvationFree: property((s: Mutex) => forall(s.procs, (p) => leadsTo(s.waiting.has(p), s.holder === p))),
})
export abstract class Mutex {
  procs!: Constant<ReadonlySet<Proc>>;
  holder!: State<Proc | undefined>;
  waiting!: State<ReadonlySet<Proc>>;

  @requires((s: Mutex, p: Proc) => !s.waiting.has(p) && s.holder !== p)
  @action((s: Mutex, p: Proc) => equal(prime(s.waiting), s.waiting.union(new Set([p]))))
  request!: (p: Proc) => void;

  @requires((s: Mutex, p: Proc) => s.waiting.has(p) && s.holder === undefined)
  @action((s: Mutex, p: Proc) => prime(s.holder) === p && equal(prime(s.waiting), s.waiting.difference(new Set([p]))))
  acquire!: (p: Proc) => void;

  @requires((s: Mutex, p: Proc) => s.holder === p)
  @action((s: Mutex, _p: Proc) => prime(s.holder) === undefined)
  release!: (p: Proc) => void;
}

const PROCS = new Set([modelValue<Proc>("p1"), modelValue<Proc>("p2"), modelValue<Proc>("p3")]);

export const mutexModel = new Model(Mutex, { constants: { procs: PROCS }, domains: { Proc: PROCS } });
