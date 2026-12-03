//! A bounded FIFO queue, and a ring buffer that refines it.
//!
//! `BoundedQueue` declares the abstract behaviour. `RingBuffer` is ordinary
//! Rust; `as_queue` maps its state onto the queue's, and the checker checks
//! every behaviour of the ring buffer is one of the queue, fairness included.
//!
//! Expected:
//!     ring_buffer_model: PASS

use temporal_typing::{Model, Spec, leads_to, model_value, prime, spec, such_that, weak_fairness};

#[such_that(|x| x > 0)]
pub type Positive = usize;

#[derive(Spec)]
pub struct BoundedQueue<T> {
    #[constant]
    capacity: Positive,
    #[state]
    items: Vec<T>,
}

#[spec(
    init = init(|s| s.items.is_empty()),
    bounded = invariant(|s| s.items.len() <= s.capacity),
    fair = fairness(|s| weak_fairness(s.pop())),
    makes_space = property(|s| leads_to(s.items.len() == s.capacity, s.items.len() < s.capacity)),
)]
impl<T: Clone + PartialEq> BoundedQueue<T> {
    #[requires(|s, _item| s.items.len() < s.capacity)]
    #[action(|s, item| prime(s.items) == [s.items.as_slice(), &[item]].concat())]
    fn push(&mut self, item: T);

    #[requires(|s| !s.items.is_empty())]
    #[action(|s| prime(s.items) == s.items[1..])]
    #[ensures(|s, result| result == s.items[0])]
    fn pop(&mut self) -> T;
}

#[derive(Spec)]
pub struct RingBuffer<T> {
    #[constant]
    capacity: Positive,
    #[state]
    buf: Vec<Option<T>>,
    #[state]
    head: usize,
    #[state]
    size: usize,
}

#[spec(
    init = init(|s| s.buf == vec![None; s.capacity] && s.head == 0 && s.size == 0),
    shape = invariant(|s| s.buf.len() == s.capacity && s.head < s.capacity && s.size <= s.capacity),
    fair = fairness(|s| weak_fairness(s.pop())),
)]
impl<T: Clone + PartialEq> RingBuffer<T> {
    pub fn new(capacity: Positive) -> Self {
        Self {
            capacity,
            buf: vec![None; capacity],
            head: 0,
            size: 0,
        }
    }

    #[requires(|s, _item| s.size < s.capacity)]
    #[action]
    pub fn push(&mut self, item: T) {
        let slot = (self.head + self.size) % self.capacity;
        self.buf[slot] = Some(item);
        self.size += 1;
    }

    #[requires(|s| s.size > 0)]
    #[action]
    #[modifies(buf, head, size)]
    pub fn pop(&mut self) -> T {
        let item = self.buf[self.head]
            .clone()
            .expect("a slot below size holds an item");
        self.buf[self.head] = None;
        self.head = (self.head + 1) % self.capacity;
        self.size -= 1;
        item
    }

    #[refines]
    pub fn as_queue(&self) -> BoundedQueue<T> {
        BoundedQueue {
            capacity: self.capacity,
            items: (0..self.size)
                .map(|i| self.buf[(self.head + i) % self.capacity].clone().unwrap())
                .collect(),
        }
    }
}

/// A queue element.
#[model_value]
pub struct Elem(pub &'static str);

pub fn ring_buffer_model() -> Model<RingBuffer<Elem>> {
    Model::new()
        .constant("capacity", 3)
        .domain::<Elem>([Elem("e1"), Elem("e2")])
}

fn main() {
    let mut q = RingBuffer::new(3);
    q.push("a");
    q.push("b");
    assert_eq!(q.pop(), "a");
    q.push("c");
    q.push("d");
    assert_eq!([q.pop(), q.pop(), q.pop()], ["b", "c", "d"]);
    assert!(q.as_queue().items.is_empty());
}
