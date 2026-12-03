//! A counting semaphore: each action's body conforms to its declared transition.
//!
//! Expected:
//!     semaphore_model: PASS

use temporal_typing::{Model, Spec, leads_to, prime, spec, weak_fairness};

#[derive(Spec)]
pub struct Semaphore {
    #[constant]
    capacity: u32,
    #[state]
    available: u32,
}

#[spec(
    positive_capacity = assume(|s| s.capacity > 0),
    init = init(|s| s.available == s.capacity),
    bounded = invariant(|s| s.available <= s.capacity),
    fair = fairness(|s| weak_fairness(s.release())),
    progress = property(|s| leads_to(s.available == 0, s.available > 0)),
)]
impl Semaphore {
    pub fn new(capacity: u32) -> Self {
        Self {
            capacity,
            available: capacity,
        }
    }

    #[requires(|s| s.available > 0)]
    #[action(|s| prime(s.available) == s.available - 1)]
    #[ensures(|_s, result| result)]
    pub fn acquire(&mut self) -> bool {
        self.available -= 1;
        true
    }

    #[requires(|s| s.available < s.capacity)]
    #[action(|s| prime(s.available) == s.available + 1)]
    pub fn release(&mut self) {
        self.available += 1;
    }
}

pub fn semaphore_model() -> Model<Semaphore> {
    Model::new().constant("capacity", 3)
}

fn main() {
    let mut s = Semaphore::new(2);
    assert!(s.acquire());
    s.release();
    assert_eq!(s.available, 2);
}
