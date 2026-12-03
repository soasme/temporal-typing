//! The hour clock of Lamport's Specifying Systems: a clock that shows only the hour.
//!
//! Expected:
//!     hour_clock_model: PASS

use temporal_typing::{Model, Spec, prime, spec};

#[derive(Spec)]
pub struct HourClock {
    #[state]
    hr: u32,
}

#[spec(
    init = init(|s| (1..=12).contains(&s.hr)),
    type_ok = invariant(|s| (1..=12).contains(&s.hr)),
)]
impl HourClock {
    #[action(|s| prime(s.hr) == if s.hr != 12 { s.hr + 1 } else { 1 })]
    pub fn tick(&mut self) {
        self.hr = if self.hr != 12 { self.hr + 1 } else { 1 };
    }
}

pub fn hour_clock_model() -> Model<HourClock> {
    Model::new()
}

fn main() {
    let mut clock = HourClock { hr: 11 };
    clock.tick();
    clock.tick();
    assert_eq!(clock.hr, 1);
}
