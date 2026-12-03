/**
 * Two-phase commit, after Lamport's TwoPhase.tla.
 *
 * `twoPhaseModel` checks every clause. `safetyModel` checks only the
 * invariants, so the checker may use the symmetry of the resource managers;
 * with a temporal property it may not.
 *
 * Expected:
 *     twoPhaseModel: PASS
 *     safetyModel: PASS
 */

import {
  action,
  assume,
  type Constant,
  equal,
  exists,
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
  symmetry,
  weakFairness,
} from "temporal-typing";

type RMState = "working" | "prepared" | "committed" | "aborted";
type TMState = "init" | "committed" | "aborted";

/** A resource manager. */
type RM = ModelValue<"RM">;

@spec({
  nonEmptyRms: assume((s: TwoPhaseCommit) => s.rms.size > 0),
  init: init(
    (s: TwoPhaseCommit) =>
      equal(s.rmState, new Map([...s.rms].map((r) => [r, "working"]))) && s.tmState === "init" && equal(s.tmPrepared, new Set()),
  ),
  consistent: invariant(
    (s: TwoPhaseCommit) => !exists(s.rms, (r1) => exists(s.rms, (r2) => s.rmState.get(r1) === "committed" && s.rmState.get(r2) === "aborted")),
  ),
  commitRequiresAllPrepared: invariant((s: TwoPhaseCommit) =>
    implies(
      s.tmState === "committed",
      forall(s.rms, (r) => s.rmState.get(r) === "prepared" || s.rmState.get(r) === "committed"),
    ),
  ),
  fair: fairness(
    (s: TwoPhaseCommit) => weakFairness(s.tmCommit()) && forall(s.rms, (r) => weakFairness(s.rmRcvCommit(r)) && weakFairness(s.rmRcvAbort(r))),
  ),
  decisionPropagates: property((s: TwoPhaseCommit) =>
    leadsTo(
      s.tmState === "committed",
      forall(s.rms, (r) => s.rmState.get(r) === "committed"),
    ),
  ),
})
export abstract class TwoPhaseCommit {
  rms!: Constant<ReadonlySet<RM>>;
  rmState!: State<ReadonlyMap<RM, RMState>>;
  tmState!: State<TMState>;
  tmPrepared!: State<ReadonlySet<RM>>;

  @requires((s: TwoPhaseCommit, r: RM) => s.rmState.get(r) === "working")
  @action((s: TwoPhaseCommit, r: RM) => equal(prime(s.rmState), new Map(s.rmState).set(r, "prepared")))
  rmPrepare!: (r: RM) => void;

  @requires((s: TwoPhaseCommit, r: RM) => s.tmState === "init" && s.rmState.get(r) === "prepared")
  @action((s: TwoPhaseCommit, r: RM) => equal(prime(s.tmPrepared), new Set(s.tmPrepared).add(r)))
  tmRcvPrepared!: (r: RM) => void;

  @requires((s: TwoPhaseCommit) => s.tmState === "init" && equal(s.tmPrepared, s.rms))
  @action((s: TwoPhaseCommit) => prime(s.tmState) === "committed")
  tmCommit!: () => void;

  @requires((s: TwoPhaseCommit) => s.tmState === "init")
  @action((s: TwoPhaseCommit) => prime(s.tmState) === "aborted")
  tmAbort!: () => void;

  @requires((s: TwoPhaseCommit, _r: RM) => s.tmState === "committed")
  @action((s: TwoPhaseCommit, r: RM) => equal(prime(s.rmState), new Map(s.rmState).set(r, "committed")))
  rmRcvCommit!: (r: RM) => void;

  @requires((s: TwoPhaseCommit, _r: RM) => s.tmState === "aborted")
  @action((s: TwoPhaseCommit, r: RM) => equal(prime(s.rmState), new Map(s.rmState).set(r, "aborted")))
  rmRcvAbort!: (r: RM) => void;
}

const r1 = modelValue<RM>("r1");
const r2 = modelValue<RM>("r2");
const r3 = modelValue<RM>("r3");
const RMS = new Set([r1, r2, r3]);

export const twoPhaseModel = new Model(TwoPhaseCommit, { constants: { rms: RMS }, domains: { RM: RMS }, checkDeadlock: false });

export const safetyModel = new Model(TwoPhaseCommit, {
  constants: { rms: symmetry(r1, r2, r3) },
  domains: { RM: RMS },
  properties: [],
  checkDeadlock: false,
});
