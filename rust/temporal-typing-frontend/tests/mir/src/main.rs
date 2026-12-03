//! Each construct whose MIR the front-end once refused or mistranslated,
//! checked through rustc's MIR and through the source alike.
//!
//! Expected:
//!     counters_model: PASS
//!     modes_model: FAIL invariant small
//!     gauge_model: FAIL runtime share

use std::collections::BTreeSet;

use temporal_typing::{Model, Spec, spec};

#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
pub enum Mode {
    A,
    B(u8),
}

#[derive(Spec)]
pub struct Counters {
    #[state]
    xs: Vec<u8>,
    #[state]
    st: BTreeSet<i16>,
    #[state]
    k: u8,
    #[state]
    o: Option<i8>,
}

#[spec(
    init = init(|s| s.xs.is_empty() && s.st.is_empty() && s.k == 1 && s.o.is_none()),
    bounded = invariant(|s| s.xs.len() <= 3 && s.st.len() <= 3),
)]
impl Counters {
    /// an operator: of the state when it is called
    #[pure]
    pub fn total(&self) -> u8 {
        self.xs.iter().fold(0u8, |a, x| a.wrapping_add(*x))
    }

    /// a closure capturing a field, an iterator's max, a slice's last; a
    /// call of an operator and of a function
    #[requires(|s, _p| s.xs.len() < 3)]
    #[action]
    pub fn push(&mut self, p: u8) {
        let m = self.xs.iter().map(|x| x.wrapping_add(self.k)).max().unwrap_or(0);
        let last = self.xs.last().copied().unwrap_or(1);
        self.xs.push((p + m % 2 + last % 2) % 4);
        self.xs.sort();
        self.k = (self.k + half(self.total())) % 5;
    }

    /// a for loop, retain, filter and count, all
    #[requires(|s| !s.xs.is_empty())]
    #[action]
    pub fn fold(&mut self) {
        for x in self.xs.clone() {
            self.k = self.k.wrapping_add(x) % 5;
        }
        self.xs.retain(|x| *x > 0);
        let c = self.xs.iter().filter(|x| **x > 1).count();
        if self.xs.iter().all(|x| *x < 3) {
            self.k = c as u8;
        }
        self.xs.reverse();
    }

    /// a set's sum, if let, Option::map, is_some_and, i8::MAX
    #[requires(|s, _p| s.st.len() < 3)]
    #[action]
    pub fn mark(&mut self, p: i16) {
        self.st.insert(p);
        let n: i16 = self.st.iter().map(|x| *x * 2).sum();
        if let Some(z) = self.o.map(|z| z / 2) {
            self.o = Some(z.max(i8::MIN + 100));
        } else if self.o.is_some_and(|z| z > 0) {
            self.o = None;
        } else {
            self.o = Some((n % 3) as i8);
        }
        if self.o == Some(i8::MAX) {
            self.st.clear();
        }
    }
}

/// a function a body calls
pub fn half(x: u8) -> u8 {
    x / 2
}

#[derive(Spec)]
pub struct Modes {
    #[state]
    mode: Mode,
    #[state]
    hits: u8,
}

#[spec(
    init = init(|s| s.mode == Mode::A && s.hits == 0),
    small = invariant(|s| s.hits < 3),
)]
impl Modes {
    /// == of an enum constant, match, if let of a variant, expect
    #[action]
    pub fn flip(&mut self) {
        if self.mode == Mode::A {
            self.mode = Mode::B(1);
        } else if let Mode::B(k) = self.mode {
            self.mode = if k < 2 { Mode::B(k + 1) } else { Mode::A };
        }
        let step = match self.mode {
            Mode::A => Some(1),
            Mode::B(k) => Some(k % 2),
        };
        self.hits += step.expect("a step");
    }
}

#[derive(Spec)]
pub struct Gauge {
    #[state]
    n: u8,
}

#[spec(init = init(|s| s.n == 2))]
impl Gauge {
    /// a failure of some arguments only: 4 / 0, or past u8
    #[action]
    pub fn share(&mut self, d: u8) {
        self.n = 4 / (self.n - d);
    }
}

pub fn counters_model() -> Model<Counters> {
    Model::new().domain::<u8>(0..3).domain::<i16>(-1..2)
}

pub fn modes_model() -> Model<Modes> {
    Model::new()
}

pub fn gauge_model() -> Model<Gauge> {
    Model::new().domain::<u8>(0..3)
}

fn main() {
    let mut m = Modes { mode: Mode::A, hits: 0 };
    m.flip();
    assert_eq!((m.mode, m.hits), (Mode::B(1), 1));
}
