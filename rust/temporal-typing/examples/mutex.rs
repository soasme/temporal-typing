//! Mutual exclusion with starvation freedom, for a set of processes.
//!
//! Strong fairness on `acquire` is what makes `starvation_free` hold: under
//! weak fairness a waiting process can lose the lock forever.
//!
//! Expected:
//!     mutex_model: PASS

use std::collections::BTreeSet;

use temporal_typing::{
    Model, Spec, enabled, leads_to, model_value, prime, spec, strong_fairness, weak_fairness,
};

/// A process.
#[model_value]
pub struct Proc(pub &'static str);

#[derive(Spec)]
pub struct Mutex {
    #[constant]
    procs: BTreeSet<Proc>,
    #[state]
    holder: Option<Proc>,
    #[state]
    waiting: BTreeSet<Proc>,
}

#[spec(
    non_empty_procs = assume(|s| !s.procs.is_empty()),
    init = init(|s| s.holder.is_none() && s.waiting.is_empty()),
    type_ok = invariant(|s| {
        s.holder.is_none_or(|h| s.procs.contains(&h) && !s.waiting.contains(&h)) && s.waiting.is_subset(&s.procs)
    }),
    never_stuck = invariant(|s| s.procs.iter().any(|&p| enabled(s.request(p)) || enabled(s.acquire(p)) || enabled(s.release(p)))),
    fair = fairness(|s| s.procs.iter().all(|&p| strong_fairness(s.acquire(p)) && weak_fairness(s.release(p)))),
    starvation_free = property(|s| s.procs.iter().all(|&p| leads_to(s.waiting.contains(&p), s.holder == Some(p)))),
)]
impl Mutex {
    #[requires(|s, p| !s.waiting.contains(&p) && s.holder != Some(p))]
    #[action(|s, p| prime(s.waiting) == &s.waiting | &BTreeSet::from([p]))]
    fn request(&mut self, p: Proc);

    #[requires(|s, p| s.waiting.contains(&p) && s.holder.is_none())]
    #[action(|s, p| prime(s.holder) == Some(p) && prime(s.waiting) == &s.waiting - &BTreeSet::from([p]))]
    fn acquire(&mut self, p: Proc);

    #[requires(|s, p| s.holder == Some(p))]
    #[action(|s, _p| prime(s.holder).is_none())]
    fn release(&mut self, p: Proc);
}

pub fn mutex_model() -> Model<Mutex> {
    let procs = BTreeSet::from([Proc("p1"), Proc("p2"), Proc("p3")]);
    Model::new()
        .constant("procs", procs.clone())
        .domain::<Proc>(procs)
}

fn main() {}
