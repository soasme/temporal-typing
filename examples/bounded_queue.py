"""A bounded FIFO queue, and a ring buffer that refines it.

``BoundedQueue`` declares the abstract behaviour. ``RingBuffer`` is ordinary
Python; ``refines_queue`` maps its state onto the queue's, and the checker
checks every behaviour of the ring buffer is one of the queue, fairness
included.

Expected:
    ring_buffer_model: PASS
"""

from __future__ import annotations

from typing import Annotated, Generic, Protocol, TypeVar

from temporal_typing import (
    Action,
    Constant,
    Cover,
    Ensures,
    Fairness,
    Init,
    Invariant,
    Model,
    ModelValue,
    Modifies,
    Property,
    Refines,
    Requires,
    State,
    Where,
    leads_to,
    prime,
    spec,
    weak_fairness,
)

T = TypeVar("T")
Positive = Annotated[int, Where(lambda x: x > 0)]


@spec(
    init=Init(lambda s: s.items == ()),
    bounded=Invariant(lambda s: len(s.items) <= s.capacity),
    fair=Fairness(lambda s: weak_fairness(s.pop())),
    makes_space=Property(lambda s: leads_to(len(s.items) == s.capacity, len(s.items) < s.capacity)),
)
class BoundedQueue(Protocol[T]):
    capacity: Constant[Positive]
    items: State[tuple[T, ...]]

    def push(
        self, item: T
    ) -> Annotated[
        None,
        Requires(lambda s, item: len(s.items) < s.capacity),
        Action(lambda s, item: prime(s.items) == s.items + (item,)),
    ]: ...

    def pop(
        self,
    ) -> Annotated[
        T,
        Requires(lambda s: len(s.items) > 0),
        Action(lambda s: prime(s.items) == s.items[1:]),
        Ensures(lambda s, result: result == s.items[0]),
    ]: ...


@spec(
    init=Init(lambda s: s.buf == (None,) * s.capacity and s.head == 0 and s.size == 0),
    shape=Invariant(lambda s: len(s.buf) == s.capacity and 0 <= s.head < s.capacity and 0 <= s.size <= s.capacity),
    slots=Invariant(lambda s: all((s.buf[(s.head + i) % s.capacity] is None) == (i >= s.size) for i in range(s.capacity))),
    fair=Fairness(lambda s: weak_fairness(s.pop())),
    fills=Cover(lambda s: s.size == s.capacity),
)
class RingBuffer(Generic[T]):
    capacity: Constant[Positive]
    buf: State[tuple[T | None, ...]]
    head: State[int]
    size: State[int]

    def __init__(self, capacity: Positive) -> None:
        self.capacity = capacity
        self.buf = (None,) * capacity
        self.head = 0
        self.size = 0

    def push(self, item: T) -> Annotated[None, Requires(lambda s, item: s.size < s.capacity), Action()]:
        buf = list(self.buf)
        buf[(self.head + self.size) % self.capacity] = item
        self.buf = tuple(buf)
        self.size += 1

    def pop(
        self,
    ) -> Annotated[
        T,
        Requires(lambda s: s.size > 0),
        Action(),
        Modifies("buf", "head", "size"),
        Ensures(lambda s, result: result == s.buf[s.head]),
    ]:
        item = self.buf[self.head]
        assert item is not None
        buf = list(self.buf)
        buf[self.head] = None
        self.buf = tuple(buf)
        self.head = (self.head + 1) % self.capacity
        self.size -= 1
        return item

    def refines_queue(self) -> Refines[BoundedQueue[T]]:
        return Refines(
            capacity=self.capacity,
            items=tuple(self.buf[(self.head + i) % self.capacity] for i in range(self.size)),
        )


class Elem(ModelValue):
    """A queue element."""


ring_buffer_model = Model(
    RingBuffer,
    constants={"capacity": 3},
    domains={T: frozenset({Elem("e1"), Elem("e2")})},
)
