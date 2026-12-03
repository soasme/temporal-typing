//! Temporal Typing for Rust: behavioural specifications written as
//! attributes, with the semantics of TLA⁺ (docs/semantics.md).
//!
//! A specified type compiles and runs as it did. The attributes record
//! nothing at run time; they make the compiler type-check every predicate,
//! and the front-end reads them from source.
//!
//! ```
//! use temporal_typing::{Model, Spec, prime, spec};
//!
//! #[derive(Spec)]
//! pub struct HourClock {
//!     #[state]
//!     hr: u32,
//! }
//!
//! #[spec(
//!     init = init(|s| (1..=12).contains(&s.hr)),
//!     type_ok = invariant(|s| (1..=12).contains(&s.hr)),
//! )]
//! impl HourClock {
//!     #[action(|s| prime(s.hr) == if s.hr != 12 { s.hr + 1 } else { 1 })]
//!     pub fn tick(&mut self) {
//!         self.hr = if self.hr != 12 { self.hr + 1 } else { 1 };
//!     }
//! }
//!
//! pub fn hour_clock_model() -> Model<HourClock> {
//!     Model::new()
//! }
//! ```
//!
//! This is version 0.1, before 1.0: the API may change.

use std::collections::BTreeSet;
use std::marker::PhantomData;

pub use temporal_typing_macros::{Spec, contract, model_value, spec, such_that};

fn primitive(name: &str) -> ! {
    panic!("{name} is a Temporal Typing primitive: only a checker gives it a meaning")
}

/// `e'`: the value of `e` after the step.
pub fn prime<T>(e: T) -> T {
    let _ = e;
    primitive("prime")
}

/// `UNCHANGED e`: write `unchanged((s.x, s.y))` for several.
pub fn unchanged<T>(e: T) -> bool {
    let _ = e;
    primitive("unchanged")
}

/// `ENABLED a(args)`: write `enabled(s.withdraw(1))`.
pub fn enabled<S>(step: impl FnOnce(&mut S)) -> bool {
    let _ = step;
    primitive("enabled")
}

/// `WF_vars(a(args))`: write `weak_fairness(s.tick())`.
pub fn weak_fairness<S>(step: impl FnOnce(&mut S)) -> bool {
    let _ = step;
    primitive("weak_fairness")
}

/// `SF_vars(a(args))`.
pub fn strong_fairness<S>(step: impl FnOnce(&mut S)) -> bool {
    let _ = step;
    primitive("strong_fairness")
}

/// `[]p`.
pub fn always(p: bool) -> bool {
    let _ = p;
    primitive("always")
}

/// `<>p`.
pub fn eventually(p: bool) -> bool {
    let _ = p;
    primitive("eventually")
}

/// `p ~> q`.
pub fn leads_to(p: bool, q: bool) -> bool {
    let _ = (p, q);
    primitive("leads_to")
}

/// `p => q`.
pub fn implies(p: bool, q: bool) -> bool {
    !p || q
}

/// `CHOOSE x \in xs : p(x)`: an element `p` holds of, the same each time.
///
/// Run, it is the least such element; a checker may choose another.
pub fn choose<T: Ord>(xs: impl IntoIterator<Item = T>, p: impl Fn(&T) -> bool) -> T {
    xs.into_iter()
        .filter(|x| p(x))
        .min()
        .expect("choose: no element holds")
}

/// A set of model values the check may permute: TLC's `SYMMETRY`.
pub fn symmetry<T: Ord>(values: impl IntoIterator<Item = T>) -> BTreeSet<T> {
    values.into_iter().collect()
}

/// A finite model of a specification or contract: what a checker checks.
///
/// A model is a function returning `Model<S>`; the front-end reads its body,
/// a chain of these methods, and the function is never called by a checker.
pub struct Model<S> {
    spec: PhantomData<fn(&S)>,
}

impl<S> Default for Model<S> {
    fn default() -> Self {
        Self::new()
    }
}

impl<S> Model<S> {
    /// A model of the specification `S`.
    pub fn new() -> Self {
        Self { spec: PhantomData }
    }

    /// A model of the contract of the function `f`.
    pub fn contract(f: S) -> Self {
        let _ = f;
        Self::new()
    }

    /// The constant `name` is `value`.
    pub fn constant<V>(self, name: &str, value: V) -> Self {
        let _ = (name, value);
        self
    }

    /// The values of the type `T` the check quantifies over, where a parameter has it.
    pub fn domain<T>(self, values: impl IntoIterator<Item = T>) -> Self {
        let _ = values.into_iter();
        self
    }

    /// The actions in `Next`, by name; all when not given.
    pub fn actions(self, names: &[&str]) -> Self {
        let _ = names;
        self
    }

    /// The invariants and action invariants checked, by name; all when not given.
    pub fn invariants(self, names: &[&str]) -> Self {
        let _ = names;
        self
    }

    /// The properties checked, by name; all when not given.
    pub fn properties(self, names: &[&str]) -> Self {
        let _ = names;
        self
    }

    /// The search does not go past a state where `p` is false.
    pub fn state_constraint(self, p: impl Fn(&S) -> bool) -> Self {
        let _ = p;
        self
    }

    /// The search does not take a step where `p` is false.
    pub fn action_constraint(self, p: impl Fn(&S) -> bool) -> Self {
        let _ = p;
        self
    }

    /// Whether a reachable state with no next state is a failure; true when not given.
    pub fn check_deadlock(self, check: bool) -> Self {
        let _ = check;
        self
    }
}
