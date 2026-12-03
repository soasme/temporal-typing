//! Function contracts: each body is checked against its requires and ensures.
//!
//! A function contract is checked over the domains its model gives; the result
//! holds for those arguments only.
//!
//! Expected:
//!     sqrt_model: PASS
//!     search_model: PASS
//!     clamp_model: PASS

use temporal_typing::{Model, contract, implies, such_that};

#[such_that(|x| x >= 0)]
pub type NonNegative = i64;

#[such_that(|xs| xs.windows(2).all(|w| w[0] <= w[1]))]
pub type SortedInts = Vec<i64>;

/// The largest r with r * r <= n.
#[contract(ensures = |result, n| result * result <= n && n < (result + 1) * (result + 1))]
pub fn integer_sqrt(n: NonNegative) -> NonNegative {
    let (mut lo, mut hi) = (0, n);
    while lo <= hi {
        let mid = (lo + hi) / 2;
        if mid * mid <= n {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    hi
}

/// An index of target in xs, or None.
#[contract(ensures = |result, xs, target| match result {
    None => !xs.contains(&target),
    Some(i) => xs[i] == target,
})]
pub fn binary_search(xs: SortedInts, target: i64) -> Option<usize> {
    let (mut lo, mut hi) = (0, xs.len() as i64 - 1);
    while lo <= hi {
        let mid = (lo + hi) / 2;
        if xs[mid as usize] == target {
            return Some(mid as usize);
        }
        if xs[mid as usize] < target {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    None
}

/// value, moved into [low, high].
#[contract(
    requires = |low, high| low <= high,
    ensures = |result, value, low, high| low <= result && result <= high && implies((low..=high).contains(&value), result == value),
)]
pub fn clamp(value: i32, low: i32, high: i32) -> i32 {
    if value < low {
        low
    } else if value > high {
        high
    } else {
        value
    }
}

pub fn sqrt_model() -> Model<impl Fn(NonNegative) -> NonNegative> {
    Model::contract(integer_sqrt).domain::<NonNegative>(0..50)
}

pub fn search_model() -> Model<impl Fn(SortedInts, i64) -> Option<usize>> {
    Model::contract(binary_search)
        .domain::<SortedInts>([
            vec![],
            vec![1],
            vec![1, 3],
            vec![1, 3, 5],
            vec![2, 2, 4],
            vec![-1, 0, 0, 7],
        ])
        .domain::<i64>(-2..8)
}

pub fn clamp_model() -> Model<impl Fn(i32, i32, i32) -> i32> {
    Model::contract(clamp).domain::<i32>(-3..4)
}

fn main() {
    for n in 0..50 {
        let r = integer_sqrt(n);
        assert!(r * r <= n && n < (r + 1) * (r + 1));
    }
    assert_eq!(binary_search(vec![1, 3, 5], 3), Some(1));
    assert_eq!(binary_search(vec![1, 3, 5], 4), None);
    assert_eq!(clamp(9, 0, 3), 3);
}
