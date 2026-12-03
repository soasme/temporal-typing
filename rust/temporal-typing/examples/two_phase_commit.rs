//! Two-phase commit, after Lamport's TwoPhase.tla.
//!
//! `two_phase_model` checks every clause. `safety_model` checks only the
//! invariants, so the checker may use the symmetry of the resource managers;
//! with a temporal property it may not.
//!
//! Expected:
//!     two_phase_model: PASS
//!     safety_model: PASS

use std::collections::{BTreeMap, BTreeSet};

use temporal_typing::{
    Model, Spec, implies, leads_to, model_value, prime, spec, symmetry, weak_fairness,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RmState {
    Working,
    Prepared,
    Committed,
    Aborted,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TmState {
    Init,
    Committed,
    Aborted,
}

/// A resource manager.
#[model_value]
pub struct Rm(pub &'static str);

#[derive(Spec)]
pub struct TwoPhaseCommit {
    #[constant]
    rms: BTreeSet<Rm>,
    #[state]
    rm_state: BTreeMap<Rm, RmState>,
    #[state]
    tm_state: TmState,
    #[state]
    tm_prepared: BTreeSet<Rm>,
}

#[spec(
    non_empty_rms = assume(|s| !s.rms.is_empty()),
    init = init(|s| {
        s.rm_state == s.rms.iter().map(|&r| (r, RmState::Working)).collect::<BTreeMap<_, _>>()
            && s.tm_state == TmState::Init
            && s.tm_prepared.is_empty()
    }),
    consistent = invariant(|s| {
        !s.rms.iter().any(|r1| s.rms.iter().any(|r2| s.rm_state[r1] == RmState::Committed && s.rm_state[r2] == RmState::Aborted))
    }),
    commit_requires_all_prepared = invariant(|s| {
        implies(s.tm_state == TmState::Committed, s.rms.iter().all(|r| matches!(s.rm_state[r], RmState::Prepared | RmState::Committed)))
    }),
    fair = fairness(|s| {
        weak_fairness(s.tm_commit()) && s.rms.iter().all(|&r| weak_fairness(s.rm_rcv_commit(r)) && weak_fairness(s.rm_rcv_abort(r)))
    }),
    decision_propagates = property(|s| {
        leads_to(s.tm_state == TmState::Committed, s.rms.iter().all(|r| s.rm_state[r] == RmState::Committed))
    }),
)]
impl TwoPhaseCommit {
    #[requires(|s, r| s.rm_state[&r] == RmState::Working)]
    #[action(|s, r| prime(s.rm_state) == updated(&s.rm_state, r, RmState::Prepared))]
    fn rm_prepare(&mut self, r: Rm);

    #[requires(|s, r| s.tm_state == TmState::Init && s.rm_state[&r] == RmState::Prepared)]
    #[action(|s, r| prime(s.tm_prepared) == &s.tm_prepared | &BTreeSet::from([r]))]
    fn tm_rcv_prepared(&mut self, r: Rm);

    #[requires(|s| s.tm_state == TmState::Init && s.tm_prepared == s.rms)]
    #[action(|s| prime(s.tm_state) == TmState::Committed)]
    fn tm_commit(&mut self);

    #[requires(|s| s.tm_state == TmState::Init)]
    #[action(|s| prime(s.tm_state) == TmState::Aborted)]
    fn tm_abort(&mut self);

    #[requires(|s, _r| s.tm_state == TmState::Committed)]
    #[action(|s, r| prime(s.rm_state) == updated(&s.rm_state, r, RmState::Committed))]
    fn rm_rcv_commit(&mut self, r: Rm);

    #[requires(|s, _r| s.tm_state == TmState::Aborted)]
    #[action(|s, r| prime(s.rm_state) == updated(&s.rm_state, r, RmState::Aborted))]
    fn rm_rcv_abort(&mut self, r: Rm);
}

/// `m` with `r` mapped to `state`.
fn updated(m: &BTreeMap<Rm, RmState>, r: Rm, state: RmState) -> BTreeMap<Rm, RmState> {
    let mut out = m.clone();
    out.insert(r, state);
    out
}

pub fn two_phase_model() -> Model<TwoPhaseCommit> {
    let rms = BTreeSet::from([Rm("r1"), Rm("r2"), Rm("r3")]);
    Model::new()
        .constant("rms", rms.clone())
        .domain::<Rm>(rms)
        .check_deadlock(false)
}

pub fn safety_model() -> Model<TwoPhaseCommit> {
    let rms = BTreeSet::from([Rm("r1"), Rm("r2"), Rm("r3")]);
    Model::new()
        .constant("rms", symmetry(rms.clone()))
        .domain::<Rm>(rms)
        .properties(&[])
        .check_deadlock(false)
}

fn main() {}
