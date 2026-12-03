//! DieHard: measure 4 gallons with a 3-gallon jug and a 5-gallon jug.
//!
//! Two forms of one specification: `DieHardSpec` declares each action's
//! transition, and `DieHard` is ordinary Rust whose method bodies are the
//! transitions. `not_solved` is meant to fail: its counterexample is the
//! solution.
//!
//! Expected:
//!     spec_model: FAIL invariant not_solved
//!     impl_model: FAIL invariant not_solved

use temporal_typing::{Model, Spec, prime, spec};

#[derive(Spec)]
pub struct DieHardSpec {
    #[state]
    small: i32,
    #[state]
    big: i32,
}

#[spec(
    init = init(|s| s.small == 0 && s.big == 0),
    type_ok = invariant(|s| (0..=3).contains(&s.small) && (0..=5).contains(&s.big)),
    not_solved = invariant(|s| s.big != 4),
)]
impl DieHardSpec {
    #[action(|s| prime(s.small) == 3)]
    fn fill_small(&mut self);

    #[action(|s| prime(s.big) == 5)]
    fn fill_big(&mut self);

    #[action(|s| prime(s.small) == 0)]
    fn empty_small(&mut self);

    #[action(|s| prime(s.big) == 0)]
    fn empty_big(&mut self);

    #[action(|s| prime(s.small) == s.small - s.small.min(5 - s.big) && prime(s.big) == s.big + s.small.min(5 - s.big))]
    fn pour_small_to_big(&mut self);

    #[action(|s| prime(s.big) == s.big - s.big.min(3 - s.small) && prime(s.small) == s.small + s.big.min(3 - s.small))]
    fn pour_big_to_small(&mut self);
}

/// The jugs, as ordinary Rust: a `u8` that overflowed would be a failure.
#[derive(Spec, Default)]
pub struct DieHard {
    #[state]
    small: u8,
    #[state]
    big: u8,
}

#[spec(
    init = init(|s| s.small == 0 && s.big == 0),
    type_ok = invariant(|s| s.small <= 3 && s.big <= 5),
    not_solved = invariant(|s| s.big != 4),
)]
impl DieHard {
    #[action]
    pub fn fill_small(&mut self) {
        self.small = 3;
    }

    #[action]
    pub fn fill_big(&mut self) {
        self.big = 5;
    }

    #[action]
    pub fn empty_small(&mut self) {
        self.small = 0;
    }

    #[action]
    pub fn empty_big(&mut self) {
        self.big = 0;
    }

    #[action]
    pub fn pour_small_to_big(&mut self) {
        let poured = self.small.min(5 - self.big);
        self.small -= poured;
        self.big += poured;
    }

    #[action]
    pub fn pour_big_to_small(&mut self) {
        let poured = self.big.min(3 - self.small);
        self.big -= poured;
        self.small += poured;
    }
}

pub fn spec_model() -> Model<DieHardSpec> {
    Model::new()
}

pub fn impl_model() -> Model<DieHard> {
    Model::new()
}

fn main() {
    let mut jugs = DieHard::default();
    jugs.fill_big();
    jugs.pour_big_to_small();
    jugs.empty_small();
    jugs.pour_big_to_small();
    jugs.fill_big();
    jugs.pour_big_to_small();
    assert_eq!(jugs.big, 4);
}
